# Coordo

AI-powered construction assurance: checks a fabricator's shop drawings against the design
drawings, and a project's schedule, submittals, and procurement data against each other, so
conflicts between parties are caught before they become expensive field problems.

Detection is deterministic Python, including reading the drawings. The LLM only explains
conflicts that code already found.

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

## Demo

The web app shows the sample project as the engine sees it: an overview dashboard, a schedule
with a Gantt chart, float, and the critical path, the shop drawing review with the design and
shop drawings side by side, the submittal register, the procurement log, and the issue list.

Until the upload API exists, the app reads `frontend/src/data/project.json` and the sheet
images it points to. `backend/scripts/export_demo.py` writes them by running the real parsers,
checkers, and float calculation. With no arguments it exports the sample project. Rerun it after
changing sample data or rules.

```bash
cd backend && .venv/bin/python scripts/export_demo.py
cd ../frontend && npm install && npm run dev    # http://localhost:3000
```

### Showing a real project

Put the project's files in one folder. Every file is optional; leave out what you do not have.

```text
My Project/
  schedule.xer            P6 export (or activities.csv and dependencies.csv instead)
  gates.csv
  submittals.csv
  procurement.csv
  design/*.pdf            the engineer's drawings (design_drawings/ also works)
  shop/*.pdf              the fabricators' shop drawings (shop_drawings/ also works)
```

Whole drawing sets can go in as they are. Only sheets titled as framing or erection plans are
read; other sheets and other trades' sets are noted once per file in the import report. When a
shop drawing submittal has several revisions, only the latest is checked.

The CSV columns are listed under Input files below. Then export it and refresh the browser:

```bash
cd backend
.venv/bin/python scripts/export_demo.py --project "~/Desktop/My Project" --name "My Project"
```

A `.xer` schedule supplies the data date; with CSVs only, add `--data-date 2027-01-04`. Files
that cannot be read are listed on the overview page under Import report rather than stopping the
export. A real project is written only to `frontend/src/data/project.json` and
`frontend/public/local/`, which git ignores, so client files never reach the repository. Run
`npm run use-sample` in `frontend/` to switch back to the sample.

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

## Ask Coordo: the AI assistant

The **Ask Coordo** page answers questions about the project's issues, and every issue on the
Issues and Shop drawings pages has an **Explain with AI** button with follow-up questions. The
assistant explains what the rule engine found. It does not find issues, and it does not calculate:

- It reads the engine's exported findings for the project shown (`project.json`, else
  `sample.json`, in `frontend/src/data`; set `AI_PROJECT_DATA_DIR` to read another folder).
- Every answer cites the issues and records it relies on, and names the model that wrote it.
- Before an answer is shown, code checks it: a date or day count that is not in the engine's
  findings, or a citation to an issue or record that does not exist, sends it back for one
  correction. An answer that fails twice is not shown.

The assistant needs the API running next to the web app, and Claude or a local model:

```bash
cd backend && .venv/bin/uvicorn app.main:app --reload   # API on :8000
cd frontend && npm run dev                               # web on :3000
```

The routes are `POST /ai/chat` and `GET /ai/status`; see http://localhost:8000/docs.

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
| STL-01 | A shop drawing details a different steel section than the design calls for |
| STL-02 | A member on the design framing plan is missing from the shop drawings |
| STL-03 | A member on the shop drawings is not on the design framing plan |
| STL-04 | A member's top of steel elevation differs from the design by more than 1/16 in |
| STL-05 | A member's camber differs from the design by more than 1/16 in |
| STL-06 | A shop drawing places a member up to 5 ft from its design location on the same grid line |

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

### Steel drawings

Two kinds of PDF are compared level by level: the engineer's framing plans and the fabricator's
erection drawings from a shop drawing submittal. For now the reader expects structural steel
plans exported from CAD as vector PDFs with a text layer. Scanned drawings are reported as
unreadable rather than guessed at. Each plan needs:

- Grid bubbles (circles with the grid name) on the extensions of dashed or thin grid lines.
- A scale note such as `SCALE: 1/8" = 1'-0"` and a title naming the level, such as
  `LEVEL 4 FRAMING PLAN`.
- Each member drawn as one solid line, labeled with its size (`W18x35`), and optionally
  `c=3/4"` for camber and `TOS 38'-6"` for a local top of steel. A general note sets the default
  top of steel, such as `TOP OF STEEL (TOS) EL. 38'-7 1/2" UNLESS NOTED OTHERWISE`.
- On erection drawings, a piece mark next to each member and a bill of materials with `MARK`,
  `SIZE`, `CAMBER`, and `TOS EL.` columns. The title block names the submittal, such as
  `SUBMITTAL S-03`, which ties the drawings to the submittal log and the schedule.

Members are matched by grid location, so `B/2-3` is the member on grid B from 2 to 3 and
`C+15'/3-4` is the infill beam 15 ft past grid C. Labels that cannot be tied to a member, piece
marks missing from the bill of materials, and similar problems are reported as warnings.

## Sample project and evaluation

`sample_data/generate.py` builds the fictional Cedar Point Office Building: 63 activities,
15 submittals, and 8 long-lead items. `sample_data/drawings.py` adds framing plans for levels 4
to 6 and the fabricator's erection drawings for submittal S-03, in `sample_data/documents/`.
Together they seed 24 conflicts across all thirteen rules, listed by hand in
`backend/eval/expected_conflicts.json`, plus near-miss decoys that must not be flagged.

`run_eval.py` reports precision, recall, misses, false positives, slip mismatches, and drawing
values read wrong. Add `--show-conflicts` to list every conflict found. A perfect score means
the rules still detect these scenarios. Because the same author wrote the rules, the drawings,
and the scenarios, it does not establish accuracy on real project data or real drawings.

`run_drawing_eval.py` scores the steel rules against drawings and an answer key that someone else
wrote, kept outside the repository. Give it the design PDFs, a shop set with planted
discrepancies, the answer key CSV, and optionally the same shop set without them, which must
produce no conflicts. Its docstring lists the answer key's columns.

See [CLAUDE.md](CLAUDE.md) for architecture and conventions.
