"""API Gateway Lambda for the single-planner MVP."""
import csv
import io
import json
import os
import uuid
from decimal import Decimal
from datetime import datetime, timezone
import boto3

ddb = boto3.resource("dynamodb")
table = ddb.Table(os.environ["DATA_TABLE"])
sfn = boto3.client("stepfunctions")


def response(status, body):
    return {"statusCode": status, "headers": {"content-type": "application/json", "access-control-allow-origin": "*", "access-control-allow-headers": "content-type,authorization", "access-control-allow-methods": "GET,POST,PUT,OPTIONS"}, "body": json.dumps(body, default=lambda value: int(value) if isinstance(value, Decimal) and value % 1 == 0 else float(value) if isinstance(value, Decimal) else str(value))}


def body_of(event):
    raw = event.get("body") or "{}"
    return json.loads(raw)


def csv_of(event):
    raw = event.get("body", "")
    if event.get("isBase64Encoded"):
        import base64
        raw = base64.b64decode(raw).decode("utf-8-sig")
    if raw.lstrip().startswith("{"):
        raw = json.loads(raw).get("csv", "")
    return raw


def handler(event, context):
    if event.get("httpMethod") == "OPTIONS":
        return response(204, {})
    path = event.get("path", "/")
    method = event.get("httpMethod", "GET")
    try:
        if path == "/weddings" and method == "POST":
            data = body_of(event)
            wid = str(uuid.uuid4())
            sub = event.get("requestContext", {}).get("authorizer", {}).get("claims", {}).get("sub")
            table.put_item(Item={"pk": wid, "sk": "WEDDING", "owner_sub": sub, "name": data.get("name", "Winter Wedding"), "separate_pairs": [], "pinned_assignments": {}, "assignments": {}, "created_at": datetime.now(timezone.utc).isoformat()})
            return response(201, {"wedding_id": wid})
        wid = event.get("pathParameters", {}).get("wedding_id") or (event.get("queryStringParameters") or {}).get("wedding_id")
        if not wid:
            return response(400, {"error": "wedding_id is required"})
        wedding_record = table.get_item(Key={"pk": wid, "sk": "WEDDING"}).get("Item")
        sub = event.get("requestContext", {}).get("authorizer", {}).get("claims", {}).get("sub")
        if not wedding_record or (wedding_record.get("owner_sub") and wedding_record.get("owner_sub") != sub):
            return response(404, {"error": "Wedding not found"})
        if path.endswith("/guests/import") and method == "POST":
            raw = csv_of(event)
            rows = list(csv.DictReader(io.StringIO(raw.lstrip("\ufeff"))))
            required = {"id", "name"}
            if not rows or not required.issubset(rows[0]):
                return response(400, {"error": "CSV requires id and name columns, with at least one data row."})
            errors = []
            seen = set()
            for line, row in enumerate(rows, start=2):
                gid = (row.get("id") or "").strip()
                if not gid or not (row.get("name") or "").strip(): errors.append(f"Row {line}: id and name are required.")
                if gid in seen: errors.append(f"Row {line}: duplicate guest id '{gid}'.")
                seen.add(gid)
            if errors: return response(400, {"error": "CSV was not imported.", "details": errors[:50]})
            with table.batch_writer() as batch:
                for r in rows:
                    guest = {"pk": wid, "sk": "GUEST#" + r["id"].strip(), "id": r["id"].strip(), "name": r["name"].strip(), "rsvp": (r.get("rsvp") or "attending").strip().lower(), "family_id": (r.get("family_id") or "").strip(), "wheelchair": (r.get("wheelchair") or "").lower() in ("1", "true", "yes"), "prefers_warm": (r.get("prefers_warm") or "").lower() in ("1", "true", "yes"), "preferences": {"table_ids": [x.strip() for x in (r.get("preferred_table_ids") or "").split("|") if x.strip()]}}
                    batch.put_item(Item=guest)
            return response(200, {"imported": len(rows)})
        if path.endswith("/tables/import") and method == "POST":
            raw = csv_of(event)
            rows = list(csv.DictReader(io.StringIO(raw.lstrip("\ufeff"))))
            if not rows or not {"id", "name", "capacity"}.issubset(rows[0]):
                return response(400, {"error": "CSV requires id, name, and capacity columns."})
            errors = []
            seen = set()
            for line, row in enumerate(rows, start=2):
                tid = (row.get("id") or "").strip()
                if not tid or not (row.get("name") or "").strip(): errors.append(f"Row {line}: id and name are required.")
                if tid in seen: errors.append(f"Row {line}: duplicate table id '{tid}'.")
                seen.add(tid)
                try:
                    if int(row.get("capacity", "")) < 0: raise ValueError()
                except ValueError: errors.append(f"Row {line}: capacity must be a non-negative whole number.")
            if errors: return response(400, {"error": "CSV was not imported.", "details": errors[:50]})
            with table.batch_writer() as batch:
                for r in rows:
                    batch.put_item(Item={"pk": wid, "sk": "TABLE#" + r["id"].strip(), "id": r["id"].strip(), "name": r["name"].strip(), "capacity": int(r["capacity"]), "warm": (r.get("warm") or "").lower() in ("1", "true", "yes"), "wheelchair_accessible": (r.get("wheelchair_accessible") or "").lower() in ("1", "true", "yes")})
            return response(200, {"imported": len(rows)})
        if path.endswith("/solve") and method == "POST":
            job_id = str(uuid.uuid4())
            table.put_item(Item={"pk": wid, "sk": "JOB#" + job_id, "status": "RUNNING", "created_at": datetime.now(timezone.utc).isoformat()})
            sfn.start_execution(stateMachineArn=os.environ["STATE_MACHINE_ARN"], name=job_id, input=json.dumps({"wedding_id": wid, "job_id": job_id}))
            return response(202, {"job_id": job_id, "status": "RUNNING"})
        if path.endswith("/job") and method == "GET":
            job_id = (event.get("queryStringParameters") or {}).get("job_id")
            item = table.get_item(Key={"pk": wid, "sk": "JOB#" + str(job_id)}).get("Item") if job_id else None
            return response(200, item or {"error": "Job not found"})
        if path.endswith("/data") and method == "GET":
            items = table.query(KeyConditionExpression="pk = :pk", ExpressionAttributeValues={":pk": wid}).get("Items", [])
            return response(200, {"items": items})
        if path.endswith("/pin") and method == "POST":
            data = body_of(event)
            wedding = wedding_record
            pins = wedding.get("pinned_assignments", {})
            assignments = wedding.get("assignments", {}).copy()
            guest_id, target = data.get("guest_id"), data.get("table_id")
            if target:
                guest = table.get_item(Key={"pk": wid, "sk": "GUEST#" + guest_id}).get("Item")
                target_table = table.get_item(Key={"pk": wid, "sk": "TABLE#" + target}).get("Item")
                if not guest or not target_table:
                    return response(404, {"error": "Guest or target table not found"})
                if guest.get("wheelchair") and not target_table.get("wheelchair_accessible"):
                    return response(400, {"error": "This guest needs an accessible table."})
                occupied = sum(1 for gid, tid in assignments.items() if tid == target and gid != guest_id)
                if occupied >= int(target_table.get("capacity", 0)):
                    return response(400, {"error": "That table is full."})
                for pair in wedding.get("separate_pairs", []):
                    other = pair.get("guest_b") if pair.get("guest_a") == guest_id else pair.get("guest_a") if pair.get("guest_b") == guest_id else None
                    if other and assignments.get(other) == target:
                        return response(400, {"error": "This move conflicts with a keep-apart rule."})
                assignments[guest_id] = target
                pins[guest_id] = target
            else:
                pins.pop(guest_id, None)
            wedding["pinned_assignments"] = pins
            wedding["assignments"] = assignments
            table.put_item(Item=wedding)
            return response(200, {"pinned_assignments": pins, "assignments": assignments})
        if path.endswith("/separate-pairs") and method == "POST":
            data = body_of(event)
            wedding = wedding_record
            pairs = wedding.get("separate_pairs", [])
            pair = {"guest_a": data.get("guest_a"), "guest_b": data.get("guest_b")}
            if pair["guest_a"] and pair["guest_b"] and pair["guest_a"] != pair["guest_b"]:
                pairs.append(pair)
            wedding["separate_pairs"] = pairs
            table.put_item(Item=wedding)
            return response(200, {"separate_pairs": pairs})
        if event.get("pathParameters", {}).get("guest_id") and method == "PUT":
            data = body_of(event)
            gid = event.get("pathParameters", {}).get("guest_id")
            old = table.get_item(Key={"pk": wid, "sk": "GUEST#" + gid}).get("Item")
            if not old:
                return response(404, {"error": "Guest not found"})
            allowed = {k: data[k] for k in ("name", "rsvp", "family_id", "wheelchair", "prefers_warm", "preferences") if k in data}
            table.update_item(Key={"pk": wid, "sk": "GUEST#" + gid}, UpdateExpression="SET " + ", ".join(f"#{k}=:{k}" for k in allowed), ExpressionAttributeNames={f"#{k}": k for k in allowed}, ExpressionAttributeValues={f":{k}": v for k, v in allowed.items()})
            return response(200, {"updated": gid})
        return response(404, {"error": "Route not found"})
    except Exception as exc:
        return response(500, {"error": str(exc)})
