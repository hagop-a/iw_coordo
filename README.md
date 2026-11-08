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

## AI providers and the local fallback

All LLM calls go through `backend/app/ai/llm_service.py`. Claude is tried first. If Claude is
unreachable, overloaded, rate limited, failing on its side, or has no API key, a local model
served by [Ollama](https://ollama.com) answers instead. Both answers pass the same schema
validation and single corrective retry, and each result records the model that wrote it.

Two cases never fall back: a malformed request, which is a bug to fix, and a safety refusal,
which is not re-sent to a local model without safeguards.

To set up the local fallback on a Mac:

1. Install Ollama with the app from https://ollama.com/download or `brew install ollama`.
   The `curl ... install.sh` script on the Ollama site is the Linux installer.
2. Open the Ollama app, or run `ollama serve` in its own terminal.
3. Download the model, about 3 GB: `ollama pull qwen3.5:4b`. To use a different model, pull
   it and set `OLLAMA_MODEL` in `.env`.
4. Check it, using either the local virtualenv or the running containers:

   ```bash
   cd backend && .venv/bin/python -m app.ai.check_llm --only ollama
   docker compose exec api python -m app.ai.check_llm --only ollama
   ```

   Without `--only`, the command tests the full chain and reports which model answered.

Ollama runs on the Mac rather than in Docker, so it can use the GPU. Containers reach it at
`host.docker.internal:11434`. A small local model writes noticeably weaker explanations than
Claude, so treat it as a stopgap. Set `LLM_FALLBACK_PROVIDERS=` (empty) to turn it off.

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
