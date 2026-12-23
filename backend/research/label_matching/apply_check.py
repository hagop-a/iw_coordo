#!/usr/bin/env python3
"""Apply the hand check in data/real/check/checklist.csv to the real answer keys.

Each checklist row needs a verdict:
  ok       the key is right (for an UNCLEAR row: you agree it stays set aside)
  wrong    the key is wrong; put the right beam id in correct_beam, or "none" if the label
           belongs to no beam
  unclear  you cannot tell which beam the label belongs to; it is set aside and not scored

The first run copies the keys to data/real/answers_before_check/ and always applies the
checklist to that copy, so the script can be rerun after editing the checklist. It writes
data/real/check/summary.md with the counts for the paper.

With --blind it only scores data/real/check_blind/blind_sample.csv (your blind re-marking)
against the current keys and changes nothing.

Run from backend/:  python -I research/label_matching/apply_check.py [--dry-run | --blind]
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "real"
CHECK = DATA / "check"
BEFORE = DATA / "answers_before_check"
VERDICTS = {"ok", "wrong", "unclear"}


def main(dry_run: bool) -> None:
    rows = list(csv.DictReader((CHECK / "checklist.csv").open()))
    problems = []
    for i, r in enumerate(rows, start=2):
        verdict = r["verdict"].strip().lower()
        if verdict not in VERDICTS:
            problems.append(f"line {i} {r['sheet']} {r['label']}: verdict '{r['verdict']}'")
        elif verdict == "wrong" and not r["correct_beam"].strip():
            problems.append(f"line {i} {r['sheet']} {r['label']}: wrong but no correct_beam")
    if problems:
        print(f"{len(problems)} rows need fixing before anything is applied:")
        print("\n".join(problems[:40]))
        sys.exit(1)

    if not BEFORE.exists() and not dry_run:
        shutil.copytree(DATA / "answers", BEFORE)
    source = BEFORE if BEFORE.exists() else DATA / "answers"

    by_sheet = defaultdict(list)
    for r in rows:
        by_sheet[r["sheet"]].append(r)
    today = dt.date.today().isoformat()
    lines = ["# Hand check of the real answer keys", "", f"Checked by the author, {today}.", ""]
    lines += [
        "| Sheet | Labels | Confirmed | Changed | Set aside | Restored |",
        "|---|---|---|---|---|---|",
    ]
    totals = defaultdict(int)
    changes = []
    for sheet_id, sheet_rows in by_sheet.items():
        answers = json.loads((source / f"{sheet_id}.json").read_text())
        unclear = list(answers.get("_unclear") or [])
        counts = defaultdict(int)
        for r in sheet_rows:
            label, verdict = r["label"], r["verdict"].strip().lower()
            was_unclear = label in unclear
            if verdict == "ok":
                counts["confirmed"] += 1
            elif verdict == "unclear":
                if not was_unclear:
                    unclear.append(label)
                    counts["set aside"] += 1
                    changes.append(
                        (sheet_id, label, r["text"], answers.get(label), "set aside", r["note"])
                    )
                else:
                    counts["confirmed"] += 1
            else:
                new = r["correct_beam"].strip()
                new = None if new.lower() == "none" else new
                if was_unclear:
                    unclear.remove(label)
                    counts["restored"] += 1
                else:
                    counts["changed"] += 1
                changes.append((sheet_id, label, r["text"], answers.get(label), new, r["note"]))
                answers[label] = new
        answers["_unclear"] = unclear
        changed_ids = [c[1] for c in changes if c[0] == sheet_id]
        answers["_check"] = {
            "by": "author, by hand, label by label",
            "date": today,
            "confirmed": counts["confirmed"],
            "changed": counts["changed"],
            "set_aside": counts["set aside"],
            "restored": counts["restored"],
            "changed_labels": changed_ids,
        }
        if not dry_run:
            (DATA / "answers" / f"{sheet_id}.json").write_text(json.dumps(answers, indent=2) + "\n")
        lines.append(
            f"| {sheet_id} | {len(sheet_rows)} | {counts['confirmed']} | {counts['changed']} "
            f"| {counts['set aside']} | {counts['restored']} |"
        )
        for k, v in counts.items():
            totals[k] += v
        totals["labels"] += len(sheet_rows)
    lines.append(
        f"| **Total** | {totals['labels']} | {totals['confirmed']} | {totals['changed']} "
        f"| {totals['set aside']} | {totals['restored']} |"
    )
    lines += [
        "",
        "## Changes",
        "",
        "| Sheet | Label | Text | Was | Now | Note |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {s} | {lab} | {t} | {old} | {new} | {note} |" for s, lab, t, old, new, note in changes
    ]
    report = "\n".join(lines) + "\n"
    print(report)
    if not dry_run:
        (CHECK / "summary.md").write_text(report)
        print("Keys updated in", DATA / "answers", "; originals kept in", BEFORE)


def blind_agreement() -> None:
    rows = list(csv.DictReader((DATA / "check_blind" / "blind_sample.csv").open()))
    agree, differ = 0, []
    for r in rows:
        key = json.loads((DATA / "answers" / f"{r['sheet']}.json").read_text()).get(r["label"])
        mine = r["your_beam"].strip() or "(blank)"
        if mine == key:
            agree += 1
        else:
            differ.append(f"  {r['sheet']} {r['label']} {r['text']}: you {mine}, key {key}")
    print(f"Blind re-marking agrees with the key on {agree} of {len(rows)} labels.")
    print("\n".join(differ))


if __name__ == "__main__":
    if "--blind" in sys.argv:
        blind_agreement()
    else:
        main("--dry-run" in sys.argv)
