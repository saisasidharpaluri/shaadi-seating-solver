"""Generate deterministic, synthetic 400-guest wedding data for demos."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def generate(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    guests_path = output / "demo-400-guests.csv"
    tables_path = output / "demo-50-tables.csv"
    constraints_path = output / "demo-constraints.json"

    guest_rows = []
    for number in range(1, 401):
        guest_id = f"guest-{number:03d}"
        name = f"Guest {number:03d}"
        if number == 1:
            name = "Nani Sharma"
        elif number == 2:
            name = "Nana Sharma"
        elif number == 3:
            name = "Uncle Raj"
        elif number == 4:
            name = "Uncle Vijay"
        guest_rows.append({
            "id": guest_id,
            "name": name,
            "rsvp": "attending",
            "family_id": f"family-{(number - 1) // 20 + 1:02d}",
            "wheelchair": "true" if number in (10, 40, 80, 120, 160, 200, 240, 280, 320, 360) else "false",
            "prefers_warm": "true" if number <= 36 else "false",
            "preferred_table_ids": "table-01|table-02" if number <= 12 else "",
        })

    with guests_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(guest_rows[0]))
        writer.writeheader()
        writer.writerows(guest_rows)

    table_rows = [{
        "id": f"table-{number:02d}",
        "name": f"Table {number:02d}",
        "capacity": 8,
        "warm": "true" if number <= 12 else "false",
        "wheelchair_accessible": "true" if number <= 10 else "false",
    } for number in range(1, 51)]
    with tables_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(table_rows[0]))
        writer.writeheader()
        writer.writerows(table_rows)

    pairs = [{"guest_a": "guest-003", "guest_b": "guest-004"}]
    pairs.extend({"guest_a": f"guest-{number:03d}", "guest_b": f"guest-{number + 1:03d}"} for number in range(21, 40, 2))
    constraints = {"separate_pairs": pairs}
    constraints_path.write_text(json.dumps(constraints, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path(__file__).parents[1] / "samples")
    generate(parser.parse_args().output)
