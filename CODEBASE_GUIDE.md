# Coordo codebase guide

A walkthrough of every file in the repository: what it is for, how it works, and how it connects
to the rest. Read sections 1 to 3 first for the big picture. After that, section 4 onward can be
used as a reference, one folder at a time.

---

## 1. The big picture

Coordo checks a construction project for mistakes before they reach the field. It looks at two
kinds of input:

1. **Project data**: the schedule (a Primavera P6 `.xer` export or CSVs), the submittal log, and
   the procurement log. It flags things like work scheduled before its approval, or equipment ordered too late to arrive on time.
2. **Steel drawings**: the structural engineer's framing plans (the *design*) and the steel fabricator's erection drawings (the *shop drawings*). It reads both PDFs and flags every place
   where the fabricator drew something different from what the engineer designed.

The rule that shapes the whole codebase is **"detect with code, explain with AI."**

- Every conflict is found by plain, deterministic Python. Given the same inputs it always gives
  the same answer, and every answer can be traced to a line of code.
- The AI (Claude, or a local Ollama model as backup) is only allowed to *explain* conflicts that
  code already found. It never computes dates, durations, or geometry. That part isn't wired up
  yet; only the LLM service layer exists.

### How data flows

```text
 input files                 parsers                    domain              checkers                  output
 ───────────                 ───────                    ──────              ────────            ──────
 schedule.xer  ──► xer.py ─────────┐
 activities.csv ─► csv_importers ──┤
 dependencies.csv                  │
 gates.csv                         ├─► bundle.py ──► ProjectSnapshot ──► registry.py ──► list of
 submittals.csv                    │   (+ references.py     (records.py)   ├ sequence.py      DetectedConflict
 procurement.csv                   │    cross-checks)                      ├ procurement.py   + SkippedCheck
 design/*.pdf  ──► drawings.py ────┤                                       └ shop_drawings.py      │
 shop/*.pdf    ──► drawings.py ────┘                                                               │
                                                    impact/network.py (float, downstream) ◄────────┤
                                                                                                   ▼
                                                              scripts/export_demo.py ──► frontend/src/data/project.json
                                                                                                   │
                                                                                                   ▼
                                                                                        Next.js demo web app
```

The key idea is the **`ProjectSnapshot`**, a plain Python object holding one project's
activities, dependencies, gates, submittals, procurement items, and drawing members. Parsers
*produce* it, checkers *consume* it, and the database layer can save and load it. Checkers never
touch the database, the clock, or the network, which keeps them easy to test.

### What exists vs. what is planned

| Built | Not built yet |
|---|---|
| All parsers (XER, CSV, steel PDFs) | Upload API endpoints (`app/api/` is empty) |
| All 12 detection rules | The background analysis job (`app/workers/` is empty) |
| Float and critical-path calculation | AI explanations of conflicts (the LLM service exists, nothing calls it yet) |
| The database schema and save/load of schedule data | Embeddings, retrieval, prompts (mentioned in CLAUDE.md, no files yet) |
| The LLM service with Claude-to-Ollama fallback | Reading scanned (non-vector) drawings |
| An evaluation harness with 100% recall on the sample | File storage (`app/storage/` is empty) |
| A demo frontend that reads exported JSON | A live connection from the frontend to the API |

For now the frontend doesn't call the API. `export_demo.py` runs the real engine and writes a
JSON file, and the frontend displays that file.

---

## 2. Construction terms used in the code

| Term | Meaning |
|---|---|
| **Activity** | One line in the schedule, such as "Drywall". It has planned and actual start/finish dates. |
| **Dependency / relationship** | A link between two activities. **FS** finish-to-start (B starts after A finishes), **SS** start-to-start, **FF** finish-to-finish, **SF** start-to-finish. |
| **Lag** | Days that must pass across a relationship. "SS + 7" means B starts at least 7 days after A starts. A negative lag is a *lead*. |
| **Gate** | A hold point: work may not start until an inspection or approval finishes (drywall waits for the above-ceiling inspection). |
| **Submittal** | A package (shop drawings, product data) a contractor sends to the designer for approval before building or ordering. |
| **Lead time** | Days from placing an order to delivery on site. |
| **Data date** | The "as of" date of the schedule. Coordo uses it as "today" and never reads the system clock, so results are repeatable. |
| **Total float** | How many days an activity can slip before it delays a successor or the project end. Zero or negative float means it is on the **critical path**. |
| **Framing plan** | The engineer's drawing of one floor's steel beams and girders. |
| **Shop / erection drawing** | The fabricator's version of that drawing, showing how they will actually build it. |
| **Grid lines** | The lettered and numbered reference lines on a plan (A, B, C... and 1, 2, 3...). Their labels sit in circles called *grid bubbles*. |
| **Section size** | A steel shape name such as `W18x35`: a wide-flange 18 in deep weighing 35 lb/ft. |
| **Top of steel (TOS)** | The elevation of a beam's top surface. |
| **Camber** | A slight upward curve built into a beam so it ends up flat once loaded, such as `c=3/4"`. |
| **Piece mark** | The fabricator's ID for a member, such as `B12`. |
| **Bill of materials (BOM)** | The table on a shop drawing listing each piece mark's size, camber, and TOS. |

---

## 3. Recurring concepts in the code

- **External id**: the ID a project team recognizes (`A1080`, `S-03`, `P-02`). Records refer to
  each other by external id rather than database UUIDs, so results stay stable when a project is
  re-imported.
- **`source_ref`**: where a record came from, such as `activities.csv:row 12` or
  `shop.pdf:page 2 (sheet E-4)`. Every conflict cites its sources this way.
- **`RowError`**: one problem in an input file, carrying its file, row (or page), column, and
  message. Parsers collect *all* errors instead of stopping at the first.
- **`DetectedConflict`**: one finding. It holds the rule, title, cited sources, computed `facts`,
  `slip_days`, `latest_feasible_date`, and a suggested `blocking_action`.
- **`SkippedCheck`**: a rule that could not be evaluated because data was missing. This keeps
  "we couldn't check" from looking like "no problem".
- **Fingerprint**: a hash of the rule plus the IDs of the records involved, *not* their dates. The
  same problem keeps the same identity across re-runs even when dates move.
- **Evidence hash**: a hash of the facts. When it changes, the AI explanation needs regenerating.
- **`ASSUMPTION:` comments**: every construction-domain judgment call is marked this way, so an
  industry expert can review them all with one search.

---

## 4. Repository root

| File | What it is |
|---|---|
| [README.md](README.md) | User-facing docs: quick start, the demo, loading a real project, the Ollama setup, the rule table, and the input file formats. |
| [CLAUDE.md](CLAUDE.md) | Instructions for AI coding assistants: architecture rules, folder layout, commands, conventions, and status. A good summary of the project's principles. |
| [overview.txt](overview.txt) | Your project proposal (motivation, problem, approach, week-by-week plan). Untracked by git. |
| [docker-compose.yml](docker-compose.yml) | Starts five containers: `db` (Postgres 16 with pgvector), `redis` (job queue), `api` (runs migrations, then FastAPI on :8000), `worker` (an RQ worker listening on the `analysis` queue, which has no jobs yet), and `web` (Next.js on :3000). Containers reach Ollama on your Mac at `host.docker.internal:11434`. |
| [.env.example](.env.example) | A template for `.env`: database credentials, the Anthropic key and model, the LLM fallback chain, the Ollama model, and the API URL the browser uses. |
| [.gitignore](.gitignore) | Ignores the usual build artifacts plus `frontend/src/data/project.json` and `frontend/public/local/`, so a real client's data is never committed. |

---

## 5. Backend (`backend/`)

Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic, NetworkX, and pdfplumber.

### 5.1 Build and configuration

| File | What it is |
|---|---|
| [pyproject.toml](backend/pyproject.toml) | Dependencies and tool config. The `dev` extra adds pytest and ruff; `localdb` adds `pgserver`, a bundled Postgres so tests run without Docker. Ruff runs at 100-char lines with import sorting and bug checks. Pytest marks DB tests as `integration`. |
| [Dockerfile](backend/Dockerfile) | Python 3.12-slim image that installs the package with dev extras. Shared by the `api` and `worker` containers. |
| [.dockerignore](backend/.dockerignore) | Keeps the venv, caches, and local storage out of the image. |
| [alembic.ini](backend/alembic.ini) | Points Alembic at the `alembic/` folder. |

### 5.2 Database migrations (`backend/alembic/`)

| File | What it is |
|---|---|
| [env.py](backend/alembic/env.py) | Alembic's entry point. It imports every model so `Base.metadata` knows all tables, and takes the DB URL from the Alembic config or from app settings. |
| [script.py.mako](backend/alembic/script.py.mako) | The template for new migration files. |
| [versions/0001_initial_schema.py](backend/alembic/versions/0001_initial_schema.py) | The only migration so far. It enables the `vector` extension, creates all 15 tables, and seeds the default organization (`00000000-0000-4000-8000-000000000001`). It's autogenerated from the models, and a test checks that the two stay in sync. |

### 5.3 App entry point and core (`backend/app/`, `backend/app/core/`)

| File | What it is |
|---|---|
| [app/main.py](backend/app/main.py) | The FastAPI app. The only route so far is `GET /health`, which pings Postgres and Redis and returns 503 "degraded" if either is down. CORS allows the frontend origin. FastAPI's auto docs are at `/docs`. |
| [core/config.py](backend/app/core/config.py) | `Settings`, read from environment variables or `.env` by pydantic-settings: database and Redis URLs, storage dir, CORS, and every LLM setting (provider chain, Claude model/effort/timeout/retries, Ollama URL/model/timeout, the thinking toggle). `get_settings()` is cached. |
| [core/db.py](backend/app/core/db.py) | The SQLAlchemy `Base` class, a cached engine, and `get_db()`, a FastAPI dependency that yields one session per request. |
| [core/org.py](backend/app/core/org.py) | The multi-tenant seam. `get_current_org()` returns the default org for now. When login is added, only this function changes, and every caller keeps working. |

### 5.4 Database models (`backend/app/models/`)

SQLAlchemy tables. Enum-like columns are plain strings rather than Postgres enums, so adding a
value needs no migration.

| File | What it is |
|---|---|
| [base.py](backend/app/models/base.py) | Mixins: `IdMixin` (UUID primary key), `TimestampMixin` (`created_at`/`updated_at`), `TenantMixin` (adds `org_id`, required on every tenant table), and `ProjectScopedMixin` (adds `project_id`). Deleting an org or project cascades to its rows. |
| [project.py](backend/app/models/project.py) | `Organization` (the tenant), `Project` (name plus `data_date`), and `Party` (a company on the project, such as "Northwind Mechanical", with its discipline; unique per project). |
| [schedule.py](backend/app/models/schedule.py) | `Activity`, `ActivityDependency` (a check constraint allows only FS/SS/FF/SF; `lag_days` is in calendar days), and `ActivityGate` (gated activity waits for gate activity). |
| [supply.py](backend/app/models/supply.py) | `Submittal`, `SubmittalActivity` (many-to-many link between submittals and activities), and `ProcurementItem` (lead time ≥ 0, linked submittal, order/delivery/on-site dates, install and inspection activities). |
| [analysis.py](backend/app/models/analysis.py) | Tables for the future pipeline: `Upload` (an uploaded file with validation errors), `AnalysisJob` (durable job status, since RQ results expire), `Conflict` (a stored finding with severity, evidence JSON, fingerprint, `evidence_hash`, AI explanation fields, `ai_model`, and open/acknowledged/resolved status), and `ConflictParty`. Nothing writes to these yet. |
| [documents.py](backend/app/models/documents.py) | `Document` and `DocumentChunk` with a 384-dimension `embedding` vector column (sized for the bge-small model), for future semantic search over documents. Unused so far. |
| [\_\_init\_\_.py](backend/app/models/__init__.py) | Re-exports every model so `from app.models import Activity` works and Alembic sees all tables. |

### 5.5 Pydantic schemas (`backend/app/schemas/`)

| File | What it is |
|---|---|
| [project.py](backend/app/schemas/project.py) | API request/response shapes: `ProjectCreate`, `ProjectRead`, `PartyRead`. Ready for the project endpoints, which don't exist yet. |

### 5.6 Domain layer (`backend/app/domain/`)

Plain Python with no database. This is the shared language between parsers and checkers.

| File | What it is |
|---|---|
| [enums.py](backend/app/domain/enums.py) | Every fixed vocabulary: `Discipline`, `ActivityStatus`, `ActivityType`, `RelationshipType`, `SubmittalStatus`, `ConflictType` (sequence/procurement/shop_drawing), `DrawingRole` (design/shop), `Severity`, `ConflictStatus`, `AIStatus`, `JobStatus`, `FileKind`, `UploadStatus`. All are `StrEnum`, so they compare equal to their string values. |
| [records.py](backend/app/domain/records.py) | Frozen dataclasses: `ActivityRecord` (with `effective_start`/`effective_finish`, where actual dates override planned ones, and `is_complete`), `DependencyRecord`, `GateRecord`, `SubmittalRecord`, `ProcurementRecord`. For drawings: `GridCoordinate` (a grid name plus an offset in feet, printed like `C+15'`), `DrawingSheetRecord` (one plan page), and `DrawingMemberRecord` (one steel member with size, camber, TOS, piece mark, page, and bounding box; `location` reads like `B/2-3`). Finally `ProjectSnapshot`, which bundles them all. |
| [units.py](backend/app/domain/units.py) | Pure parsing and formatting for drawing units. `parse_length` turns `38'-7 1/2"`, `1/2"`, or `0.75` into inches. `format_feet_inches` and `format_inches` go the other way, rounded to 1/16". `normalize_section` turns `W18X35`, `W 18x35`, and `W18×35` into `W18x35`. `find_section` finds a section inside a label, and `section_weight` pulls out the lb/ft. |

### 5.7 Parsers (`backend/app/parsers/`)

Turn uploaded bytes into records, collecting every error with its location.

| File | What it is |
|---|---|
| [errors.py](backend/app/parsers/errors.py) | `RowError` (file, row, field, message, optional page; prints as `file (row 12, name): message`) and the generic `ParseResult[T]` (records, errors, warnings). |
| [csv_common.py](backend/app/parsers/csv_common.py) | Shared CSV machinery. `decode_text` handles UTF-8 with a BOM and falls back to Windows-1252 (common in Excel exports). `Row` wraps one CSV row with typed accessors (`text`, `date`, `integer`, `choice`, `boolean`, `id_list`), each recording an error instead of crashing on bad input. Dates may be `YYYY-MM-DD` or US `MM/DD/YYYY`. `parse_rows` checks required columns, skips blank lines, flags rows with extra cells, and keeps true row numbers. |
| [csv_importers.py](backend/app/parsers/csv_importers.py) | One function per CSV format: `parse_activities_csv`, `parse_dependencies_csv`, `parse_gates_csv`, `parse_submittals_csv`, `parse_procurement_csv`. Each defines how a row becomes a record, plus checks such as finish not before start, `approved` status requiring an approved date (and the reverse), non-negative lead time, and no duplicate IDs. |
| [xer.py](backend/app/parsers/xer.py) | The Primavera P6 importer. An XER file is tab-separated: `%T` names a table, `%F` lists fields, `%R` is a row. It reads `PROJECT` (data date from `last_recalc_date`; only one project per file), `TASK` (activities, using target dates with early dates as fallback), and `TASKPRED` (relationships). Lag hours convert to days using the successor's calendar hours per day. Level-of-effort and WBS-summary tasks are skipped with a warning. The party comes from a `RESP` activity code, else the WBS name. Discipline and activity type are guessed from keywords ("inspect" means inspection, "hvac" means HVAC). Links to tasks in other projects become warnings. |
| [drawings.py](backend/app/parsers/drawings.py) | **The steel PDF reader, the most intricate file in the project.** Explained step by step below. |
| [references.py](backend/app/parsers/references.py) | Cross-file checks that run once every file is loaded: each dependency, gate, submittal link, and procurement link must point at an activity or submittal that exists. Errors cite the row of the referring file. |
| [bundle.py](backend/app/parsers/bundle.py) | `build_snapshot(files, drawings)`, the one function that runs all parsers and returns a `BundleResult` (snapshot, errors, warnings). An XER file takes priority over the activity/dependency CSVs. It also warns when a shop drawing names a submittal that isn't in the log. |
| [store.py](backend/app/parsers/store.py) | Moves snapshots in and out of the database. `replace_project_data` deletes a project's schedule and supply rows and re-inserts them from a snapshot, mapping external ids to UUIDs. It keeps existing `Party` rows so stored conflicts stay linked, and sets the project's data date only if it has none. `load_snapshot` rebuilds a `ProjectSnapshot` from the DB. Drawing members are not stored yet. |

#### How `drawings.py` reads a steel plan

For each PDF page:

1. **Text.** pdfplumber extracts every word with its position and font size. Words on the same
   baseline that sit close together are joined into `TextLine`s. A page with no text layer is a
   scan, so it gets a warning and is skipped.
2. **Grid.** It finds circles of bubble size (16–72 pt) that contain a single grid-like name
   (`A`, `3`, `B.5`). If a thin or dashed vertical line passes through the circle's center, it's
   a vertical grid line (an x position); a horizontal one gives a y position. It needs at least
   two of each, otherwise the page isn't a plan.
3. **Sheet info.** The sheet number is the largest text shaped like `S-104` or `E-4`. The scale
   note `SCALE: 1/8" = 1'-0"` becomes *points per foot* (1/8 in × 72 pt/in = 9 pt per foot). A
   missing scale is an error. The level comes from the biggest title containing `LEVEL 4` or
   `ROOF FRAMING`. It also reads the submittal ID (`SUBMITTAL S-03`) and the default top of steel
   from the general notes (`TOS EL. 38'-7 1/2" UNLESS NOTED OTHERWISE`).
4. **Bill of materials.** It looks for a `MARK` header in the same row as a `SIZE` header, works
   out column boundaries from the header, and reads rows downward until the row spacing breaks or
   a cell stops looking like a piece mark.
5. **Members.** Any solid (not dashed) line at least 1.2 pt wide, inside the grid area, at least
   1 ft long, and perfectly horizontal or vertical is a member. Diagonals are counted and skipped
   with a warning.
6. **Labels.** Each text line near the plan is parsed for a section size, `c=3/4"` camber,
   `TOS 38'-6"`, and piece marks. It's assigned to the nearest member within 20 pt. A label that's
   too far away, or equally close to two members, is skipped with a warning rather than guessed.
7. **Building the record.** The member's endpoints are converted into grid coordinates: the
   nearest grid line at or before the point, plus an offset in whole inches, snapped to zero
   within 3 inches. That's how `C+15'/3-4` (an infill beam 15 ft past grid C, spanning 3 to 4)
   gets its name. If the member has a piece mark found in the BOM, the BOM values win, and any
   disagreement with the plan label is warned. On a design plan, a sized member with no camber
   label means zero camber. A missing TOS falls back to the general-note default.
8. **Sanity checks.** It warns when a BOM mark never appears on the plan, or appears a different
   number of times than the BOM quantity. Duplicate IDs get a location or counter suffix.

Each member ends up with an ID like `S-104:B/2-3` (design) or `E-4:B12` (shop), plus its page
and bounding box, so the UI can highlight it on the drawing.

### 5.8 Checkers (`backend/app/checkers/`)

Pure functions: `ProjectSnapshot` in, `CheckResult` (conflicts plus skipped checks) out.

| File | What it is |
|---|---|
| [base.py](backend/app/checkers/base.py) | The shared output types: `SourceRecord` (a citation with kind, external id, source_ref, name, and document/page/bbox for drawing members), `DetectedConflict` (with the `fingerprint`, `evidence`, `evidence_hash`, and `affected_item_ids` properties), `SkippedCheck`, `CheckResult`, and the `Checker` protocol (any class with a `name` and a `check(snapshot)` method). `known_parties` drops "Unassigned" and duplicates. |
| [common.py](backend/app/checkers/common.py) | Date logic shared by two checkers. `effective_approval_date` uses the actual approval date if approved, else the required date, but never earlier than the data date (an approval that's still outstanding can't happen in the past, so overdue items keep slipping). `deadline_sentence` writes "Do X by DATE." and adds "That date is already past" when needed. |
| [sequence.py](backend/app/checkers/sequence.py) | Rules **SEQ-01 to SEQ-04**. **SEQ-01**: for each dependency it picks the right pair of dates for the relationship type (FS compares predecessor finish to successor start, and so on), adds the lag, and flags a successor that's too early, with the slip in days. **SEQ-02**: an activity starts before its linked submittal's effective approval date. **SEQ-03**: gated work starts before the gate activity finishes. **SEQ-04**: dependency loops, found with NetworkX strongly connected components and reported once per loop. Links inside a loop are skipped by SEQ-01 so the loop isn't reported several times. Findings where everything involved is already complete are suppressed. Same-day boundaries are allowed. |
| [procurement.py](backend/app/checkers/procurement.py) | Rules **PROC-01 to PROC-03**. **PROC-01**: order date (or the data date, if not yet ordered) plus lead time lands after the required on-site date. It reports the latest order date. **PROC-02**: the linked submittal is approved after the latest possible order date (on-site date minus lead time). **PROC-03**: the expected delivery (or order date plus lead time) lands after the install activity starts. |
| [shop_drawings.py](backend/app/checkers/shop_drawings.py) | Rules **STL-01 to STL-05**. It groups members by role and level. For each level with shop drawings it requires exactly one design sheet and one shop sheet, then runs `match_members`: every design/shop pair running the same direction whose grid line, start, and end are all within 1 ft is a candidate, and pairs are taken closest first, one-to-one. Matched pairs are compared for **STL-01** size (labelled "lighter" or "heavier" by weight), **STL-04** top of steel, and **STL-05** camber, with a 1/16" tolerance. Unmatched design members are **STL-02** (missing); unmatched shop members are **STL-03** (extra). Each conflict cites both members with page and bbox, plus the submittal, and suggests returning the submittal for correction. |
| [severity.py](backend/app/checkers/severity.py) | Turns a conflict into critical/high/medium/low. Schedule rules use slip days (≥30 critical, ≥14 high, ≥5 medium), and loops or milestone hits are always critical. Steel rules use the problem type: a lighter section or a missing member is high, a heavier section is medium, and a TOS off by 1" or more is high. The thresholds are placeholders for experts to tune. |
| [registry.py](backend/app/checkers/registry.py) | The list of checkers. `run_checkers` runs all three and sorts the results by rule and fingerprint, so the output order is stable. A new checker only needs adding here. |

### 5.9 Impact analysis (`backend/app/impact/`)

| File | What it is |
|---|---|
| [network.py](backend/app/impact/network.py) | Schedule network math on a NetworkX graph. `total_float` does a **backward pass**: starting from the project's last finish, it walks activities in reverse topological order. Each activity's late finish is the tightest bound its successors allow, given each relationship type and lag. Total float is late finish minus current finish, and float ≤ 0 means critical. Links inside loops are removed first, because a loop has no valid late dates. `downstream_activities` returns every activity reachable after a set of activities, in schedule order, so the UI can show what a conflict could push back. |

### 5.10 AI layer (`backend/app/ai/`)

| File | What it is |
|---|---|
| [llm_service.py](backend/app/ai/llm_service.py) | **The only module allowed to call a language model.** `LLMService.generate(system, prompt, output_type, check)` tries providers in order. Each answer must parse as the given Pydantic model and pass an optional domain `check`. If it doesn't, the same provider gets one retry with the problems listed. Failures fall into three kinds: `ProviderUnavailable` (no key, network down, 429/5xx, and so on) moves on to the next provider; `ProviderRequestError` (a malformed request, meaning our bug) stops; `ProviderRefused` (a safety refusal) stops and is never re-sent to the local model. `AnthropicProvider` calls Claude with structured JSON output, an effort setting, and Anthropic's server-side refusal fallback. `OllamaProvider` calls the local `/api/chat` with the JSON schema, temperature 0, and thinking turned off. `strict_json_schema` makes every field required and forbids extra fields. `LLMResult.model_label` (such as `anthropic:claude-opus-5-5`) records which model wrote an answer. `build_llm_service` builds the chain from settings. |
| [check_llm.py](backend/app/ai/check_llm.py) | A command-line health check: `python -m app.ai.check_llm` (full chain) or `--only ollama`. It asks a tiny question and prints which model answered and whether the fallback was used. |

### 5.11 Empty placeholder packages

[app/api/](backend/app/api/), [app/storage/](backend/app/storage/), and
[app/workers/](backend/app/workers/) contain only an empty `__init__.py`. They reserve space for
the upload endpoints, file storage, and the analysis job. The other `__init__.py` files exist
only so Python treats each folder as a package.

### 5.12 Scripts (`backend/scripts/`)

| File | What it is |
|---|---|
| [export_demo.py](backend/scripts/export_demo.py) | **The bridge between engine and frontend.** With no arguments it loads the sample project. With `--project FOLDER` it looks for `*.xer`, the named CSVs, and `design/*.pdf` and `shop/*.pdf`. It runs `build_snapshot`, `run_checkers`, `total_float`, and `downstream_activities`, renders each drawing sheet to a grayscale PNG with pypdfium2 (which pdfplumber already depends on), and writes everything to one JSON file. The sample goes to `sample.json` plus `project.json` (with images in `public/demo/`); a real project goes only to the git-ignored `project.json` and `public/local/`. Each conflict gets a short ID (the first 12 characters of its fingerprint), a severity, the activities it touches (including through its submittal or procurement item), and its downstream activities. |

### 5.13 Evaluation (`backend/eval/`)

| File | What it is |
|---|---|
| [expected_conflicts.json](backend/eval/expected_conflicts.json) | The answer key: 23 conflicts seeded in the sample project, **written by hand**, each with a rule, the records involved, the expected slip, and the expected design/shop values for drawing conflicts. It must never be generated from checker output, or the test would just compare the code with itself. |
| [run_eval.py](backend/eval/run_eval.py) | Loads the sample (with a CSV schedule, an XER schedule, or both), runs the checkers, and matches detected to expected conflicts by `(rule, set of records)`. It reports precision, recall, misses, false positives, wrong slips, wrong drawing values, import warnings, and skipped checks. It exits non-zero unless everything matches. `--show-conflicts` lists every finding. |

### 5.14 Tests (`backend/tests/`)

[conftest.py](backend/tests/conftest.py) provides the database fixtures. It uses
`TEST_DATABASE_URL` if set, otherwise it starts a throwaway `pgserver` Postgres, runs the
migrations, and gives each test a session that is rolled back afterwards.

**Unit tests** (no database):

| File | What it covers |
|---|---|
| [test_units.py](backend/tests/unit/test_units.py) | Length parsing and formatting round trips, and section-name normalization. |
| [test_csv_importers.py](backend/tests/unit/test_csv_importers.py) | Valid rows, every kind of bad cell, row numbers with blank lines, BOM/Windows encoding, leap days, US dates, duplicates, approved/date consistency, and cross-file reference errors. |
| [test_xer.py](backend/tests/unit/test_xer.py) | Field mapping, fallback dates, milestones, the party lookup order, lag conversion per calendar, skipped LOE tasks, external links, bad rows, multiple projects, and that XER and CSV give the same schedule. |
| [test_drawing_parser.py](backend/tests/unit/test_drawing_parser.py) | Reads the sample PDFs and checks labels, BOM joining, and page positions. It also builds small broken PDFs to test each warning and error (missing scale, missing level, unlabeled members, BOM quantity mismatch, cover pages, unreadable files). |
| [test_sequence_checker.py](backend/tests/unit/test_sequence_checker.py) | Every relationship type with lags, leap-year and year-boundary math, actual vs. planned dates, boundary days, overdue approvals, gates, loops (self-loops, separate loops, a diamond that isn't a loop), and suppression of completed work. |
| [test_procurement_checker.py](backend/tests/unit/test_procurement_checker.py) | Exact-boundary and one-day-late cases for all three PROC rules, unordered items, delivery fallback, skipped checks, severity thresholds, fingerprint stability, and the evidence hash. |
| [test_shop_drawing_checker.py](backend/tests/unit/test_shop_drawing_checker.py) | Size/TOS/camber tolerances and severities, missing and extra members, matching tolerance (a few inches is the same member, two feet is not), one-to-one matching, skipped levels, and citations. |
| [test_network.py](backend/tests/unit/test_network.py) | Float values, each relationship type, negative float, loops being ignored, and downstream ordering. |
| [test_llm_service.py](backend/tests/unit/test_llm_service.py) | Uses fake Claude and Ollama clients to test fallback on outages, no fallback on bad requests or refusals, the single corrective retry, code-fenced JSON, truncated output, the strict schema, and building the chain from settings. |
| [test_eval.py](backend/tests/unit/test_eval.py) | Runs the full evaluation in tests: 100% precision and recall for both CSV and XER, the sample is the stated size, every rule and relationship type is covered, and the comparison logic itself catches misses, false positives, and wrong values. |
| [test_health.py](backend/tests/unit/test_health.py) | `/health` returns ok, or 503 when a dependency is down. |

**Integration tests** (real Postgres):

| File | What it covers |
|---|---|
| [test_schema.py](backend/tests/integration/test_schema.py) | Every table has `org_id`, migrations match the models, downgrade and re-upgrade work, the default org is seeded, constraints reject bad data, cascading deletes work, and pgvector similarity search works. |
| [test_store.py](backend/tests/integration/test_store.py) | A snapshot round-trips through the DB unchanged, re-import keeps party IDs, and the data date is only set when empty. |
| [test_sample_round_trip.py](backend/tests/integration/test_sample_round_trip.py) | Saving the sample project to the DB and loading it back gives the same conflicts as running on it directly. |

---

## 6. Sample data (`sample_data/`)

A fictional project, the **Cedar Point Office Building**: 63 activities, 15 submittals, 8
long-lead items, and steel plans for levels 4 to 6. Everything here is generated, and the output
is committed.

| File | What it is |
|---|---|
| [generate.py](sample_data/generate.py) | Builds the project data, using only the standard library. It defines parties and activities with durations and finish-to-start predecessors, runs a forward pass so the base schedule is clean, then **deliberately seeds conflicts** (a plumbing SS+7 lag ignored, temporary power removed before permanent power is live, an HVAC loop, steel erected before approval, a generator ordered too late) along with **decoys** that sit exactly on a rule's boundary and must *not* be flagged. It writes all the CSVs and an equivalent `schedule.xer`, then calls `drawings.py`. |
| [drawings.py](sample_data/drawings.py) | Draws the steel PDFs with a tiny hand-written PDF writer (Helvetica text plus vector lines, like a CAD export). `design_members` lays out girders, beams, and infill beams on a 5×4 grid at 30 ft bays, with a depressed slab in one level 4 bay. `shop_members` copies the design and seeds six differences: a beam one size too light (L4), dropped camber (L4), a missing infill beam (L5), an extra beam from an old layout (L5), a girder detailed heavier (L6), and a girder 6 in low (L6). Design sheets label sizes on the plan; shop sheets use piece marks plus a bill of materials. Note: its docstring mentions `backend/eval/expected_drawing_conflicts.json`, but that file doesn't exist. The drawing conflicts live in `expected_conflicts.json`. |
| `activities.csv`, `dependencies.csv`, `gates.csv`, `submittals.csv`, `procurement.csv` | The generated project data in the CSV formats documented in the README. |
| `schedule.xer` | The same schedule in P6 XER format. It includes the seeded loop, which real P6 wouldn't allow, so treat it as a parser test fixture. |
| `documents/structural_framing_plans_S-104_to_S-106.pdf` | The engineer's design set (Keystone Structural Engineers). |
| `documents/S-03_steel_shop_drawings_L4-L6.pdf` | The fabricator's submittal S-03 (Ironbridge Steel Fabricators), sheets E-4 to E-6. |

To rebuild everything: `python3 sample_data/generate.py`, then
`cd backend && .venv/bin/python scripts/export_demo.py`.

---

## 7. Frontend (`frontend/`)

Next.js 16 (App Router), React 19, TypeScript, and Tailwind 4. The whole app reads one JSON file
at build time. It has no API calls and computes no findings; it only sorts, filters, groups, and
draws.

### 7.1 Build and configuration

| File | What it is |
|---|---|
| [package.json](frontend/package.json) | Scripts: `dev`, `build`, `start`, `lint`, `typecheck`, and `use-sample`. `predev`, `prebuild`, and `pretypecheck` first run `ensure-data.mjs`, so `project.json` always exists. |
| [scripts/ensure-data.mjs](frontend/scripts/ensure-data.mjs) | Copies `sample.json` to `project.json` when it's missing, or always with `--sample`. |
| [next.config.ts](frontend/next.config.ts) | `output: "standalone"` produces a small self-contained server for Docker. |
| [tsconfig.json](frontend/tsconfig.json) | Strict TypeScript, JSON imports enabled, and the `@/` alias for `src/`. |
| [eslint.config.mjs](frontend/eslint.config.mjs) | Next.js core-web-vitals and TypeScript lint rules. |
| [postcss.config.mjs](frontend/postcss.config.mjs) | Hooks Tailwind into the CSS build. |
| [Dockerfile](frontend/Dockerfile) | Two stages: `npm ci` and build on Node 24, then copy only the standalone server and static files into a small runtime image. |
| [.dockerignore](frontend/.dockerignore) | Excludes `node_modules` and `.next`. |
| `package-lock.json` | Exact dependency versions. Never edit by hand. |

### 7.2 Data (`frontend/src/data/`, `frontend/public/`)

| File | What it is |
|---|---|
| `src/data/sample.json` | The exported sample project. It's committed, and you should never edit it by hand; rerun `export_demo.py` instead. |
| `src/data/project.json` | What the app actually shows. Git ignores it, because it may hold client data. |
| `public/demo/sheets/*.png` | Rendered images of the six sample sheets, used to show and crop the drawings. |

### 7.3 Library code (`frontend/src/lib/`)

| File | What it is |
|---|---|
| [types.ts](frontend/src/lib/types.ts) | TypeScript types matching exactly what `export_demo.py` writes: `Activity`, `Dependency`, `Submittal`, `ProcurementItem`, `Source`, `Conflict`, `Sheet`, and `DemoData`. Change both together. |
| [data.ts](frontend/src/lib/data.ts) | Imports `project.json` and builds lookups (`activityById`, `sheetByName`, `conflictsByActivity`). It also holds the `bySeverity` sort, the category labels, and date helpers that work in whole UTC days so dates never shift with your time zone. `shortParty` trims company names, and `sheetOf` finds a member's sheet from its ID prefix. |

### 7.4 Layout and shared components (`frontend/src/app/layout.tsx`, `frontend/src/components/`)

| File | What it is |
|---|---|
| [app/layout.tsx](frontend/src/app/layout.tsx) | The root HTML layout. It sets the page title and wraps every page in `Shell`. |
| [app/globals.css](frontend/src/app/globals.css) | One line that imports Tailwind. |
| [components/Shell.tsx](frontend/src/components/Shell.tsx) | The app frame: a dark sidebar (logo, project card, nav links with an issue count) and a top bar with the project date range and data date. On small screens it collapses to a top nav. |
| [components/ui.tsx](frontend/src/components/ui.tsx) | Small reusable pieces: `cx` (joins class names), `SeverityPill`, `StatusPill`, `Card`, `PageHeader`, `Toggle`, and `Segmented` (a button group). |

### 7.5 Pages and their views

Each folder under `src/app/` is a URL. The small `page.tsx` files read query parameters such as
`?issue=` and hand them to a client component that does the real work.

| File | What it is |
|---|---|
| [app/page.tsx](frontend/src/app/page.tsx) | **Overview (`/`)**: headline stats (open issues, critical activities, negative float, overdue submittals, drawing discrepancies, progress), a "Needs attention" list by severity, issues by category, upcoming milestones, and a collapsible import report of errors and warnings. Steel issues link to the drawing review; others link to the issue list. |
| [app/schedule/page.tsx](frontend/src/app/schedule/page.tsx) → [components/schedule/ScheduleView.tsx](frontend/src/components/schedule/ScheduleView.tsx) | **Schedule (`/schedule`)**: a P6-style Gantt chart, the largest frontend file. On the left is a table (ID, name, dates, duration, float); on the right, a timeline with bars, milestones, a data-date line, late-finish markers, and dependency arrows, with violated links highlighted. You can zoom (week/month/quarter), group by party or discipline, search, and filter to the critical path or activities with issues. Clicking an activity opens a detail pane with tabs for general info, relationships, linked submittals and procurement, and issues. "Trace" on an issue dims everything except the affected and downstream activities. |
| [app/drawings/page.tsx](frontend/src/app/drawings/page.tsx) → [components/drawings/DrawingReview.tsx](frontend/src/components/drawings/DrawingReview.tsx) | **Shop drawing review (`/drawings`)**: a list of steel discrepancies. For the selected one it shows design and shop crops side by side, the design vs. shop value, the required action, and the schedule impact (the linked submittal and the erection activity it holds up), plus a full sheet viewer with markers. If the project has no drawings, it explains how to add them. |
| [components/drawings/DrawingCrop.tsx](frontend/src/components/drawings/DrawingCrop.tsx) | `DrawingCrop` shows one zoomed region of a sheet PNG, centered on a member's bbox, using CSS positioning (no canvas), with the member outlined in the design or shop color. `SheetViewer` shows a whole sheet with clickable markers for every issue on it. PDF points map directly to percentages of the image. |
| [app/submittals/page.tsx](frontend/src/app/submittals/page.tsx) | **Submittals (`/submittals`)**: the submittal register with status, dates, overdue flags (required date before the data date), linked activities, and any issues each submittal causes. |
| [app/procurement/page.tsx](frontend/src/app/procurement/page.tsx) | **Procurement (`/procurement`)**: each long-lead item with its order, arrival, on-site and install dates drawn as a small timeline, plus its issues. |
| [app/issues/page.tsx](frontend/src/app/issues/page.tsx) → [components/IssuesView.tsx](frontend/src/components/IssuesView.tsx) | **Issues (`/issues`)**: every conflict, filterable by category, severity, and search text. Expanding one shows its facts, cited sources (with file and row), parties, required action, and the affected and downstream activities. |

---

## 8. How the pieces run together

**Everyday development:**

```bash
# Backend checks (from backend/)
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest
.venv/bin/python eval/run_eval.py        # must show 100% recall, 0 false positives

# Refresh the demo after changing rules or sample data
.venv/bin/python scripts/export_demo.py

# Frontend (from frontend/)
npm run dev        # http://localhost:3000
npm run lint && npm run typecheck && npm run build
```

**The full stack:** `docker compose up --build` starts Postgres, Redis, the API (with migrations),
the worker, and the web app.

**Adding a new detection rule:**

1. Add a method to an existing checker, or create a new checker class in `app/checkers/` that
   returns a `CheckResult`.
2. Register a new checker in `registry.py`.
3. Add a severity case in `severity.py` if needed.
4. Seed the scenario in `sample_data/generate.py` or `drawings.py` (plus a decoy) and regenerate.
5. Write the expected conflict **by hand** into `expected_conflicts.json`.
6. Add unit tests, add a rule description to `RULES` in `export_demo.py`, and re-export.

---

## 9. Loose ends worth knowing about

- **The AI isn't connected yet.** `llm_service.py` is complete and tested, but no prompt or
  pipeline calls it, so conflicts have no AI explanations yet. The DB columns for them
  (`ai_explanation`, `ai_model`, and so on) are ready.
- **The database isn't used by the demo.** The demo goes straight from files to JSON. `store.py`
  saves and loads schedule data in tests, but drawing members aren't stored, and the `conflicts`,
  `uploads`, and `analysis_jobs` tables are still empty.
- **The worker container has nothing to run.** It listens on the `analysis` queue, but no job is
  defined yet.
- **CLAUDE.md mentions files that don't exist yet**, such as `pipeline.py` and the embeddings,
  retrieval, prompts, and output-guard modules in `app/ai`. They're planned.
- **A stale reference**: [sample_data/drawings.py](sample_data/drawings.py) points to
  `expected_drawing_conflicts.json`, which was merged into `expected_conflicts.json`.
- **pypdfium2** is used by `export_demo.py` but isn't listed directly in `pyproject.toml`. It
  installs because pdfplumber depends on it.
- **The evaluation's limits**: a perfect score shows the rules catch the seeded scenarios. The
  same author wrote the rules, drawings, and scenarios, so it doesn't prove accuracy on real
  projects. Real drawings and schedules are the next real test.
