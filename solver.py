"""Constraint based seating planner.

The solver keeps accessibility, capacity and separation rules hard. Warmth and
table preferences are weighted objectives, so an awkward preference collision
never makes an otherwise valid seating plan impossible.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class InfeasiblePlan(ValueError):
    pass


def solve_seating(payload: dict[str, Any], time_limit_seconds: int = 20) -> dict[str, Any]:
    try:
        from ortools.sat.python import cp_model
    except ImportError as exc:  # pragma: no cover - exercised by deployment packaging
        raise RuntimeError("The OR-Tools dependency is required to solve seating plans.") from exc

    guests = [g for g in payload.get("guests", []) if g.get("rsvp", "attending") != "declined"]
    tables = payload.get("tables", [])
    if not guests:
        return {"assignments": {}, "score": 0, "unassigned": [], "summary": "No attending guests to seat."}
    if not tables:
        raise InfeasiblePlan("Add at least one table before generating a seating plan.")

    ids = [str(g.get("id", "")).strip() for g in guests]
    table_ids = [str(t.get("id", "")).strip() for t in tables]
    if not all(ids) or len(set(ids)) != len(ids):
        raise ValueError("Every guest must have a unique, non-empty id.")
    if not all(table_ids) or len(set(table_ids)) != len(table_ids):
        raise ValueError("Every table must have a unique, non-empty id.")
    caps = [int(t.get("capacity", 0)) for t in tables]
    if any(c < 0 for c in caps):
        raise ValueError("Table capacity cannot be negative.")
    total_capacity = sum(caps)
    if total_capacity < len(guests):
        raise InfeasiblePlan(f"There are {len(guests)} attending guests but only {total_capacity} seats.")

    guest_index = {g["id"]: i for i, g in enumerate(guests)}
    table_index = {t["id"]: i for i, t in enumerate(tables)}
    model = cp_model.CpModel()
    x = [[model.NewBoolVar(f"seat_{i}_{j}") for j in range(len(tables))] for i in range(len(guests))]
    for i in range(len(guests)):
        model.AddExactlyOne(x[i])
    for j, table in enumerate(tables):
        model.Add(sum(x[i][j] for i in range(len(guests))) <= caps[j])

    for i, guest in enumerate(guests):
        if guest.get("wheelchair") or guest.get("accessible_seating"):
            eligible = [j for j, t in enumerate(tables) if t.get("wheelchair_accessible", t.get("accessible", False))]
            if not eligible:
                raise InfeasiblePlan(f"{guest.get('name', ids[i])} needs accessible seating, but no table is marked accessible.")
            model.Add(sum(x[i][j] for j in eligible) == 1)

    prior = payload.get("previous_assignments", {})
    for pair in payload.get("separate_pairs", []):
        a, b = pair.get("guest_a"), pair.get("guest_b")
        if a not in guest_index or b not in guest_index or a == b:
            continue
        for j in range(len(tables)):
            model.Add(x[guest_index[a]][j] + x[guest_index[b]][j] <= 1)

    # A manual placement is an explicit planner override and remains fixed on re-solves.
    pinned = payload.get("pinned_assignments", {})
    for guest_id, table_id in pinned.items():
        if guest_id in guest_index and table_id in table_index:
            model.Add(x[guest_index[guest_id]][table_index[table_id]] == 1)

    preference_objective = []
    preference_weights = {}
    for i, guest in enumerate(guests):
        preferences = guest.get("preferences", {}) or {}
        desired = set(preferences.get("table_ids", []))
        for j, table in enumerate(tables):
            weight = 0
            if preferences.get("warm") or guest.get("prefers_warm"):
                weight += 10 if table.get("warm", table.get("away_from_draught", False)) else 0
            if table["id"] in desired:
                weight += 8
            if guest.get("family_id") and table.get("family_ids") and guest["family_id"] in table["family_ids"]:
                weight += 3
            if weight:
                preference_weights[(i, j)] = weight
                preference_objective.append(weight * x[i][j])

    # Preserve an existing valid plan when preference scores tie. Scale soft
    # scores above the maximum possible number of retained seats so this is a
    # secondary objective, not a reason to ignore a better preference score.
    stability_objective = [
        x[guest_index[guest_id]][table_index[table_id]]
        for guest_id, table_id in prior.items()
        if guest_id in guest_index and table_id in table_index
    ]
    if preference_objective or stability_objective:
        model.Maximize(sum(preference_objective) * (len(guests) + 1) + sum(stability_objective))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(1, min(int(time_limit_seconds), 60))
    solver.parameters.num_search_workers = 4
    solver.parameters.random_seed = 17
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise InfeasiblePlan("No seating plan satisfies the capacity, accessibility, separation, and saved-placement rules. Remove or change a constraint and try again.")

    assignments = {}
    for i, guest in enumerate(guests):
        for j, table in enumerate(tables):
            if solver.Value(x[i][j]):
                assignments[guest["id"]] = table["id"]
                break
    counts = {table["id"]: sum(1 for t in assignments.values() if t == table["id"]) for table in tables}
    moved = [gid for gid, tid in assignments.items() if gid in prior and prior[gid] != tid]
    additions = [gid for gid in assignments if gid not in prior]
    removed = [gid for gid in prior if gid not in assignments]
    return {
        "assignments": assignments,
        "table_counts": counts,
        "score": sum(preference_weights.get((guest_index[gid], table_index[tid]), 0) for gid, tid in assignments.items()),
        "optimal": status == cp_model.OPTIMAL,
        "change_summary": {"moved_guest_ids": moved, "new_guest_ids": additions, "removed_guest_ids": removed},
        "summary": f"Seated {len(assignments)} guests across {len(tables)} tables; {len(moved)} existing guests moved.",
    }


if __name__ == "__main__":
    print("Shaadi Seating Solver core. Run the app or call solve_seating() with wedding data.")
