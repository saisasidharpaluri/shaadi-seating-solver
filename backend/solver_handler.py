import json
import os
import boto3
from solver import InfeasiblePlan, solve_seating

ddb = boto3.resource("dynamodb")
table = ddb.Table(os.environ["DATA_TABLE"])


def handler(event, context):
    wedding_id = event["wedding_id"]
    wedding = table.get_item(Key={"pk": wedding_id, "sk": "WEDDING"}).get("Item")
    if not wedding:
        raise ValueError("Wedding not found")
    guests = table.query(KeyConditionExpression="pk = :pk AND begins_with(sk, :prefix)", ExpressionAttributeValues={":pk": wedding_id, ":prefix": "GUEST#"}).get("Items", [])
    tables = table.query(KeyConditionExpression="pk = :pk AND begins_with(sk, :prefix)", ExpressionAttributeValues={":pk": wedding_id, ":prefix": "TABLE#"}).get("Items", [])
    previous = wedding.get("assignments", {})
    payload = {"guests": guests, "tables": tables, "separate_pairs": wedding.get("separate_pairs", []), "pinned_assignments": wedding.get("pinned_assignments", {}), "previous_assignments": previous}
    try:
        result = solve_seating(payload)
        wedding.update({"assignments": result["assignments"], "change_summary": result["change_summary"], "score": result["score"]})
        table.put_item(Item={"pk": wedding_id, "sk": "WEDDING", **wedding})
        table.update_item(Key={"pk": wedding_id, "sk": "JOB#" + event["job_id"]}, UpdateExpression="SET #s=:s, #r=:r", ExpressionAttributeNames={"#s": "status", "#r": "result"}, ExpressionAttributeValues={":s": "SUCCEEDED", ":r": result})
        return {"status": "SUCCEEDED", "result": result}
    except Exception as exc:
        table.update_item(Key={"pk": wedding_id, "sk": "JOB#" + event["job_id"]}, UpdateExpression="SET #s=:s, #e=:e", ExpressionAttributeNames={"#s": "status", "#e": "error"}, ExpressionAttributeValues={":s": "FAILED", ":e": str(exc)})
        return {"status": "FAILED", "error": str(exc)}
