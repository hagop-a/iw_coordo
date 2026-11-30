#!/usr/bin/env python3
"""Score the steel shop drawing rules against an answer key written by someone else.

Run from backend/:

    python eval/run_drawing_eval.py \\
        --design ~/data/kipp_v4/design_drawings/KIPP-HS_Design_Set_Current.pdf \\
        --shop ~/data/kipp_v4/test_variants/seeded_conflicts/SD-003_051200-01_R1_SEEDED.pdf \\
        --answer-key ~/data/kipp_v4/test_variants/seeded_conflicts/conflicts_answer_key.csv \\
        --clean-shop ~/data/kipp_v4/shop_drawings/SD-003_051200-01_R1.pdf

The answer key is a CSV with one row per planted discrepancy and the columns conflict_id,
category, level, member_mark, design_value and shop_value. Categories are member_size, camber,
missing_member, extra_member, member_location and top_of_steel. A planted discrepancy is found
when a conflict of the matching rule names the same level and piece mark. --clean-shop is the same
set without the planted discrepancies, which must produce no conflicts at all.

The drawings and answer key stay outside the repository: they can belong to a real project.
"""

import argparse
import csv
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.checkers.registry import run_checkers  # noqa: E402
from app.domain.enums import DrawingRole  # noqa: E402
from app.parsers.bundle import build_snapshot  # noqa: E402
from app.parsers.drawings import DrawingFile  # noqa: E402

CATEGORY_RULES = {
    "member_size": "STL-01",
    "missing_member": "STL-02",
    "extra_member": "STL-03",
    "top_of_steel": "STL-04",
    "camber": "STL-05",
    "member_location": "STL-06",
}
# For these the answer key's values can be compared with the conflict's directly.
VALUE_CATEGORIES = {"member_size", "camber", "top_of_steel"}


def normalize_level(level: str) -> str:
    text = level.strip().upper().removeprefix("LEVEL").strip()
    return text


def normalize_value(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip().replace(" ", "").upper()
    return "NONE" if text in ("", "NONE") else text


def conflict_key(conflict) -> tuple[str, str, str | None]:
    facts = conflict.facts
    mark = facts.get("shop_mark") or facts.get("design_mark")
    return conflict.rule_id, facts.get("level", ""), mark


def detect(design: list[Path], shop: Path):
    drawings = [DrawingFile(DrawingRole.DESIGN, p.name, p.read_bytes()) for p in design]
    drawings.append(DrawingFile(DrawingRole.SHOP, shop.name, shop.read_bytes()))
    bundle = build_snapshot({}, drawings)
    return bundle, run_checkers(bundle.snapshot)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--design", type=Path, nargs="+", required=True)
    parser.add_argument("--shop", type=Path, required=True, help="shop set with the planted issues")
    parser.add_argument("--answer-key", type=Path, required=True)
    parser.add_argument("--clean-shop", type=Path, help="the same shop set without them")
    arguments = parser.parse_args()

    with arguments.answer_key.expanduser().open(newline="", encoding="utf-8-sig") as handle:
        key = list(csv.DictReader(handle))
    design = [path.expanduser() for path in arguments.design]
    bundle, result = detect(design, arguments.shop.expanduser())
    for problem in bundle.errors:
        print(f"import error: {problem}")

    conflicts = list(result.conflicts)
    found, missed, value_mismatches = [], [], []
    for row in key:
        rule = CATEGORY_RULES.get(row["category"])
        wanted = (rule, normalize_level(row["level"]), row["member_mark"].strip())
        match = next((c for c in conflicts if conflict_key(c) == wanted), None)
        if match is None:
            missed.append(row)
            continue
        conflicts.remove(match)
        found.append((row, match))
        if row["category"] in VALUE_CATEGORIES:
            expected = (normalize_value(row["design_value"]), normalize_value(row["shop_value"]))
            got = (
                normalize_value(match.facts.get("design_value")),
                normalize_value(match.facts.get("shop_value")),
            )
            if expected != got:
                value_mismatches.append(f"{row['conflict_id']}: expected {expected}, got {got}")

    detected = len(result.conflicts)
    recall = len(found) / len(key) if key else 1.0
    precision = len(found) / detected if detected else 1.0
    print(f"Answer key: {len(key)} planted, detected {detected} conflicts")
    print(f"Precision: {precision:.1%}")
    print(f"Recall:    {recall:.1%}")
    print(f"\nFound ({len(found)}):")
    for row, conflict in found:
        print(f"  {row['conflict_id']} {row['category']:16s} {conflict.rule_id}: {conflict.title}")
    print(f"\nMissed ({len(missed)}):")
    for row in missed:
        print(f"  {row['conflict_id']} {row['category']} {row['level']} {row['member_mark']}")
    print(f"\nFalse positives ({len(conflicts)}):")
    for conflict in conflicts:
        print(f"  {conflict.rule_id}: {conflict.title}")
    print(f"\nValue mismatches ({len(value_mismatches)}):")
    for line in value_mismatches:
        print(f"  {line}")

    clean_conflicts = 0
    if arguments.clean_shop:
        _, clean = detect(design, arguments.clean_shop.expanduser())
        clean_conflicts = len(clean.conflicts)
        print(f"\nClean set: {clean_conflicts} conflicts (expected 0)")
        for conflict in clean.conflicts:
            print(f"  {conflict.rule_id}: {conflict.title}")

    passed = not missed and not conflicts and not value_mismatches and clean_conflicts == 0
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
