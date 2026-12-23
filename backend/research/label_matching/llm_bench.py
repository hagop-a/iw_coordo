#!/usr/bin/env python3
"""Phase 3: can an off-the-shelf LLM match labels to beams as well as the rules and the model?

The LLM gets the same information the trained model gets, as text: label boxes, beam lines, and
the thin lines that start at a text box (possible leaders). No tools, no code execution. Every
sheet runs three times. The rules and the frozen model are scored on exactly the same sheets.

Generated sheets are cropped to an area with about 40 size labels so a sheet fits one reply;
every method is scored on the same crop. Answers never reach the LLM.

Run from backend/:
    python research/label_matching/llm_bench.py --dry-run      # build the test set, no calls
    python research/label_matching/llm_bench.py --pilot        # one sheet, check cost and output
    python research/label_matching/llm_bench.py                # full run
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import random
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1]
sys.path.insert(0, str(BACKEND))

from app.matching.model import LabelModel, _touching_lines  # noqa: E402
from app.matching.rules import RULES  # noqa: E402
from app.matching.sheet import (  # noqa: E402
    Line,
    Sheet,
    bbox_segment_distance,
    is_size_text,
    load_answers,
    load_sheet,
)

MODEL = "claude-opus-5-5"
# USD per million tokens (input, output) for MODEL, from Anthropic's price list on the run date.
PRICE = (4.00, 20.00)
# Pilots, smoke tests and checks use the cheapest Claude model. The benchmark model (MODEL)
# runs only on a deliberate final run: --final.
TEST_MODEL = "claude-haiku-5-5"
TEST_PRICE = (0.10, 0.50)


def providers() -> dict:
    """The providers of plan option 1B, plus Gemini. Model names and prices for OpenAI, DeepSeek
    and Gemini come from the environment (.env), so the exact model is the user's choice and is
    recorded."""
    import os

    def price(prefix):
        given = os.environ.get(f"{prefix}_PRICE_IN"), os.environ.get(f"{prefix}_PRICE_OUT")
        return (float(given[0]), float(given[1])) if all(given) else None

    return {
        "anthropic": {"model": MODEL, "price": PRICE, "raw": "raw_replies.jsonl"},
        "openai": {
            "model": os.environ.get("OPENAI_MODEL", ""),
            "price": price("OPENAI"),
            "raw": "raw_replies_openai.jsonl",
            "key": "OPENAI_API_KEY",
        },
        "deepseek": {
            "model": os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
            "price": price("DEEPSEEK"),
            "raw": "raw_replies_deepseek.jsonl",
            "key": "DEEPSEEK_API_KEY",
            "base_url": "https://api.deepseek.com",
        },
        # DeepSeek hosted by Deploy (OpenAI-compatible). Text input only, like every other model,
        # although this model also accepts images.
        "deploy": {
            "model": os.environ.get("DEPLOY_MODEL", "deepseek-ai/deepseek-v4.1-flash-1214"),
            "price": price("DEPLOY"),
            "raw": "raw_replies_deploy.jsonl",
            "key": "DEPLOY_API_KEY",
            "base_url": "https://api.deploy.com/api/v1",
        },
        # Gemini through Google's OpenAI-compatible endpoint: same prompt, default thinking.
        "gemini": {
            "model": os.environ.get("GEMINI_MODEL", ""),
            "price": price("GEMINI"),
            "raw": "raw_replies_gemini.jsonl",
            "key": "GEMINI_API_KEY",
            "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        },
    }


RUNS = 3
COST_CAP = 25.0  # stop starting new calls past this estimated spend
SELECTION_SEED = 20261215
TARGET_SIZE_LABELS = 40
OUT = HERE / "results" / "llm"
DATA = HERE / "data"

PROMPT = """You are given size labels and beams from a steel framing plan.
Coordinates are in points, with y growing downward. Each beam is a line from (x1, y1) to (x2, y2).
Each label has its text, its bounding box [x0, top, x1, bottom], and a text angle (0 for
horizontal text, 90 for text written up the page). "lines" are thin lines that start at a text
box; some are leader lines connecting a label to its beam, others are dimension or grid lines.

Decide which beam each label describes. Labels on one sheet usually follow a consistent
placement pattern, so consider the whole sheet. Use null if a label describes no beam (grid
names, dimensions, end reactions such as 40K, notes).

Return only JSON in this form: {"L1": "B7", "L2": null}
Include every label id exactly once."""


# ---------------------------------------------------------------------------------------------
# Test set


def crop(sheet: Sheet, answers: dict, target: int, rng: random.Random) -> tuple[Sheet, dict]:
    """A rectangular area around a random size label holding about `target` size labels.
    Beams and lines that reach near the area stay, so labels at its edge keep their rivals."""
    sized = [label for label in sheet.labels if is_size_text(label.text)]
    if len(sized) <= target:
        return sheet, answers
    cx, cy = rng.choice(sized).center
    half = 50.0
    while True:
        box = (cx - half, cy - half, cx + half, cy + half)
        inside = [
            lab
            for lab in sheet.labels
            if box[0] <= lab.center[0] <= box[2] and box[1] <= lab.center[1] <= box[3]
        ]
        if sum(is_size_text(lab.text) for lab in inside) >= target:
            break
        half *= 1.1
    margin = 60.0
    grown = (box[0] - margin, box[1] - margin, box[2] + margin, box[3] + margin)
    beams = [b for b in sheet.beams if bbox_segment_distance(grown, b) == 0.0]
    lines = [ln for ln in sheet.lines if bbox_segment_distance(grown, ln) == 0.0]
    ids = {lab.id for lab in inside}
    cropped = Sheet(
        f"{sheet.sheet_id}_crop",
        inside,
        beams,
        lines,
        {**sheet.meta, "crop": [round(v, 1) for v in box]},
    )
    beam_ids = {b.id for b in beams}
    kept = {k: (v if v in beam_ids else None) for k, v in answers.items() if k in ids}
    # A label whose beam was cut away is left out of the score rather than counted as null.
    dropped = [k for k, v in answers.items() if k in ids and v and v not in beam_ids]
    cropped.meta["unscorable"] = dropped
    return cropped, kept


def build_test_set() -> list[tuple[Sheet, dict]]:
    rng = random.Random(SELECTION_SEED)
    items = []
    for split, styles in (
        ("test_seen", ["S1", "S2", "S3", "S4", "S5"]),
        ("test_unseen", ["S6", "S7", "S8"]),
    ):
        for style in styles:
            paths = sorted((DATA / "synthetic" / split / "sheets").glob(f"{split}_{style}_*.json"))
            for path in rng.sample(paths, 3):
                sheet = load_sheet(path)
                answers = load_answers(DATA / "synthetic" / split / "answers" / path.name)
                items.append(crop(sheet, answers, TARGET_SIZE_LABELS, rng))
    for path in sorted((DATA / "real" / "sheets").glob("*.json")):
        items.append((load_sheet(path), load_answers(DATA / "real" / "answers" / path.name)))
    return items


def leader_lines(sheet: Sheet) -> list[Line]:
    """Thin lines with one end at a text box: the same lines the model's leader clue can see."""
    found = []
    for line in sheet.lines:
        for label in sheet.labels:
            tolerance = 0.6 * max(label.size, 1.0) + 1.0
            if _touching_lines(label, [line], tolerance):
                found.append(line)
                break
    return found


def sheet_text(sheet: Sheet) -> str:
    def r(v):
        return round(v, 1)

    data = {
        "labels": [
            {"id": lab.id, "text": lab.text, "box": [r(v) for v in lab.bbox], "angle": lab.angle}
            for lab in sheet.labels
        ],
        "beams": [
            {"id": b.id, "x1": r(b.x1), "y1": r(b.y1), "x2": r(b.x2), "y2": r(b.y2)}
            for b in sheet.beams
        ],
        "lines": [[r(ln.x1), r(ln.y1), r(ln.x2), r(ln.y2)] for ln in leader_lines(sheet)],
    }
    return json.dumps(data, separators=(",", ":"))


# ---------------------------------------------------------------------------------------------
# Scoring


def score(sheet: Sheet, answers: dict, matches: dict) -> dict:
    skip = set(sheet.meta.get("unscorable", [])) | set(answers.get("_unclear", []))
    counts = Counter()
    for label in sheet.labels:
        truth = answers.get(label.id)
        if label.id in skip:
            continue
        guess = matches.get(label.id)
        if truth is None:
            counts["false_match"] += guess is not None
            continue
        if not is_size_text(label.text):
            continue
        if label.id not in matches:
            counts["missing"] += 1
        elif guess is None:
            counts["unmatched"] += 1
        elif guess == truth:
            counts["correct"] += 1
        else:
            counts["wrong"] += 1
    return dict(counts)


def parse_reply(text: str) -> dict | None:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return None
    try:
        value = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(value, dict):
        return None
    return {str(k): (str(v) if v is not None else None) for k, v in value.items()}


# ---------------------------------------------------------------------------------------------
# Calls


PROMPT_SHA256 = hashlib.sha256(PROMPT.encode()).hexdigest()
MAX_ATTEMPTS = 6  # per call; waits grow 2, 4, 8, 16, 32 s unless the server says otherwise
ANTHROPIC_MAX_TOKENS = 64000


def with_retries(send, connection_errors: tuple, status_error: type):
    """Run `send()`, retrying rate limits (429), timeouts, overload and server errors (5xx) with
    growing waits, honouring a Retry-After header. Returns (result, error_text, attempts)."""
    error_text = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        wait = 2.0**attempt
        try:
            return send(), "", attempt
        except status_error as error:
            code = getattr(error, "status_code", 0) or 0
            error_text = f"{type(error).__name__}: {code}"
            if not (code in (408, 409, 429) or code >= 500):
                return None, error_text, attempt  # a bad request: retrying will not help
            message = str(error).lower()
            if "quota" in message or "credit" in message:
                # Out of credit or a daily quota: a 429 that waiting minutes will not fix.
                return None, f"{error_text} (quota or credit exhausted)", attempt
            header = getattr(getattr(error, "response", None), "headers", {}) or {}
            with contextlib.suppress(ValueError):
                wait = max(wait, float(header.get("retry-after", 0)))
        except connection_errors as error:
            error_text = f"connection: {type(error).__name__}"
        if attempt < MAX_ATTEMPTS:
            time.sleep(min(wait, 120.0))
    return None, error_text, MAX_ATTEMPTS


def call(client, sheet: Sheet, model: str = MODEL, price: tuple = PRICE) -> dict:
    import anthropic

    started = time.time()
    settings = {
        "provider": "anthropic",
        "model_requested": model,
        "prompt_sha256": PROMPT_SHA256,
        "max_tokens": ANTHROPIC_MAX_TOKENS,
        "sampling": "provider default",
        "reasoning": "provider default",
        "tools": None,
    }

    def send():
        with client.messages.stream(
            model=model,
            max_tokens=ANTHROPIC_MAX_TOKENS,
            system=PROMPT,
            messages=[{"role": "user", "content": sheet_text(sheet)}],
        ) as stream:
            return stream.get_final_message()

    message, error, attempts = with_retries(
        send, (anthropic.APIConnectionError,), anthropic.APIStatusError
    )
    if message is None:
        return {
            "error": error,
            "attempts": attempts,
            "settings": settings,
            "seconds": time.time() - started,
        }
    text = "".join(block.text for block in message.content if block.type == "text")
    usage = message.usage
    cost = (usage.input_tokens * price[0] + usage.output_tokens * price[1]) / 1e6
    return {
        "model": message.model,
        "stop_reason": message.stop_reason,
        "text": text,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cost_usd": cost,
        "attempts": attempts,
        "settings": settings,
        "seconds": time.time() - started,
    }


def call_openai_compatible(
    client, model: str, price, sheet: Sheet, provider_name: str = "", base_url: str | None = None
) -> dict:
    """OpenAI, DeepSeek, Deploy and Gemini: chat completions, default reasoning, no tools."""
    import openai

    started = time.time()
    settings = {
        "provider": provider_name,
        "base_url": base_url,
        "model_requested": model,
        "prompt_sha256": PROMPT_SHA256,
        "max_tokens": "provider default",
        "sampling": "provider default",
        "reasoning": "provider default",
        "tools": None,
    }

    def send():
        return client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": sheet_text(sheet)},
            ],
        )

    reply, error, attempts = with_retries(send, (openai.APIConnectionError,), openai.APIStatusError)
    if reply is None:
        return {
            "error": error,
            "attempts": attempts,
            "settings": settings,
            "seconds": time.time() - started,
        }
    usage = reply.usage
    cost = (
        (usage.prompt_tokens * price[0] + usage.completion_tokens * price[1]) / 1e6
        if price
        else 0.0
    )
    return {
        "model": reply.model,
        "stop_reason": reply.choices[0].finish_reason,
        "text": reply.choices[0].message.content or "",
        "input_tokens": usage.prompt_tokens,
        "output_tokens": usage.completion_tokens,
        "cost_usd": cost,
        "cost_known": price is not None,
        "attempts": attempts,
        "settings": settings,
        "seconds": time.time() - started,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument(
        "--final",
        action="store_true",
        help=f"spend on the benchmark model ({MODEL}); without it, Claude calls use {TEST_MODEL}",
    )
    parser.add_argument("--report-only", action="store_true", help="rebuild the report, no calls")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--provider",
        choices=["anthropic", "openai", "deepseek", "deploy", "gemini"],
        default="anthropic",
    )
    args = parser.parse_args()
    provider = providers()[args.provider]

    items = build_test_set()
    OUT.mkdir(parents=True, exist_ok=True)
    model = LabelModel.load(HERE / "models" / "label_model_v1.pkl")

    # Our methods on the same sheets.
    ours = {}
    for name, rule in RULES.items():
        ours[name] = [score(s, a, rule(s)) for s, a in items]
    timings = []
    model_scores = []
    for s, a in items:
        t = time.time()
        matches, _ = model.match(s)
        timings.append(time.time() - t)
        model_scores.append(score(s, a, matches))
    ours["Trained model"] = model_scores

    summary = {
        "sheets": [s.sheet_id for s, _ in items],
        "size_labels": sum(sum(is_size_text(lab.text) for lab in s.labels) for s, _ in items),
        "model_seconds_per_sheet": sum(timings) / len(timings),
    }
    print(
        f"{len(items)} sheets, {summary['size_labels']} size labels; prompt chars per sheet: "
        f"{sum(len(sheet_text(s)) for s, _ in items) // len(items)}"
    )
    if args.dry_run:
        print(json.dumps({k: totals(v) for k, v in ours.items()}, indent=1))
        return
    if args.report_only:
        report(items, ours, summary)
        return

    import os

    from app.core.config import get_settings

    if args.provider == "anthropic":
        import anthropic

        client = anthropic.Anthropic(
            api_key=get_settings().anthropic_api_key or None, max_retries=0
        )

        if args.pilot or not args.final:
            # Cheapest model for anything that is not the deliberate final run. A test run's
            # replies go to their own file, so they never mix with the benchmark's.
            provider = {**provider, "raw": "raw_replies_test.jsonl"}

            def run_call(sheet):
                return call(client, sheet, TEST_MODEL, TEST_PRICE)
        else:

            def run_call(sheet):
                return call(client, sheet)
    else:
        import openai
        from dotenv import load_dotenv

        load_dotenv(BACKEND.parent / ".env")
        provider = providers()[args.provider]  # re-read now that .env is loaded
        key = os.environ.get(provider["key"])
        if not key or not provider["model"]:
            sys.exit(f"Set {provider['key']} and the model name in .env first.")
        # Retries are done by with_retries, so every attempt is counted.
        client = openai.OpenAI(
            api_key=key, base_url=provider.get("base_url"), max_retries=0, timeout=600
        )

        def run_call(sheet):
            return call_openai_compatible(
                client,
                provider["model"],
                provider["price"],
                sheet,
                args.provider,
                provider.get("base_url"),
            )

    jobs = [(i, run) for i in range(len(items)) for run in range(RUNS)]
    if args.pilot:
        # The prompt is checked on validation sheets only, never on a test sheet.
        rng = random.Random(1)
        paths = sorted((DATA / "synthetic" / "val" / "sheets").glob("*.json"))
        pilots = []
        for path in rng.sample(paths, 2):
            sheet = load_sheet(path)
            answers = load_answers(DATA / "synthetic" / "val" / "answers" / path.name)
            pilots.append(crop(sheet, answers, TARGET_SIZE_LABELS, rng))
        for sheet, answers in pilots:
            result = run_call(sheet)
            print({k: v for k, v in result.items() if k != "text"})
            parsed = parse_reply(result.get("text", "")) or {}
            print(
                "score:",
                score(sheet, answers, parsed),
                "answered",
                len(parsed),
                "of",
                len(sheet.labels),
            )
        return
    raw_path = OUT / provider["raw"]
    done = {}
    if raw_path.exists():
        for line in raw_path.read_text().splitlines():
            row = json.loads(line)
            if "error" not in row:
                done[(row["sheet"], row["run"])] = row
    spent = sum(row.get("cost_usd", 0.0) for row in done.values())
    todo = [(i, r) for i, r in jobs if (items[i][0].sheet_id, r) not in done]
    print(f"{len(todo)} calls to make; {spent:.2f} USD already spent")

    calls_made = [0]

    def job(index_run):
        nonlocal spent
        i, run = index_run
        if spent > COST_CAP or (provider["price"] is None and calls_made[0] >= len(jobs)):
            return None
        calls_made[0] += 1
        result = run_call(items[i][0])
        result.update(
            {"sheet": items[i][0].sheet_id, "run": run, "date": time.strftime("%Y-%m-%d")}
        )
        spent += result.get("cost_usd", 0.0)
        with raw_path.open("a") as handle:
            handle.write(json.dumps(result) + "\n")
        print(
            f"{result['sheet']} run {run}: {result.get('stop_reason', result.get('error'))}, "
            f"{result.get('cost_usd', 0):.3f} USD, {result['seconds']:.0f}s (total {spent:.2f})",
            flush=True,
        )
        return result

    with ThreadPoolExecutor(args.workers) as pool:
        for result in pool.map(job, todo):
            if result is not None and "error" not in result:
                done[(result["sheet"], result["run"])] = result

    report(items, ours, summary)


def load_done(raw_name: str) -> dict:
    path = OUT / raw_name
    done = {}
    if path.exists():
        for line in path.read_text().splitlines():
            row = json.loads(line)
            if "error" not in row:
                done[(row["sheet"], row["run"])] = row
    return done


def totals(per_sheet: list[dict]) -> dict:
    """Shares of size labels with a true beam, plus precision, recall and F1 on matches.

    A match is a (label, beam) pair a method returned. Precision: correct matches over all matches
    returned, including wrong beams and labels that describe no beam but were matched anyway.
    Recall: correct matches over labels that have a true beam (the same as "correct").
    A label left out of a reply, or a reply that could not be read, is a miss, never skipped."""
    t = Counter()
    for c in per_sheet:
        t.update(c)
    n = t["correct"] + t["wrong"] + t["unmatched"] + t["missing"]
    returned = t["correct"] + t["wrong"] + t["false_match"]
    precision = t["correct"] / returned if returned else 0.0
    recall = t["correct"] / n if n else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "labels": n,
        **{k: t[k] / max(n, 1) for k in ("correct", "wrong", "unmatched", "missing")},
        "false_matches": t["false_match"],
        "matches_returned": returned,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def llm_runs(items, done):
    """Per-run score lists for one provider. A call never made is None (left out, not blank)."""
    runs, not_run, invalid, costs, seconds, agreement = [], [], 0, [], [], []
    unknown_beams = left_out = 0
    for run in range(RUNS):
        per_sheet = []
        for s, a in items:
            row = done.get((s.sheet_id, run))
            if row is None:
                not_run.append(f"{s.sheet_id} run {run + 1}")
                per_sheet.append(None)
                continue
            parsed = parse_reply(row["text"])
            if parsed is None:
                # Unreadable output is the model's error: every label on the sheet scores as a miss.
                invalid += 1
                parsed = {}
            else:
                beam_ids = {b.id for b in s.beams}
                unknown_beams += sum(v is not None and v not in beam_ids for v in parsed.values())
                left_out += sum(lab.id not in parsed for lab in s.labels)
            per_sheet.append(score(s, a, parsed))
            costs.append(row["cost_usd"])
            seconds.append(row["seconds"])
        runs.append(per_sheet)
    for s, _ in items:
        replies = [
            parse_reply(done[(s.sheet_id, r)]["text"]) or {}
            for r in range(RUNS)
            if (s.sheet_id, r) in done
        ]
        for label in s.labels:
            if is_size_text(label.text) and len(replies) == RUNS:
                agreement.append(len({rep.get(label.id, "missing") for rep in replies}) == 1)
    models = sorted({row.get("model", "") for row in done.values()})
    return {
        "runs": runs,
        "models": models,
        "not_run": not_run,
        "invalid": invalid,
        "unknown_beam_ids": unknown_beams,
        "labels_left_out": left_out,
        "attempts": sum(row.get("attempts", 1) for row in done.values()),
        "settings": sorted(
            {
                json.dumps(row["settings"], sort_keys=True)
                for row in done.values()
                if "settings" in row
            }
        ),
        "agreement": sum(agreement) / max(len(agreement), 1),
        "cost_per_sheet": sum(costs) / max(len(costs), 1),
        "cost_known": all(row.get("cost_known", True) for row in done.values()),
        "seconds_per_sheet": sum(seconds) / max(len(seconds), 1),
        "total_cost": sum(costs),
        "dates": sorted({row["date"] for row in done.values()}),
    }


def report(items, ours, summary):
    groups = {
        "generated, seen styles": lambda s: s.meta.get("style") in {"S1", "S2", "S3", "S4", "S5"},
        "generated, unseen styles": lambda s: s.meta.get("style") in {"S6", "S7", "S8"},
        "real sheets": lambda s: s.meta.get("style") == "real",
    }

    def grouped(per_sheet):
        return {
            g: totals(
                [c for (s, _), c in zip(items, per_sheet, strict=True) if keep(s) and c is not None]
            )
            for g, keep in groups.items()
        }

    table = {name: grouped(per_sheet) for name, per_sheet in ours.items()}
    llms = {}
    for name, spec in providers().items():
        done = load_done(spec["raw"])
        if not done:
            continue
        info = llm_runs(items, done)
        label = f"LLM: {', '.join(info['models'])}"
        per_run = [grouped(run) for run in info["runs"]]
        for r, row in enumerate(per_run):
            table[f"{label} (run {r + 1})"] = row
        info["mean"] = {g: sum(row[g]["correct"] for row in per_run) / RUNS for g in groups}
        info["mean_f1"] = {g: sum(row[g]["f1"] for row in per_run) / RUNS for g in groups}
        info.pop("runs")
        llms[name] = info
    result = {
        **summary,
        "runs": RUNS,
        "table": table,
        "llms": llms,
        "reasoning": "each model's default reasoning setting; no tools",
    }
    (OUT / "llm_benchmark.json").write_text(json.dumps(result, indent=1))
    n_real = sum(s.meta.get("style") == "real" for s, _ in items)
    lines = [
        "# LLM benchmark",
        "",
        f"{len(items)} sheets: 24 generated (3 per style family, cropped to about "
        f"{TARGET_SIZE_LABELS} size labels) and {n_real} real. {result['reasoning']}.",
        "",
        "Each cell: precision / recall / F1 on label-to-beam matches, in percent. Recall equals "
        "the share of labels matched correctly (the accuracy reported before).",
        "",
        "| Method | Seen styles | Unseen styles | Real sheets |",
        "| --- | --- | --- | --- |",
    ]
    for name, row in table.items():
        lines.append(
            f"| {name} | "
            + " | ".join(
                f"{100 * row[g]['precision']:.1f} / {100 * row[g]['recall']:.1f} / "
                f"{100 * row[g]['f1']:.1f}"
                for g in groups
            )
            + " |"
        )
    for name, info in llms.items():
        cost = (
            f"{info['cost_per_sheet']:.3f} USD per sheet, {info['total_cost']:.2f} USD in total"
            if info["cost_known"]
            else "cost not recorded (no price set)"
        )
        lines += [
            "",
            f"**{name}** ({', '.join(info['models'])}; run dates {', '.join(info['dates'])}): mean "
            + ", ".join(f"{g} {100 * v:.1f}%" for g, v in info["mean"].items())
            + f". Calls not run (failed after retries): {', '.join(info['not_run']) or 'none'}. "
            f"Unreadable replies (scored as misses): {info['invalid']}; beam ids not on the sheet: "
            f"{info['unknown_beam_ids']}; labels left out of replies: {info['labels_left_out']}. "
            f"API attempts: {info['attempts']}. Labels answered the same in all three runs: "
            f"{100 * info['agreement']:.1f}%. {info['seconds_per_sheet']:.0f} s per sheet; {cost}.",
        ]
    lines += ["", f"Trained model: {summary['model_seconds_per_sheet']:.3f} s per sheet."]
    (OUT / "llm_benchmark.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    _ = math
    main()
