#!/usr/bin/env python3
"""Generate the fictional Cedar Point Office Building sample project. Standard library only.

A forward pass over the base schedule produces logic that is clean by construction. The conflicts
listed in backend/eval/expected_conflicts.json are then seeded on purpose, along with near-miss
decoys that sit exactly on a rule's boundary and must not be flagged.

The conflict list is written by hand rather than derived from this script or from the checkers,
so the evaluation stays an independent comparison.

Dependency loops cannot be scheduled in real P6. The loop here also appears in schedule.xer so
that the two schedule formats stay equivalent; treat that file as a parser test, not a true export.

Steel design and shop drawing PDFs come from drawings.py.

Run from the repository root: python3 sample_data/generate.py
"""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

from drawings import write_drawings

OUTPUT = Path(__file__).resolve().parent
DATA_DATE = date(2027, 1, 4)
PROJECT_START = date(2026, 8, 3)

PARTIES = {
    "owner": ("Cedar Point Development (Owner)", "owner"),
    "arch": ("Linden Street Architects", "architect"),
    "struct": ("Keystone Structural Engineers", "structural"),
    "mep": ("Meridian MEP Consultants", "mep"),
    "gc": ("Granite Peak General Contractors", "gc"),
    "hvac": ("Northwind Mechanical", "hvac"),
    "elec": ("Brightline Electric", "electrical"),
    "plumb": ("Clearwater Plumbing", "plumbing"),
    "fire": ("Sentinel Fire Protection", "fire_protection"),
    "proc": ("Granite Peak Procurement", "procurement"),
}

# id, name, party, type, calendar days, finish-to-start predecessors
ACTIVITIES = [
    ("A1000", "Notice to proceed", "owner", "milestone", 0, []),
    ("A1010", "Building permit issued", "owner", "approval", 14, ["A1000"]),
    ("A1020", "Mobilize site", "gc", "task", 7, ["A1010"]),
    ("A1030", "Excavation and shoring", "gc", "task", 28, ["A1020"]),
    ("A1040", "Foundations", "gc", "task", 35, ["A1030"]),
    ("A1050", "Foundation inspection", "gc", "inspection", 2, ["A1040"]),
    ("A1060", "Foundations complete", "gc", "milestone", 0, ["A1050"]),
    ("A1070", "Structural steel erection L1-L3", "gc", "task", 35, ["A1060"]),
    ("A1080", "Structural steel erection L4-L6", "gc", "task", 35, ["A1070"]),
    ("A1090", "Top out", "gc", "milestone", 0, ["A1080"]),
    ("A1100", "Metal deck and slabs L1-L3", "gc", "task", 28, ["A1070"]),
    ("A1110", "Metal deck and slabs L4-L6", "gc", "task", 28, ["A1080", "A1100"]),
    ("A1120", "Exterior framing and curtain wall", "gc", "task", 56, ["A1090"]),
    ("A1130", "Roofing", "gc", "task", 28, ["A1090"]),
    ("A1140", "Dry-in", "gc", "milestone", 0, ["A1120", "A1130"]),
    ("A1150", "Site utilities", "gc", "task", 21, ["A1020"]),
    ("A1200", "Underground plumbing", "plumb", "task", 21, ["A1030"]),
    ("A1210", "Main electrical room preparation", "elec", "task", 14, ["A1110"]),
    ("A1220", "Install main switchgear", "elec", "install", 21, ["A1210"]),
    ("A1230", "Switchgear inspection", "elec", "inspection", 3, ["A1220"]),
    ("A1240", "Permanent power energized", "elec", "milestone", 0, ["A1230"]),
    ("A1250", "Install emergency generator", "elec", "install", 14, ["A1210"]),
    ("A1260", "Generator load test", "elec", "inspection", 3, ["A1250", "A1240"]),
    ("A1300", "Ductwork rough-in L1-L3", "hvac", "task", 28, ["A1100"]),
    ("A1310", "Ductwork rough-in L4-L6", "hvac", "task", 28, ["A1300", "A1110"]),
    ("A1320", "Install air handling units", "hvac", "install", 21, ["A1130"]),
    ("A1330", "Install chillers", "hvac", "install", 21, ["A1130"]),
    ("A1340", "Install cooling tower", "hvac", "install", 10, ["A1130"]),
    ("A1350", "HVAC piping", "hvac", "task", 35, ["A1320"]),
    ("A1370", "Install VAV boxes", "hvac", "install", 14, ["A1350"]),
    ("A1360", "Building automation controls", "hvac", "install", 28, ["A1370"]),
    ("A1400", "Plumbing rough-in L1-L3", "plumb", "task", 28, ["A1100"]),
    ("A1410", "Plumbing rough-in L4-L6", "plumb", "task", 28, ["A1400", "A1110"]),
    ("A1420", "Rough plumbing inspection", "plumb", "inspection", 3, ["A1410"]),
    ("A1500", "Branch conduit rough-in L1-L3", "elec", "task", 28, ["A1100"]),
    ("A1510", "Branch conduit rough-in L4-L6", "elec", "task", 28, ["A1500", "A1110"]),
    ("A1520", "Install electrical panels", "elec", "install", 14, ["A1510"]),
    ("A1530", "Rough electrical inspection", "elec", "inspection", 3, ["A1520"]),
    ("A1600", "Sprinkler mains L1-L3", "fire", "task", 21, ["A1300"]),
    ("A1605", "Fire marshal plan approval", "fire", "approval", 35, ["A1090"]),
    ("A1610", "Sprinkler mains L4-L6", "fire", "task", 21, ["A1600", "A1310"]),
    ("A1620", "Install fire pump", "fire", "install", 10, ["A1130"]),
    ("A1630", "Fire alarm rough-in", "fire", "task", 21, ["A1510"]),
    ("A1640", "Sprinkler hydrostatic test", "fire", "inspection", 3, ["A1610", "A1620"]),
    ("A1700", "Elevator hoistway preparation", "gc", "task", 14, ["A1140"]),
    ("A1710", "Install elevators", "gc", "install", 42, ["A1700"]),
    ("A1720", "Elevator state inspection", "gc", "inspection", 3, ["A1710", "A1240"]),
    ("A1800", "Interior framing", "gc", "task", 35, ["A1130"]),
    ("A1810", "Above-ceiling inspection", "gc", "inspection", 3, ["A1420", "A1530", "A1640", "A1310"]),
    # Drywall is held only by the gate in gates.csv, which is what makes it a seeded conflict.
    ("A1820", "Drywall", "gc", "task", 28, ["A1800"]),
    ("A1830", "Ceiling grid and close-up", "gc", "task", 21, ["A1820"]),
    ("A1840", "Painting", "gc", "task", 21, ["A1830"]),
    ("A1850", "Flooring", "gc", "task", 21, ["A1840"]),
    ("A1860", "Millwork and doors", "gc", "task", 21, ["A1850"]),
    ("A1870", "Exterior sitework and paving", "gc", "task", 28, ["A1120"]),
    ("A1880", "Remove temporary power", "elec", "task", 7, ["A1210"]),
    ("A1900", "HVAC start-up and balancing", "hvac", "task", 14, ["A1360", "A1240"]),
    ("A1910", "Functional performance testing", "mep", "task", 14, ["A1900"]),
    ("A1920", "Fire alarm acceptance test", "fire", "inspection", 3, ["A1630", "A1640", "A1240"]),
    ("A1930", "Final building inspection", "gc", "inspection", 5, ["A1860", "A1910", "A1920", "A1720", "A1260"]),
    ("A1940", "Temporary certificate of occupancy", "owner", "milestone", 0, ["A1930"]),
    ("A1950", "Punch list", "gc", "task", 21, ["A1940"]),
    ("A1960", "Substantial completion", "owner", "milestone", 0, ["A1950"]),
]  # fmt: skip

# predecessor, successor, type, lag: relationships beyond the base finish-to-start logic.
EXTRA_DEPENDENCIES = [
    # Seeded conflicts
    ("A1300", "A1400", "SS", 7),  # plumbing was meant to follow ductwork by a week
    ("A1310", "A1410", "FF", 3),
    ("A1240", "A1880", "SF", 0),  # temporary power is removed before permanent power is live
    ("A1360", "A1350", "FS", 0),  # closes a loop: piping, VAV boxes, controls, piping
    # Decoy: start-to-start lag met to the exact day
    ("A1500", "A1510", "SS", 35),
]

GATES = [
    ("A1820", "A1810"),  # seeded: drywall starts before the above-ceiling inspection finishes
    ("A1620", "A1605"),  # seeded: fire pump starts before the fire marshal approves the plans
    ("A1240", "A1230"),  # decoy: the milestone falls exactly on the gate's finish date
    ("A1830", "A1530"),  # decoy: well clear of the gate
]


def forward_pass() -> dict[str, tuple[date, date]]:
    dates: dict[str, tuple[date, date]] = {}
    for external_id, _, _, _, duration, predecessors in ACTIVITIES:
        start = max((dates[p][1] for p in predecessors), default=PROJECT_START)
        dates[external_id] = (start, start + timedelta(days=duration))
    return dates


def build_activities() -> list[dict]:
    dates = forward_pass()
    # Seeded: flooring is planned to start six days before painting finishes.
    start, finish = dates["A1850"]
    dates["A1850"] = (start - timedelta(days=6), finish)
    # Decoy: out of sequence, but both activities are complete, so it must be suppressed.
    start, finish = dates["A1050"]
    dates["A1050"] = (start - timedelta(days=2), finish)

    rows = []
    for external_id, name, party, activity_type, _, _ in ACTIVITIES:
        start, finish = dates[external_id]
        if finish <= DATA_DATE:
            status, actual_start, actual_finish = "complete", start, finish
        elif start <= DATA_DATE:
            status, actual_start, actual_finish = "in_progress", start, None
        else:
            status, actual_start, actual_finish = "not_started", None, None
        rows.append(
            {
                "external_id": external_id,
                "name": name,
                "party": PARTIES[party][0],
                "discipline": PARTIES[party][1],
                "planned_start": start,
                "planned_finish": finish,
                "actual_start": actual_start,
                "actual_finish": actual_finish,
                "status": status,
                "activity_type": activity_type,
                "is_milestone": activity_type == "milestone",
            }
        )
    return rows


def build_dependencies() -> list[dict]:
    rows = [
        {"predecessor_id": p, "successor_id": activity[0], "type": "FS", "lag_days": 0}
        for activity in ACTIVITIES
        for p in activity[5]
    ]
    rows += [
        {"predecessor_id": p, "successor_id": s, "type": t, "lag_days": lag}
        for p, s, t, lag in EXTRA_DEPENDENCIES
    ]
    return rows


def build_submittals() -> list[dict]:
    d = date.fromisoformat
    rows = [
        # id, name, party, submitted, required, approved, status, links
        ("S-01", "Structural steel L1-L3 shop drawings", "struct", "2026-09-20", "2026-10-21", "2026-10-20", "approved", "A1070"),
        # Seeded: steel erection started 2026-12-02, twelve days before this approval.
        ("S-03", "Structural steel L4-L6 shop drawings", "struct", "2026-11-10", "2026-11-30", "2026-12-14", "approved", "A1080"),
        ("S-02", "Curtain wall shop drawings", "arch", "2026-11-15", "2026-12-20", "2026-12-15", "approved", "A1120"),
        ("S-04", "Switchgear shop drawings", "elec", "2026-07-01", "2026-08-12", "2026-08-10", "approved", "A1220"),
        # Seeded: approved 38 days after the generator's latest order date of 2026-10-13.
        ("S-05", "Emergency generator submittal", "elec", "2026-10-01", "2026-11-15", "2026-11-20", "approved", "A1250"),
        # Decoy: approved on the exact latest order date for the AHUs.
        ("S-06", "Air handling unit submittal", "hvac", "2026-08-01", "2026-09-06", "2026-09-06", "approved", "A1320"),
        # Decoy: approved one day ahead of the latest order date for the chillers.
        ("S-07", "Chiller submittal", "hvac", "2026-07-15", "2026-08-17", "2026-08-16", "approved", "A1330"),
        ("S-08", "Cooling tower submittal", "hvac", "2026-09-01", "2026-10-05", "2026-10-01", "approved", "A1340"),
        ("S-09", "Elevator shop drawings", "gc", "2026-07-01", "2026-08-11", "2026-08-10", "approved", "A1710"),
        ("S-10", "Fire pump submittal", "fire", "2026-09-01", "2026-10-05", "2026-10-01", "approved", "A1620"),
        # Seeded: still in review past its required date, with ductwork already under way.
        ("S-11", "Ductwork shop drawings", "hvac", "2026-11-15", "2026-12-15", None, "in_review", "A1300;A1310"),
        ("S-12", "Sprinkler layout drawings", "fire", "2026-12-10", "2027-01-15", None, "in_review", "A1600;A1610"),
        # Seeded: due ten days after the controllers' latest order date of 2027-02-10.
        ("S-13", "Building automation submittal", "mep", "2027-01-02", "2027-02-20", None, "submitted", "A1360"),
        # Seeded: due ten days after ceiling close-up is planned to start.
        ("S-14", "Reflected ceiling plans", "arch", None, "2027-04-17", None, "not_submitted", "A1830"),
        # Decoy: due on the exact day millwork starts.
        ("S-15", "Millwork shop drawings", "arch", None, "2027-06-09", None, "not_submitted", "A1860"),
    ]  # fmt: skip
    return [
        {
            "external_id": row[0],
            "name": row[1],
            "party": PARTIES[row[2]][0],
            "discipline": PARTIES[row[2]][1],
            "submitted_date": d(row[3]) if row[3] else None,
            "required_approval_date": d(row[4]),
            "approved_date": d(row[5]) if row[5] else None,
            "status": row[6],
            "linked_activity_ids": row[7],
        }
        for row in rows
    ]


def build_procurement() -> list[dict]:
    d = date.fromisoformat
    rows = [
        # id, name, party, submittal, lead, order, delivery, on site, install, inspection
        # Seeded: the vendor's delivery date falls 12 days after installation starts.
        ("P-01", "Main switchgear", "proc", "S-04", 180, "2026-07-15", "2027-03-01", "2027-02-10", "A1220", "A1230"),
        # Seeded: late approval, late order, and late delivery on one item.
        ("P-02", "Emergency generator", "proc", "S-05", 120, "2026-11-22", "2027-03-22", "2027-02-10", "A1250", "A1260"),
        # Decoy: order, approval, and delivery all land on their exact boundaries.
        ("P-03", "Air handling units", "proc", "S-06", 150, "2026-09-06", "2027-02-03", "2027-02-03", "A1320", None),
        # Decoy: everything lands one day clear of its boundary.
        ("P-04", "Chillers", "proc", "S-07", 170, "2026-08-16", "2027-02-02", "2027-02-03", "A1330", None),
        # Seeded: not ordered yet, so 100 days from the data date overshoots the on-site date.
        ("P-05", "Cooling tower", "proc", "S-08", 100, None, None, "2027-01-27", "A1340", None),
        # Seeded: ordered too late for the on-site date, though still ahead of installation.
        ("P-06", "Elevators", "proc", "S-09", 200, "2026-08-20", "2027-03-08", "2027-03-01", "A1710", "A1720"),
        ("P-07", "Fire pump", "proc", "S-10", 90, "2026-10-05", "2027-01-20", "2027-02-01", "A1620", "A1640"),
        # Seeded through S-13.
        ("P-08", "Building automation controllers", "proc", "S-13", 56, None, "2027-04-07", "2027-04-07", "A1360", None),
    ]  # fmt: skip
    return [
        {
            "external_id": row[0],
            "name": row[1],
            "party": PARTIES[row[2]][0],
            "discipline": PARTIES[row[2]][1],
            "linked_submittal_id": row[3],
            "lead_time_days": row[4],
            "order_date": d(row[5]) if row[5] else None,
            "expected_delivery": d(row[6]) if row[6] else None,
            "required_on_site_date": d(row[7]),
            "install_activity_id": row[8],
            "inspection_activity_id": row[9],
        }
        for row in rows
    ]


def write_csv(name: str, rows: list[dict]) -> None:
    with (OUTPUT / name).open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(
            {key: "" if value is None else value for key, value in row.items()} for row in rows
        )


def write_xer(activities: list[dict], dependencies: list[dict]) -> None:
    """Write the same schedule in XER form. Gates, submittals, and items stay in their CSVs."""

    def table(name: str, fields: list[str], rows: list[list]) -> list[str]:
        lines = [f"%T\t{name}", "%F\t" + "\t".join(fields)]
        lines += ["%R\t" + "\t".join(str(cell) for cell in row) for row in rows]
        return lines

    def stamp(value: date | None, time: str) -> str:
        return f"{value.isoformat()} {time}" if value else ""

    party_names = sorted({row["party"] for row in activities})
    code_ids = {name: 500 + index for index, name in enumerate(party_names)}
    task_ids = {row["external_id"]: 1000 + index for index, row in enumerate(activities)}
    status_codes = {
        "not_started": "TK_NotStart",
        "in_progress": "TK_Active",
        "complete": "TK_Complete",
    }

    lines = ["ERMHDR\t21.12\t2027-01-04\tProject\tadmin\tsample\tdb\tProject Management\tUSD"]
    lines += table(
        "PROJECT",
        ["proj_id", "proj_short_name", "last_recalc_date"],
        [[1, "CEDAR-POINT", stamp(DATA_DATE, "08:00")]],
    )
    lines += table("CALENDAR", ["clndr_id", "day_hr_cnt"], [[1, 8]])
    lines += table("PROJWBS", ["wbs_id", "proj_id", "wbs_name"], [[10, 1, "Cedar Point"]])
    lines += table("ACTVTYPE", ["actv_code_type_id", "actv_code_type"], [[1, "RESP"]])
    lines += table(
        "ACTVCODE",
        ["actv_code_id", "actv_code_type_id", "short_name", "actv_code_name"],
        [[code_ids[name], 1, f"P{code_ids[name]}", name] for name in party_names],
    )
    lines += table(
        "TASK",
        [
            "task_id", "proj_id", "wbs_id", "clndr_id", "task_code", "task_name", "task_type",
            "status_code", "target_start_date", "target_end_date", "act_start_date", "act_end_date",
        ],
        [
            [
                task_ids[row["external_id"]], 1, 10, 1, row["external_id"], row["name"],
                "TT_Mile" if row["is_milestone"] else "TT_Task", status_codes[row["status"]],
                stamp(row["planned_start"], "08:00"), stamp(row["planned_finish"], "17:00"),
                stamp(row["actual_start"], "08:00"), stamp(row["actual_finish"], "17:00"),
            ]
            for row in activities
        ],
    )  # fmt: skip
    lines += table(
        "TASKACTV",
        ["task_id", "actv_code_type_id", "actv_code_id"],
        [[task_ids[row["external_id"]], 1, code_ids[row["party"]]] for row in activities],
    )
    lines += table(
        "TASKPRED",
        ["task_pred_id", "task_id", "pred_task_id", "pred_type", "lag_hr_cnt"],
        [
            [
                5000 + index,
                task_ids[row["successor_id"]],
                task_ids[row["predecessor_id"]],
                f"PR_{row['type']}",
                row["lag_days"] * 8,
            ]
            for index, row in enumerate(dependencies)
        ],
    )
    lines.append("%E")
    (OUTPUT / "schedule.xer").write_bytes(("\r\n".join(lines) + "\r\n").encode("cp1252"))


def main() -> None:
    activities = build_activities()
    dependencies = build_dependencies()
    write_csv("activities.csv", activities)
    write_csv("dependencies.csv", dependencies)
    write_csv(
        "gates.csv",
        [{"gated_activity_id": gated, "gate_activity_id": gate} for gated, gate in GATES],
    )
    write_csv("submittals.csv", build_submittals())
    write_csv("procurement.csv", build_procurement())
    write_xer(activities, dependencies)
    write_drawings()
    print(f"{len(activities)} activities, {len(dependencies)} dependencies, {len(GATES)} gates")


if __name__ == "__main__":
    main()
