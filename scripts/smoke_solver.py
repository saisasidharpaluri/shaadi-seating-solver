"""Run an end-to-end solver smoke check against the 400-guest fixtures."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from solver import solve_seating


ROOT = Path(__file__).parents[1]
SAMPLES = ROOT / "samples"


def truth(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes"}


with (SAMPLES / "demo-400-guests.csv").open(encoding="utf-8-sig", newline="") as file:
    guests = []
    for row in csv.DictReader(file):
        guests.append({
            "id": row["id"], "name": row["name"], "rsvp": row["rsvp"],
            "family_id": row["family_id"], "wheelchair": truth(row["wheelchair"]),
            "prefers_warm": truth(row["prefers_warm"]),
            "preferences": {"table_ids": [x for x in row["preferred_table_ids"].split("|") if x]},
        })
with (SAMPLES / "demo-50-tables.csv").open(encoding="utf-8-sig", newline="") as file:
    tables = [{
        "id": row["id"], "name": row["name"], "capacity": int(row["capacity"]),
        "warm": truth(row["warm"]), "wheelchair_accessible": truth(row["wheelchair_accessible"]),
    } for row in csv.DictReader(file)]
constraints = json.loads((SAMPLES / "demo-constraints.json").read_text(encoding="utf-8"))

result = solve_seating({"guests": guests, "tables": tables, **constraints})
assignment = result["assignments"]
table_by_id = {table["id"]: table for table in tables}
guest_by_id = {guest["id"]: guest for guest in guests}
assert len(assignment) == 400
assert set(assignment) == set(guest_by_id)
for table_id, count in result["table_counts"].items():
    assert count <= table_by_id[table_id]["capacity"]
for guest_id, table_id in assignment.items():
    if guest_by_id[guest_id]["wheelchair"]:
        assert table_by_id[table_id]["wheelchair_accessible"]
for pair in constraints["separate_pairs"]:
    assert assignment[pair["guest_a"]] != assignment[pair["guest_b"]]
assert sum(1 for guest_id, table_id in assignment.items() if guest_by_id[guest_id]["prefers_warm"] and table_by_id[table_id]["warm"]) >= 30

changed_guests = [dict(guest, rsvp="declined") if guest["id"] == "guest-400" else guest for guest in guests]
revised = solve_seating({
    "guests": changed_guests,
    "tables": tables,
    **constraints,
    "previous_assignments": assignment,
    "pinned_assignments": {"guest-001": "table-50"},
})
assert len(revised["assignments"]) == 399
assert "guest-400" not in revised["assignments"]
assert revised["assignments"]["guest-001"] == "table-50"
assert "guest-400" in revised["change_summary"]["removed_guest_ids"]
assert len(revised["change_summary"]["moved_guest_ids"]) <= 5

print(json.dumps({
    "initial": {"summary": result["summary"], "score": result["score"], "optimal": result["optimal"], "warm_preferences_met": sum(1 for guest_id, table_id in assignment.items() if guest_by_id[guest_id]["prefers_warm"] and table_by_id[table_id]["warm"])},
    "rsvp_update": {"summary": revised["summary"], "pinned_guest_table": revised["assignments"]["guest-001"], "removed_guest_ids": revised["change_summary"]["removed_guest_ids"]},
}))
