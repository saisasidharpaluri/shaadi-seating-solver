# Shaadi Seating Solver

A wedding seating planner for up to 400 guests. Essential rules (capacity, wheelchair accessible seats, and guests kept apart) are hard constraints; warmth and table preferences are optimization goals.

## Project layout

- `solver.py` — CP-SAT seating assignment solver.
- `backend/` — API Gateway, rule assistant, and solver Lambda code.
- `infra/template.yaml` — AWS SAM template for Cognito, API Gateway, Step Functions, Lambda, and DynamoDB.
- `infra/lex-template.yaml` — Amazon Lex V2 intents for supported seating requests, deployed in Singapore because Lex is not offered in the app's Mumbai Region.
- `frontend/` — React app intended for AWS Amplify Hosting.
- `samples/` — small guest and table CSV examples.
- `scripts/generate_demo_data.py` — creates reproducible 400-guest demo CSVs.
- `scripts/smoke_solver.py` — validates the solver against the 400-guest scenario.

## CSV formats

Guest headers: `id,name,rsvp,family_id,wheelchair,prefers_warm,preferred_table_ids`. Boolean values accept `true/false`, `yes/no`, or `1/0`; preferred table IDs are separated by `|`. RSVP values `declined` are not seated; other values are treated as attending.

Table headers: `id,name,capacity,warm,wheelchair_accessible`.

Every guest/table needs a unique ID. CSV validation is all-or-nothing and reports row-level errors. The API routes require a signed-in Cognito user. Wedding records are tied to the creating user's Cognito subject.

Generate the synthetic challenge dataset with `python scripts/generate_demo_data.py`. It creates 400 attending guests, 50 eight-seat tables, wheelchair and warmth needs, and 11 keep-apart pairs in `samples/demo-*`. Run the solver check inside the Lambda image after building it:

```powershell
$mount = (Get-Location).Path + ':/workspace'
docker run --rm -v $mount -w /workspace --entrypoint /var/lang/bin/python3.12 solverfunction:python3.12-v1 scripts/smoke_solver.py
```

The solver maximizes seating preferences first and uses the previous plan as a tie-breaker to reduce reshuffling after RSVP changes.

## Deploy the backend to AWS

Prerequisites: AWS CLI v2 configured for the account, AWS SAM CLI, Docker, and permission to create the resources in the template. Select the Mumbai region (`ap-south-1`) to keep the deployment near the intended users.

```powershell
sam build --template-file infra/template.yaml --use-container
sam deploy --guided --template-file .aws-sam/build/template.yaml --region ap-south-1 --capabilities CAPABILITY_IAM
```

Choose a stack name such as `shaadi-seating-solver`, save the guided settings, and review the changeset before deployment. The stack provisions the user pool, API, DynamoDB table, Step Functions state machine, API Lambda, rule assistant Lambda, and the solver's ECR image/Lambda. The SAM build uses Docker to package the OR-Tools solver image.

The deployed backend is in `ap-south-1`. The frontend configuration in `frontend/public/config.js` already contains these stack outputs:

```js
window.__APP_CONFIG__ = {
  apiUrl: "<ApiUrl output>",
  userPoolId: "<UserPoolId output>",
  userPoolClientId: "<UserPoolClientId output>",
  region: "ap-south-1"
};
```

## Host the frontend on Amplify

The planner is deployed at [https://main.d116rrejrw4tnh.amplifyapp.com](https://main.d116rrejrw4tnh.amplifyapp.com). It is a manual Amplify deployment, not connected to Git auto-builds. To publish later changes, run `npm ci && npm run build` in `frontend`, then upload the `dist/` contents as a new manual deployment in Amplify Hosting. Sign up with the planner email on first use.

For a local UI iteration, run `npm install` and `npm run dev` inside `frontend`. The AWS API/auth configuration is needed for planner data and solving.

## Using the app

1. Sign in and create a wedding workspace.
2. Import guest and table CSVs. Use the sample files in `samples/` as a format reference.
3. In the Guest list panel, update RSVPs/accessibility/warmth preferences and add keep-apart pairs.
4. Generate a plan. A valid result is saved only after the solver completes; if constraints conflict, the API reports why and the prior plan remains available.
5. Use each placed guest's table selector to make a manual move. The API checks capacity, accessibility, and keep-apart rules; accepted placements become fixed for future solves.
6. Export the current plan as CSV.

When a guest RSVP changes, generate a new plan to recompute placements. The UI reports moved, added, and removed guests in the job result.

## AWS rule assistant

The planner sends a seating request with selected guest/table chips to `POST /weddings/{wedding_id}/rules/propose`. In Lex mode, the Lambda redacts selected and unselected guest/table names, then sends the request text to Amazon Lex V2 in `ap-southeast-1` for intent recognition. Lex classifies keep-apart, warm-table, and selected-table preferences. The Lambda builds and validates a proposal; Lex cannot alter wedding data or start a seating solve. Ambiguous requests and unsupported hard constraints receive a clarification, and the planner must confirm each proposal before it applies. The deterministic solver still enforces capacity, accessibility, and separation rules.

Deploy the Lex bot first, then pass its outputs to the Mumbai SAM stack:

```powershell
aws cloudformation deploy --template-file infra/lex-template.yaml --stack-name shaadi-seating-lex --region ap-southeast-1 --capabilities CAPABILITY_IAM
$lexOutputs = aws cloudformation describe-stacks --stack-name shaadi-seating-lex --region ap-southeast-1 --query "Stacks[0].Outputs" --output json | ConvertFrom-Json
$lexBotId = ($lexOutputs | Where-Object OutputKey -eq LexBotId).OutputValue
$lexAliasId = ($lexOutputs | Where-Object OutputKey -eq LexBotAliasId).OutputValue
sam build --template-file infra/template.yaml --use-container
sam deploy --template-file .aws-sam/build/template.yaml --stack-name shaadi-seating-solver --region ap-south-1 --capabilities CAPABILITY_IAM --parameter-overrides AssistantMode=lex LexRegion=ap-southeast-1 LexBotId=$lexBotId LexBotAliasId=$lexAliasId
```

The default `AssistantMode=local` keeps local development usable without a Lex bot. Lex has request-based charges; consult the AWS Lex pricing page before scaling usage. The frontend tells planners that request text is sent to Singapore and names are redacted first.

Bedrock is an optional mode (`AssistantMode=bedrock`) for accounts with approved model access. When Bedrock is unavailable, the Lambda falls back to the same local rule matching and labels the response accordingly. Keep the local mode selected while AWS model access is unavailable.

## Budget and cleanup

This workload is designed for a short hackathon demo: DynamoDB uses on-demand capacity, the solver runs only when requested, and local rule matching does not invoke a model. Check the AWS Billing console for current charges and credits. Delete the CloudFormation stack after the demo to stop ongoing resource charges; retain or remove the Amplify app separately.
