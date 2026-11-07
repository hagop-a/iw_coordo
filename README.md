# Coordo

AI-powered construction assurance: checks a project's schedule, submittals, and procurement
data for conflicts between parties before they become expensive field problems.

Detection is deterministic Python. The LLM only explains conflicts that code already found.

## Quick start

Requires Docker Desktop. If your terminal says `docker: command not found`, Docker Desktop
installed its command in `~/.docker/bin`. Add `export PATH="$HOME/.docker/bin:$PATH"` to
`~/.bash_profile` or `~/.zshrc`, then open a new terminal.

```bash
cp .env.example .env    # add ANTHROPIC_API_KEY for live AI explanations
docker compose up --build
```

- Web: http://localhost:3000
- API docs: http://localhost:8000/docs

## Running without Docker

Backend tests run on Python 3.12, with Postgres and pgvector provided by the `pgserver` dev
dependency, so they need no separate database.

```bash
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev,localdb]"
.venv/bin/ruff check . && .venv/bin/pytest
.venv/bin/python eval/run_eval.py
```

## Detection rules

| Rule | Flags when |
|---|---|
| SEQ-01 | An activity violates a predecessor's relationship type and lag (FS, SS, FF, SF) |
| SEQ-02 | An activity starts before its linked submittal is, or is due to be, approved |
| SEQ-03 | Work starts before the inspection or approval gate it depends on finishes |
| SEQ-04 | Activities form a circular dependency |
| PROC-01 | Order date plus lead time is later than the required on-site date |
| PROC-02 | Submittal approval is later than the latest date the item can be ordered |
| PROC-03 | Expected delivery is later than the install activity's start |

Same-day boundaries are allowed, such as starting the day a predecessor finishes. All durations
and slips are calendar days for now. See `ASSUMPTION:` comments in `backend/app` for the details.

## Input files

Dates are `YYYY-MM-DD` or `MM/DD/YYYY`. Any row error blocks that file, and all errors are
reported together with their row and column. `sample_data/` contains a complete example.

| File | Required columns | Optional columns |
|---|---|---|
| Activities CSV | `external_id`, `name`, `planned_start`, `planned_finish` | `party`, `discipline`, `actual_start`, `actual_finish`, `status`, `activity_type`, `is_milestone` |
| Dependencies CSV | `predecessor_id`, `successor_id` | `type` (FS default), `lag_days` (0 default, negative for a lead) |
| Gates CSV | `gated_activity_id`, `gate_activity_id` | |
| Submittals CSV | `external_id`, `name`, `status` | `party`, `discipline`, `submitted_date`, `required_approval_date`, `approved_date`, `linked_activity_ids` (separated by `;`) |
| Procurement CSV | `external_id`, `name`, `lead_time_days` | `party`, `discipline`, `linked_submittal_id`, `order_date`, `expected_delivery`, `required_on_site_date`, `install_activity_id`, `inspection_activity_id` |
| P6 XER | `TASK` table, one project per file | `PROJECT`, `TASKPRED`, `CALENDAR`, `PROJWBS`, `ACTVTYPE`, `ACTVCODE`, `TASKACTV` |

An XER file can replace the activities and dependencies CSVs. To set each activity's party, use
an activity code type named `RESP`; otherwise the WBS element name is used.

## Sample project and evaluation

`sample_data/generate.py` builds the fictional Cedar Point Office Building: 63 activities,
15 submittals, and 8 long-lead items. It seeds 17 conflicts across all seven rules, listed by
hand in `backend/eval/expected_conflicts.json`, plus near-miss decoys that must not be flagged.

`run_eval.py` reports precision, recall, misses, false positives, and slip mismatches. A perfect
score means the rules still detect these scenarios. Because the same author wrote the rules and
the scenarios, it does not establish accuracy on real project data.

See [CLAUDE.md](CLAUDE.md) for architecture and conventions.
