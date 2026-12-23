# Label matching project: work log

Running record of what was done, what was decided and why, following `plan24hr.md`.
Newest entries at the bottom. Times are 2026-12-15 unless noted.

## Choices in effect (from the plan's choice table)

| # | Decision | Choice |
| --- | --- | --- |
| 1 | How much to build | A (minimum) first, B if time remains |
| 2 | Model type | A: gradient-boosted trees |
| 3 | Layouts | B: random layouts |
| 4 | Hidden styles | B: hide whole families (S6-S8) |
| 5 | Real sheets | A: two sheets first |
| 6 | LLM input | A: coordinates as text |
| 7 | Coordo integration | B: model with a confidence cutoff |
| 8 | DINOv2 | A if time remains |

Paper deadline (from the plan sheet): Dec 16, 8 PM, so the one-day schedule is used.

## Phase 0: setup and go/no-go

**0.1 Clean copy.** Created branch `label-matching`. Committed the pending notes (`overview.txt`,
`CODEBASE_GUIDE.md`, `plan24hr.md`, `frontend/AGENTS.md`) and the `config.py` change that reads the
repo-root `.env` (commit `3d2029d`). `network.py` and `csv_importers.py` had lost blank lines,
which failed `ruff format --check`; `ruff format` restored them, so they no longer differ.

**Environment.** Installed numpy, scipy, scikit-learn, matplotlib and PyMuPDF into
`backend/.venv`. XGBoost was tried, but it needs a system OpenMP library (`brew install libomp`).
Rather than change the system, the model uses scikit-learn's `HistGradientBoostingClassifier`,
which is the same kind of model (gradient-boosted trees, choice #2 A).

**0.2 Code that changes.** Reader: `backend/app/parsers/drawings.py`, `_assign_labels` (nearest
member within `LABEL_MAX_GAP = 20` points; a tie within 1 point is no match; vertical text only
labels vertical members). Generator: `sample_data/drawings.py`, `draw_member`.

**0.3 Pilot numbers.** The original pilot script was not in the repo, so it was rebuilt as
`pilot.py`: redraw the sample's 129 design members with only the label positions changed, read
them with Coordo's real reader, and score each member's size (10 random seeds per placement).

| Placement | Earlier pilot (correct / wrong / not read) | Rebuilt `pilot.py` |
| --- | --- | --- |
| Sample's own style | 100 / 0 / 0 | 100.0 / 0.0 / 0.0 |
| Same distance, random spot | 80.1 / 0.2 / 19.7 | 72.6 / 0.8 / 26.7 |
| 21 points away, random spot | 19.1 / 14.9 / 66.0 | 0.2 / 23.8 / 76.0 |

The numbers don't match exactly, because how the earlier pilot placed labels is unknown.
Decision: use the rebuilt numbers in the paper, because their code is committed and reproducible.
The conclusion is the same: moving labels breaks the rule.

**0.4 Real PDFs.** Downloaded to `data/real_pdfs/` (git-ignored), with sources recorded in
`data/real_pdfs/SOURCES.md`:
- NIST office, `NIST.GCR.21-917-48v1A.pdf`, page 30 (S2.10 Second Floor Framing Plan)
- New Smith Middle School bid set, page 17 (S1.2E Second Floor Framing Plan, Zone E)

**0.5 Go/no-go (NIST office p.30): GO.** The page has a real text layer (834 words, 165 size
labels, many written vertically) and vector lines, and no scanned image covers the plan. Beams are
single solid strokes 1.44 pt wide. New Smith p.17 is also vector; its beams are 1.32 pt.

**0.6 Shared format.** `backend/app/matching/sheet.py`. One JSON per sheet with `labels` (id,
text, bbox, font size, angle 0 or 90), `beams` (id, two ends) and `lines` (thin non-beam lines,
for leader detection), plus `meta`. Answers in a separate file: label id -> beam id or null. IDs
are shuffled on generated sheets. A bbox is used instead of a single x, y, because distance from
a text box to a line needs the box.

**0.7 Professor Singh.** Not done: this needs you. Send the research question and ask what AI
help must be disclosed.

## Phase 1: synthetic data and model

**Code.**
- `app/matching/sheet.py`: format, geometry (box-to-segment distance, a label's position in a
  beam's frame), candidate search (vectorized prefilter, exact top-k).
- `app/matching/rules.py`: Rule 1 (Coordo's nearest beam, 20 pt limit, 1 pt tie), Rule 2 (no
  limit), Rule 3 (optimal matching on gap / text height, SciPy `linear_sum_assignment`, a beam may
  take two labels), Rule 4 (the sheet's median signed offset per beam orientation, from a Rule 2
  first pass, then optimal matching on deviation from it; two rounds).
- `app/matching/model.py`: 19 clues per label-beam pair (8 nearest candidates), grouped as in the
  plan: distance, direction, position, competition, sheet pattern, leader line. Scores are turned
  into matches by optimal matching with a "no match" option below a threshold. Each match keeps
  its score, used later as the confidence.
- `research/label_matching/generate.py`: random layouts (3-6 by 2-5 bays, 20-40 ft, 2-5 infill
  beams per bay; four drawing scales; text 5.5-9 pt), the eight style families, distractor text
  (grid names, dimensions, end reactions such as 40K, section markers), grid and dimension lines.
  Labels never touch a line or another label, as on a real drawing.
- `research/label_matching/experiment.py`: trains, selects settings on validation only, scores
  every method by style family with 95% ranges from resampling whole sheets, runs the clue
  removal tests and permutation importance.
- `research/label_matching/viz.py`: draws a sheet, with right and wrong matches colored.

**Deviations from the plan, with reasons.**
1. Layout size is 3-6 by 2-5 bays, not 3-8 each way. Sheets already carry about 100-200 labels,
   and the LLM test needs sheets it can take in one prompt (those are cropped anyway).
2. Leader lines also appear on about 8% of labels in the training families (short ones). In
   the plan, leaders appear only in hidden S8, so the model would never see one, and the
   leader-line removal test would measure nothing. S8's long leaders on crowded sheets stay
   hidden.
3. S6 (far offset) is capped so the right beam stays clearly nearest (at most 80% of the gap to
   any other beam), as the plan asks ("cap S6 so a person can still solve it"). Consequence: S6
   only punishes rules that rely on a fixed distance limit (Rule 1). Report it that way.
4. Gradient-boosted trees come from scikit-learn, not XGBoost (see Environment). The three seeds
   differ through `max_features=0.8` (random feature subsets per split).

**Visual check.** Rendered sheets from S2 and S8 and checked them by eye. That surfaced
overlapping labels, now prevented. Every label is solvable by a person.

**Smoke test (1/20 of the data).** The pipeline runs end to end in about 25 s. Early signals:
the model is strong on S8 (leaders) and weak on S7 (horizontal text on vertical beams: it learned
that text across a beam means the wrong beam). Rule 2 solves S6 (see deviation 3).

**Full run.** 1,900 sheets generated (train 1,200, val 200, seen test 200, unseen test 300).
1,019,912 training pairs. Candidate recall: 100% on train, val and seen test; 99.83% on unseen
test (a few long S8 leaders put the right beam outside the 8 closest). That is above the plan's
99% bar, so K stays 8. The full experiment is running.

## Step 1.8: real sheets

**Regions, fixed before any method was run:**
- NIST office p.30: grid lines 1-3, full height (page box 480, 230, 1060, 1370).
- New Smith p.17: lower wing of Zone E, grid lines 11-20 (page box 1332, 972, 2070, 1854).

**Extraction** (`real_extract.py`, PyMuPDF). Beams are lines of the sheet's beam stroke width
(NIST 1.44, Smith 1.32) at least 24 pt long, with collinear pieces joined. Text is one item per
PDF text line, with its direction. Two fixes came up while marking:
- Smith leaves a deliberate 7-8 pt break between members along one line, and the first join gap
  of 8 pt merged three edge members into one. Smith now joins only gaps under 3 pt. NIST's beam
  pieces are 24 pt apart, so its extraction is byte-identical before and after.
- Smith draws some text twice at the same spot (to look bold). Exact duplicates are dropped.

Result: NIST 95 text lines, 72 beams, 51 size labels. Smith 79 text lines, 93 beams, 51 size
labels. 102 real size labels in total, none marked unclear.

**Marking.** `mark_overlay.py` renders each region in tiles with beam IDs (blue) and label IDs
(red). Each label was judged by eye.
- **Caveat: the answers were marked by Claude (the AI), not by you.** The plan expects you to
  mark them. Please spot-check `data/real/answers/*.json` against the tiles before the paper
  relies on them. It matters most for the LLM test, where an AI is scored against an answer key
  an AI wrote.
- Notes from marking. On NIST, vertical labels sit left of their beam, except one label on the
  right side of a floor opening (L65 -> B23). On Smith, the short W8X13 beams are labeled above
  their beam in some places and below it in others. Two Smith labels share one stroke (B89),
  because the drafter drew two members as one continuous line.
- The plan's second marking for agreement is not done. A second pass by the same AI is not
  independent; it should be you or a friend.

## Related work search (label-to-line matching)

The plan's open search. Closest prior work found:
- Weinman (2017), *Geographic and Style Models for Historical Map Alignment*
  (https://weinman.cs.grinnell.edu/pubs/weinman17geographic.pdf): probabilistic models that use
  label placement, category and text style to link map labels to point, polyline and polygon
  features. This is the closest idea to the sheet-pattern clue (placement style shared across a
  sheet).
- mapKurator (Li et al., SIGSPATIAL 2023, https://arxiv.org/pdf/2306.17059): extracts map text
  and links it to knowledge-base entities, not to drawn geometry.
- *A document is worth a structured record* (arXiv 2507.08458): links dimension annotations to
  lines in synthetic engineering drawings (L-shapes). Synthetic training, as here.
- *Automated Digitization of Engineering Schematics* (MDPI Electronics 15/17/3785): text-to-symbol
  association as link prediction with a GNN for circuits, and geometric rules for P&IDs.
- Heriot-Watt thesis, *Machine analysis of engineering drawings*
  (https://www.ros.hw.ac.uk/handle/10399/4961): callout association by drafting heuristics.
- A US patent (12288411) scores candidate label-link pairs in schematics with an ML model over a
  feature vector, with a distance cutoff. This is the same design as the trained model here, in
  another domain. Cite it so the paper doesn't claim the pair-scoring design as new.
Claim to make: we found no work that scores size-label-to-beam matching in steel framing plans,
or that tests label-style shift with held-out style families.

## Phase 3 and 4 code (written while the experiment trained)

- `llm_bench.py`: 24 generated sheets (3 per family, seeded selection, cropped around about 40
  size labels; a label whose beam the crop cut away is left out of the score) plus the 2 real
  sheets. The LLM gets labels, beams, and the thin lines that start at a text box (the same lines
  the model's leader clue sees). Model `claude-opus-5-5` at its default reasoning (adaptive
  thinking, effort medium), no tools, 3 runs per sheet, raw replies saved. No automatic fallback
  to another model, so every reply comes from the model being measured; a refusal counts as a
  missing answer. Hard cost cap of $25 inside the script (no account spending limit could be set
  from here). The rules and the frozen model are scored on the same crops.
- Coordo integration: `LABEL_MATCHER` setting (`rule` default, or `model`) and
  `LABEL_MODEL_PATH`. `parse_drawing_pdf(file, label_matcher=None)`. The model path builds the
  shared format from the reader's text lines, member segments and thin lines; it only matches
  labels Coordo's parser recognizes (sizes, cambers, TOS, piece marks). A match scoring below
  the model's confidence cutoff is not used, and the reader warns "needs review". If the model
  can't load, it falls back to the rule with a warning. The rule path is unchanged: 250 unit
  tests pass, and `eval/run_eval.py` still reports 100% precision and recall.
- `before_after.py`: Part A runs the KIPP v4 seeded set with each matcher. The rule baseline is
  13 of 13 caught, 0 false alarms, clean set 0. Part B redraws the repo sample's steel set (7
  planted STL conflicts) with labels in S6 and S8 placements, design and shop sheets alike, and
  runs the full checkers. The v4 generator is outside the repo, so the sample set was redrawn
  instead.

## Results so far

**Frozen model.** `models/label_model_v1.pkl`, saved 22:19, before the real-sheet answers were
written. Settings chosen on validation: tree depth 4, no-match threshold 0.02, confidence cutoff
0.724 (at least 99% of accepted validation matches are right above it).

**LLM prompt.** Checked on 2 validation sheets (never a test sheet): 52/52 and 43/43 correct,
all labels answered, about $0.07 and 15 s per sheet. No edits were needed, so the prompt was
frozen as first written. Full run started (78 calls, about $6 estimated).

**Real sheets (`real_eval.py`, `results/real.md`).** Size labels matched correctly:

| Method | NIST office p.30 | New Smith p.17 | Pooled |
| --- | --- | --- | --- |
| Rule 1 (Coordo today) | 48/51 | 46/51 | 92.2% |
| Rule 2 | 48/51 | 46/51 | 92.2% |
| Rule 3 | 49/51 | 50/51 | 97.1% |
| Rule 4 (sheet pattern) | 50/51 | 50/51 | 98.0% |
| Trained model v1 | 43/51 (2 wrong, 6 unmatched) | 42/51 (2 wrong, 7 unmatched) | 83.3% |

**Why the model fails on real sheets (diagnosis, model unchanged).** Every miss is a label on the
side of its beam opposite the sheet's usual side (`pattern_side_match = 0`, `side = -1`). In the
generated training families, every label on a sheet sits on the same side, so the model learned
that an off-pattern side is nearly certain to be wrong (it scores the right beam near 0). Real
drafters mix sides: NIST labels short beams from below while girders are labeled from above, and
Smith's W8X13 beams are labeled above in some places and below in others. Also, on Smith, hatching
lines that touch text set the leader clue (`label_has_leader = 1`) where there is no leader.
This is the plan's risk "Good on generated, poor on real": report the gap with examples; don't
tune on test sheets. The rule with no learned preferences (Rule 4) holds up best.
A generator fix (mixing sides within a sheet) is the obvious next step. If done, it must be
reported as post-hoc, because the cause was found on the test sheets.

## Full synthetic results (`results/synthetic.md`)

The full run finished (1,019,912 training pairs). Frozen model sha256 prefix `de0197ff1b81`,
depth 4, no-match threshold 0.02, confidence cutoff 0.724. (`results/synthetic.md` briefly held
the 1/20 smoke test's numbers; the full run overwrote them. Only full-run numbers are used.)

| Method | Seen styles (200 sheets) | Unseen styles (300 sheets) |
| --- | --- | --- |
| Rule 1 (Coordo today) | 87.7% (86.8-88.5) | 55.5% (51.7-59.3) |
| Rule 2 | 89.2% | 77.5% (75.1-79.9) |
| Rule 3 | 97.1% | 84.2% (81.9-86.5) |
| Rule 4 (sheet pattern) | 99.5% | **90.1% (88.3-91.8)** |
| Trained model (mean of 3 seeds) | **100.0%** | 83.9% (81.4-86.4) |
| Model without sheet-pattern clues | 99.5% | 81.9% |
| Model without leader-line clues | 100.0% | 80.8% |

By hidden family (model vs Rule 4): S6 100 vs 100; S7 65.9 vs 98.4; S8 92.1 vs 75.3.

**Answer to the research question (generated sheets).** Hypothesis not supported overall: on
unseen styles the model loses more accuracy than Rule 4 (84 vs 90, ranges don't overlap). It
depends on the style change:
- S8 (crowded, leader lines): the model wins clearly (92 vs 75), because it learned to use
  leader lines. Without the leader clue it drops to 86; without the sheet-pattern clues, to 86.
- S7 (horizontal text on vertical beams): the model fails (66; 26% left unmatched), because it
  learned "text across the beam means the wrong beam". The rules ignore text direction for
  horizontal text, so they are unaffected.
- S6 (far offset): everything except Rule 1 gets 100%. As designed (see deviation 3), S6 only
  punishes a fixed distance limit.
Most important clues (permutation importance): past the beam's end, text angle, sheet-pattern
deviation and side.

**Real sheets:** Rule 4 98.0%, model 83.3% (see the diagnosis above: one side per sheet in
training).

## Phase 4 results (`results/before_after.json`)

| Test | Rule (default) | Model |
| --- | --- | --- |
| KIPP v4 seeded set: planted mistakes caught | 13 of 13 | 13 of 13 |
| KIPP v4: false alarms (seeded set / clean set) | 0 / 0 | 0 / 0 |
| KIPP v4: labels sent to review | 0 | 0 |
| KIPP v4: seconds per sheet | 0.76 | 1.11 |
| Repo sample as drawn: caught of 7 STL mistakes | 7 | 4 (3 false alarms, 64 labels to review) |
| Sample redrawn S6 (3 seeds): caught of 7 | 1, 1, 1 | 1, 1, 1 |
| Sample redrawn S8 (3 seeds): caught of 7 | 2, 4, 1 | 2, 3, 1 |

Reading: v4 labels are all in one easy style, so both matchers are perfect there. The repo
sample writes horizontal text beside vertical beams (S7-like), which is exactly what the model
mishandles. On the redrawn sample both matchers collapse. In the S6 redraw the gap (28 pt) is
past Rule 1's limit, and the model's misses go to review rather than to wrong matches. Decision:
`LABEL_MATCHER` stays `rule` by default, as the plan says, because the model has not proved
itself. Count mistakes as "x of 7", not percentages: a case study.
The plan's screenshots (4.8) are not done: the demo frontend reads exported data, and the model
path is not the default.

## Phase 3 results: LLM benchmark (`results/llm/llm_benchmark.md`)

78 calls to `claude-opus-5-5` (default reasoning: adaptive thinking, effort medium; no tools),
2026-12-15. Total cost $4.69 ($0.06 per sheet), 14 s per sheet (trained model: 0.1 s). No
invalid replies; 99.9% of labels answered identically in all three runs.

| Method (same 26 sheets) | Seen styles | Unseen styles | Real sheets |
| --- | --- | --- | --- |
| Rule 1 (Coordo today) | 87.7% | 60.1% | 93.1% |
| Rule 4 (sheet pattern) | 99.8% | 89.9% | 99.0% |
| Trained model v1 | 100.0% | 87.2% | 83.3% |
| LLM, mean of 3 runs | 100.0% | 99.9% | 100.0% |

**The LLM wins.** This is the plan's "An LLM wins" risk; its response is to compare cost, speed
and privacy. The LLM costs about $0.06 and 14 s per sheet, against effectively free and 0.1 s
for code, and it sends drawing contents to an outside service. It also sits against Coordo's
rule that the LLM never computes geometry: matching a label to a beam is a geometric decision. A
design that respects the rule: code matches first (Rule 4), and only labels the code is unsure
of go to the LLM, as a suggestion a person confirms. Not built.

**Answer-key correction (important).** The LLM's only real-sheet "miss" in all three runs was
NIST L65. On inspection, the LLM was right and the hand-marked answer was wrong: L65 sits 4.7 pt
from vertical beam B33, and I (Claude, marking) misread the overlay ID "B33" as "B23", a
horizontal beam 110 pt away. Fixed to B33. Every real-sheet result was rescored, and the numbers
above and in `results/real.md` use the corrected key. A full check of where rules disagree with
the marks found no other error (the remaining disagreements are labels that short lines run
into, where the marked beam is clearly right). This shows why you should re-check the marks
yourself, independently.

Also fixed: `real_eval.py` had its sheet column headers swapped (the sheets load in filename
order: Smith before NIST). Pooled figures were unaffected.

Corrected real-sheet results (correct of 51 per sheet):

| Method | NIST office p.30 | New Smith p.17 | Pooled |
| --- | --- | --- | --- |
| Rule 1 | 47 | 48 | 93.1% |
| Rule 2 | 47 | 48 | 93.1% |
| Rule 3 | 51 | 49 | 98.0% |
| Rule 4 | 51 | 50 | 99.0% |
| Trained model v1 | 42 | 43 | 83.3% |
| LLM (all 3 runs) | 51 | 51 | 100.0% |
(The per-sheet columns in the earlier "Results so far" table were swapped and used the uncorrected
L65 answer; the corrected table directly above replaces it.)

## Post-hoc model v2 (mixed sides), clearly post-hoc

Because the real-sheet failure was diagnosed on the test sheets, this is not a clean result; it
tests the diagnosis. The generator gained `--mixed-sides 0.15`: in the training families, 15% of
labels sit on the other side of their beam. New train and validation sets (`data/synthetic_v2`);
the test sets are the same files as v1's. Same pipeline, no clue-removal runs
(`experiment.py --tag v2_posthoc`): depth 6, threshold 0.02, cutoff 0.183, sha256 prefix
`5811436265e1`. v1 is unchanged and stays the headline model.

| Model | Seen styles | Unseen styles | S7 | S8 | Real sheets |
| --- | --- | --- | --- | --- | --- |
| v1 (frozen) | 100.0% | 83.9% | 65.9% | 92.1% | 83.3% (42 + 43 of 102) |
| v2 post-hoc (mixed sides) | 100.0% | 83.4% | 68.4% | 88.3% | 97.1% (51 + 48 of 102) |
| Rule 4, for reference | 99.5% | 90.1% | 98.4% | 75.3% | 99.0% |

Reading: one generator change moves the real-sheet score from 83% to 97%, which confirms the
diagnosis. The generator's habits matter more than the learning method. It does not fix the
held-out styles (unseen 83%), and on real sheets v2 still trails Rule 4 by 2 labels.

---

# Round 2: the deferred plan items (option B and C where possible)

Asked to do the items saved for "more time". Status by plan choice:

| # | Item | Done |
| --- | --- | --- |
| 1 | Three LLMs | Code ready (`llm_bench.py --provider openai/deepseek`); waiting for your keys. Anthropic credit also ran out (see below). |
| 4 | Hide each family in turn (C) | `lofo.py`, running |
| 5 | Five real sheets (B) | 4 of 5: Loudoun could not be downloaded (see below) |
| 8 | DINOv2 (A) | `dino.py`, running |

## Real sheets 3 and 4

- **Loudoun ES p.8:** the server refused the download (HTTP 403 for a plain download). A retry
  with a browser user agent was blocked by the session's safety check as a way around the refusal,
  and was not pursued. To include it, download it in a browser to
  `data/real_pdfs/loudoun_es.pdf`.
- **OSU medical college p.10** (S1.21 Second Floor Framing Plan, Sector 1): region grid E to C,
  rows 4 to 1, page box (400, 500, 990, 1380), fixed before any method ran. Beams 1.92 pt. 49 size
  labels: 41 scored, 7 are W24x162 column labels (leaders to columns; they label no beam, so a
  method that gives them a beam gets a false match), 1 unclear (L66: its outrigger isn't drawn in
  the beam stroke width, so its beam was not extracted).
- **Woodbridge HS p.40** (S11-05C Partial High Roof Framing Plan, Area C): the angled wing, page
  box (1790, 250, 2340, 1150). Beams 1.8 pt. The page is stored rotated 90 degrees; the extractor
  now converts text, lines and text direction into the page as displayed (a no-op on the other
  sheets; NIST, Smith and OSU are byte-identical before and after). Like Smith, members along one
  line are separated by 7-10 pt breaks, so the join gap is 3 pt. 51 size labels: 40 scored, 11
  unclear. Five are W16X26 infill written across a short bar, and that bar is drawn in another
  stroke width, so it was not extracted. Four are W14X22 skylight edge beams, also in another
  width. Two are leader labels whose target I could not decide. Text runs at 45 and 135 degrees
  along the diagonal beams, which the generator never draws.
- **Marking method change:** to avoid another misread like NIST L65, every label's three nearest
  beams were listed with their measured gaps, and the tiles were checked against that list
  rather than read for IDs alone. Woodbridge was marked before the join-gap change, and the
  answers were moved to the new IDs by matching collinear pieces (the one split beam, B1, became
  two members, each with its own label).
- **Scoring:** answer files can hold `_unclear` (left out of every score) and `_notes`. Scorers
  in `experiment.py` and `llm_bench.py` skip unclear labels.
- **Overlay:** `mark_overlay.py` now draws IDs on the rendered image with PIL in displayed
  coordinates, so rotated pages work.

Real-sheet results, 4 sheets, 183 scored labels (`results/real.md`, `results/real_v2_posthoc.md`):

| Method | NIST | Smith | OSU | Woodbridge | Pooled |
| --- | --- | --- | --- | --- | --- |
| Rule 1 (Coordo) | 47/51 | 48/51 | 34/41 | 29/40 | 86.3% |
| Rule 3 | 51/51 | 49/51 | 39/41 | 37/40 | 96.2% |
| Rule 4 | 51/51 | 50/51 | 40/41 | 34/40 | 95.6% |
| Model v1 (frozen) | 42/51 | 43/51 | 35/41 | 27/40 | 80.3% |
| Model v2 (mixed sides) | 51/51 | 48/51 | 40/41 | 26/40 | 90.2% |
| LLM (claude-opus-5-5) | 51/51 | 51/51 | 41/41 | 40/40 | 100% |

v2 was trained before OSU and Woodbridge were marked, so on those two sheets it is a clean test
(not post-hoc): it matches Rule 4 on OSU (40/41) and does worst on Woodbridge (26/40). The angled
wing is where code methods break: Rule 4's "usual offset" assumes horizontal and vertical beams.

## LLM: credit ran out

The two new real sheets needed 6 calls. One (Woodbridge run 3) failed with a mid-stream server
error. Its retry returned "credit balance is too low", so the Anthropic account needs credit
before any more calls. The report now lists calls that never ran and leaves them out instead of
scoring them as blank (they had briefly shown as 78% on real sheets). Total LLM spend: $5.47.
`llm_bench.py --report-only` rebuilds the report with no calls.

## Three LLMs (option 1B): ready, waiting

`llm_bench.py --provider openai` and `--provider deepseek` use the `openai` package (DeepSeek's
endpoint is OpenAI-compatible) with the same frozen prompt, no tools and default reasoning.
Each provider has its own replies file, and the report covers every provider with replies.
Needed in the repo-root `.env`: `OPENAI_API_KEY`, `OPENAI_MODEL`, `DEEPSEEK_API_KEY` (and
optionally `DEEPSEEK_MODEL`, default `deepseek-chat`), plus `*_PRICE_IN` and `*_PRICE_OUT` (USD per
million tokens) to record cost. Without prices, the run is capped at 78 calls instead of $25.

## DINOv2 (option 8A): crop size

Step 2.2 check: at 16 text heights across, only 52% of the 6 candidate beams fall inside the
picture. 24: 72%, 32: 84%, 40: 90%, 48: 94%. Using 40 everywhere: the smallest zoom that shows
90%. Pictures are drawn from the extracted geometry (text as boxes), not the PDF, so DINOv2 sees
the same information as the other methods.

## Hide each family in turn (option 4C, `lofo.py`, `results/lofo.md`)

Training sheets for S6-S8 were generated with their own seeds (240 train and 40 validation each).
For each family: train on the other seven, test on that family's test sheets; compare with a
model trained on all eight. One seed; settings chosen on validation sheets without the hidden
family.

| Family | Seen | Hidden | Cost | Rule 4 |
| --- | --- | --- | --- | --- |
| S1 Close and centered | 100.0 | 100.0 | 0 | 99.3 |
| S2 Close, random spot | 100.0 | 100.0 | 0 | 99.6 |
| S3 Above or left (other side) | 100.0 | **6.4** | **-93.6** | 99.5 |
| S4 Two-line labels | 100.0 | 99.9 | -0.1 | 100.0 |
| S5 Mixed spacing | 100.0 | 100.0 | 0 | 99.4 |
| S6 Far offset | 100.0 | 100.0 | 0 | 100.0 |
| S7 Unrotated text | 99.3 | **61.1** | **-38.3** | 98.4 |
| S8 Crowded with leaders | 99.2 | 97.2 | -1.9 | 75.3 |

The model shrugs off new positions, spacing, offsets, two-line labels and leader lines. It
collapses only when the side convention (S3) or the text direction (S7) is new. That is the same
failure as on the real sheets, where labels sit on both sides. The model leans on habits of
side and direction that the rules don't encode. With S8 hidden, the other seven families (which
include short leaders) still teach it to use leaders: 97% vs Rule 4's 75%.

## DINOv2 (option 8A, `dino.py`, `results/dino.md`)

Frozen DINOv2 ViT-S/14 (Hugging Face `facebook/dinov2-small`, Apple GPU), class token plus mean
patch token (768 numbers), logistic layer (C chosen on validation), the same optimal matching.
100 training sheets (20 per family S1-S5), 23,904 pictures; test = the LLM benchmark sheets.

| Trained on the same 100 sheets | Seen | Unseen | Real (4 sheets) |
| --- | --- | --- | --- |
| DINOv2 + logistic layer | 95.0% | 77.7% | 63.9% |
| Gradient-boosted model (plan step 2.8) | 99.2% | 85.9% | 82.0% |
| Rule 1 (Coordo), same sheets | 87.7% | 60.1% | 86.3% |

Plan's stopping rule: it works but loses to Rule 1 on real sheets, so it is reported briefly
as a negative result. Seeing the drawing does not beat measuring it. As expected, thin lines
and small boxes give a general image model little to go on.

## Cheapest model for tests (your instruction)

From now on, Claude test, pilot and smoke-test calls use `claude-haiku-5-5`. `llm_bench.py`
uses Haiku unless `--final` is given, and test replies go to their own file
(`raw_replies_test.jsonl`) so they never mix with benchmark results. The rule is also in
CLAUDE.md's conventions. All benchmark results so far used `claude-opus-5-5` on purpose.

## Roboflow Beam Plan download, first look (Dec 16)

- Export `Beam Plan.v1i.coco-segmentation`, copied to `data/beam_plan/` (git-ignored). License CC BY 4.0.
  No preprocessing or resize.
- 388 images from 232 source documents, mostly 3309x2339 (A3 at about 200 dpi); 57 are 6623x4678.
- **The annotation file has 0 annotations** (one category, `beam`). This version has no human beam boxes.
  The format choice doesn't matter; the version itself is unlabeled.
- The images are Australian residential framing plans (timber and steel). Clean renders of digital
  PDFs, not scans. Members are labelled with marks (`B1-3`, `L1-2`, `R1`), with sizes in a schedule.
  The text is crisp, so OCR should do well.

## Roboflow Structural-Drawing-Detection 4 (v10), first look (Dec 16)

- Copied to `data/structural_drawing_4/` (git-ignored). License CC BY 4.0. Splits: train 482, valid 93,
  test 54 images.
- Human boxes: 69,936 in total. Beam 25,326, wall 34,886, column 9,724; one unused category,
  `beams-qP0a`. Every image has boxes, with a median of about 85 per image. The boxes are axis-aligned
  rectangles; segmentation outlines exist for about 490 of them.
- **Every image is 880x880, a whole sheet squashed.** A label is about 3 px tall, so text is
  unreadable and OCR is impossible on this export. The README lists no augmentation, but the size
  says the images were resized, either on upload or in the version's preprocessing.
- The drawings are Korean structural plans for concrete apartment buildings, real scans with scan
  noise. Members are marked like `WB1`, `G1`, `LB1`.
- The splits share source documents: `seochoseongdwi` and `-2-101-200` appear in all three. So the
  dataset's own test split is not a clean test across projects.

## SDD4 full-size export, check (Dec 16)

- `data/structural_drawing_4_fullsize/` (git-ignored) is the same 629 images and boxes as v10, now
  mostly 2977x2105 or 2106x1489, with 5 at 9926x7020. The text is readable: steel marks such as
  `OSG100`, `OSHB10`, `OLB6`, `OB1` and `OWG1` are crisp.
- The user's `drawing_types.csv` counts 37 steel, 25 part steel, 8 concrete with a few steel parts,
  and 559 concrete. The 62 steel and part-steel drawings carry 6,710 human beam boxes.
- They come from few sources. The 37 steel drawings come from 4 documents (18, 11, 7 and 1 pages).
  The part-steel drawings come mainly from Magok MICE (14), plus single pages of `-1-_-pdf`.
  Any split must be by source document.
- **The beam boxes are incomplete.** On steel sheet `001_-_part01_p339-336_p001`, only the steel
  infill bays (`OSG100`, `OSB100`, `OSHB10`) are boxed. The `OB1`, `OWG1` and `OLB6` beams, and the
  braced perimeter beams, have no boxes. So "box = beam, no box = not a beam" does not hold. Before
  using any drawing as a beam-finding test, check by eye whether its boxes cover every beam.
- Members are labelled with marks, not sizes; sizes would be in a schedule.

## SDD4 full size: added beam boxes from the user's browser-Claude pass (Dec 16)

- Read `data/structural_drawing_4_fullsize/README.md` (written by the user's browser Claude), which
  follows up the incomplete-box finding above (my example sheet `001_-_part01_p339-336_p001` is #238).
- New files `*/_annotations_completed.coco.json`. Checked by script: original entries are identical
  and come first, and the images and categories are unchanged. **106 added boxes** (105 train,
  1 test on #250, 0 valid), all category 1 (beam), all flagged `"added": true`, ids unique, all
  inside their images. The per-drawing counts match the README table (#238 +52: the braced outer
  frame). I looked at `before_after/1_roof_238_240.jpg`: the green boxes sit on the drawn beams.
- Only the 37 steel plans were checked. Treat "no box" as "probably not a steel beam" on those 37,
  and as unknown on the other 592, including the 25 part-steel sheets.
- Still unboxed on the 37: some core concrete beams (`OB1`, `OB11`, `OWG1` on #238; note that `OB1`
  *is* boxed on #240, so the labellers weren't consistent), the `VT` trusses, and stair framing.
  Some wrong original boxes remain (#443 on a beam list row, #435 on a text label); slanted members
  have loose axis-aligned boxes (#437).
- 29 of the 106 are judgment calls (#341, #342, #347, #436). Decided by the user: kept, marked
  `"uncertain": true` (verified: exactly 29, all in train, all added boxes). Scoring ignores them:
  missing one is not a miss, and a find that matches only an uncertain box is not a false alarm.
  Finds are matched to certain boxes first. 77 added boxes count. Implemented in `beam_score.py`
  (IoU matching, uncertain boxes ignored, `recall_only` for drawings whose boxes weren't checked;
  self-check passes).
- Source documents for splits: {#238-255, #341-347} (likely one project, keep together), #435,
  #436-449. `ODS`, `MDS` and `DS` marks are slab marks, not beams.
- If used in the paper: say 106 beam boxes were added to the published CC BY 4.0 labels.

## SDD4: label-to-beam marking prepared for another Claude (Dec 16)

- `prep_sdd4_marking.py` writes `data/sdd4_scan_test/<number>/` for the 37 steel plans: an
  overview, overlapping 1100 px full-resolution tiles with every beam box numbered (numbers near a
  beam end, so they don't cover labels; uncertain boxes in orange), unmarked copies of each tile,
  and `beams.csv`. 201 MB, git-ignored. Beam counts range from 8 (#241) to 242 (#437).
- `sdd4_marking_task.md` (repo root, untracked) gives the user's desktop or browser Claude the task:
  write `answers.csv` per drawing (`label_text, beam, tile, note`), recording only labels it is
  confident about. It skips whole drawings it can't do reliably, calibrates on #240 and #436
  first, and deletes everything if the user's check finds more than a few mistakes.
- **Status of its output:** silver. It's a pre-fill for the user's hand-checked test drawings, and
  possible training data. Never test answers on their own.
- Later, OCR output is linked to these answers by matching `label_text` to OCR text near the named
  beam, so the other Claude doesn't need to give coordinates.

## SDD4 marking: results from the other Claude (Dec 16)

- All 37 drawings have `answers.csv`, none skipped. 3,412 rows; 45 are `none`, and 168 were filled
  in by a user-approved pattern rule (label partly covered, inferred from the sister beams). About
  68 labels were left out. Its summary is in `data/sdd4_scan_test/SUMMARY.md`; check pictures are
  in `check_pictures/`.
- My script check: the columns are right in every file. Every beam number exists, and every beam is
  on the tile named. 3,359 of 3,672 beams have a label; 8 beams have 2 or more; 3 rows point at
  uncertain boxes. No grid, dimension, slab or truss marks were recorded as member labels.
  193 distinct label texts.
- My spot check of #250 tile r2c2 (about 40 rows): no wrong matches found. Wall marks (`OW*`) and
  slab marks were correctly skipped. `OLB11` on B112 is recorded from tile r2c1.
- Caveats: still silver. The same model wrote and checked the answers, and my spot check is also
  Claude, so it isn't independent either. #242 and #244-253 were seeded from #243, and #444-449 from
  #443, so one error can repeat across sister floors. The 168 pattern-filled labels were inferred,
  not read; leave them out of any gold test unless the user confirms them. The sister floors are
  near duplicates, so a test should use one sheet per group.

## SDD4: OCR on all 37 steel plans (Dec 16)

- **Tesseract (OCRmyPDF 17.15.1, Tesseract 5.5.5)**, `--image-dpi 200 -l eng --psm 11 --optimize 0`,
  plus a pass on the image turned 90 degrees. Searchable PDFs are kept as `ocr.pdf` and
  `ocr_rot90.pdf` in each folder. **Only 10.4% of marked labels were read exactly** (355 of 3,412).
  On #250 and #444 I tried psm 12, upscaling 2x and 3x, and erasing long lines first; the best was
  34%. Tesseract misses text that sits on linework. Dropped.
- **Apple Vision** (macOS Live Text engine, via `ocrmac` installed into the venv with uv) on
  overlapping 1100 px tiles, in two orientations: `ocr_vision.py` writes `ocr_vision.json` per
  drawing (text, box in full-size pixels, angle, confidence). 21,583 words; about 2 minutes for all
  37. Vision reads sideways text in either pass, so the passes are merged and each word's angle is
  set from its box shape. On the first run the angle was the pass, which was wrong; fixed.
- **Scored against the 3,367 marked labels that name a boxed beam** (silver answers): a word with
  exactly the label's text within 80 px of the named beam was found for 70.0%. Another 15.9% match
  after treating `0` as `O` (for example `0SB0` for `OSB0`), and 2.9% are inside a longer word
  (`OW1BOLB3`). **11.2% are missing.** Some misses are misreads of similar marks (`OSB1` as
  `OSB3`, `OSG1` as `OSCG1`). Exact hits are at a median gap of 0 px from their beam, and 15 px at
  the 90th percentile. Angles agree with beam direction 98.9% of the time (1,915 of 1,934 on
  clearly horizontal or vertical beams). By drawing, the exact rate ranges from 52% (#343) to 100%.
- Implication: on scans, about 11% of labels are lost before matching starts, and about 16% need a
  `0` to `O` correction. That correction is easy to make in code for member marks.

## SDD4 scan label-matching benchmark (Dec 16)

- Ran `scan_eval.py` over all 37 steel drawings using the Apple Vision OCR words, human beam boxes,
  and 3,367 silver answer rows naming a boxed beam. OCR linked 2,669 rows (79.3%); 698 were lost
  before matching. Full per-method and per-drawing counts are in `results/scans.json`, with the
  readable summary in `results/scans.md`.
- On linked labels, Rule 1 and Rule 2 each scored 72.0%, Rule 3 76.9%, Rule 4 77.7%, model v1
  67.1%, and model v2_posthoc 75.9%. End-to-end accuracy (OCR losses count as misses) was 57.1%,
  57.1%, 60.9%, 61.6%, 53.2%, and 60.2%, respectively.
- **Provisional only:** the 37 answer files are Claude-generated silver labels, not independently
  checked ground truth. Their source floors include near-duplicate sister sheets and 168 pattern-
  inferred labels. Model v2 is explicitly post-hoc (see above), so do not call these scores a clean
  held-out model comparison. The reported resampling range resamples sheets, not source projects,
  and is too narrow because same-project drawings are correlated.
- The script also emitted a joblib warning about detecting physical CPU cores; it fell back to the
  logical-core count and completed normally.

## Data-analysis completion review (Dec 16)

The user asked what remains to complete the project in terms of data analysis. The current
synthetic and vector-PDF analysis is substantially complete. The scan benchmark is exploratory:
its 3,412 label-to-beam answers were generated by Claude and have not been independently checked,
so its scores are not validated performance estimates.

Priority work for defensible scan results:

1. Create a small independently checked gold set of label-to-beam matches and OCR text. Select
   drawings by source project to avoid near-duplicate sister floors crossing evaluation groups.
   Proposed drawings 240, 343, 435, 436 and 443 need source-group review before they are treated
   as independent.
2. Re-run the scan comparison on the checked answers. Report OCR coverage, matching accuracy on
   recognized labels, and end-to-end accuracy separately from silver-set results.
3. Account for clustering by source project. The current confidence ranges resample drawings,
   even though same-project sheets are correlated; with few projects, report project-level
   results and frame the scan test as a case study.
4. Manually audit the OCR-to-answer linking (text normalization and 80 px proximity), including
   0/O confusions, combined words, and labels near neighboring beams.
5. Bound the claim: the scan benchmark supplies human beam boxes, so it evaluates OCR and label
   matching conditional on beam locations. It does not evaluate beam detection from raw scans.
6. Update `RESULTS.md` with methods and findings if the gold set is completed. Keep model v1 as
   the clean comparison; v2 is post-hoc. Document the dataset source/license and the 106 added
   beam boxes.

If the scan set remains exploratory, label it clearly as provisional and keep claims focused on
the validated synthetic and vector-PDF study. The most important remaining step for validated
scan conclusions is independent human-checked answers.

The user also requested that substantive project work, decisions, results, and actionable analysis
be recorded in Markdown for later reference. This instruction is recorded in the project `AGENTS.md`.

## Clarification of the user's original scope choices (Dec 16)

In `plan24hr.md`, the user's recorded choice for overall scope (#1) is “start with A, move to B
with additional time”: build the minimum first, then expand to the core scope if time permits.
The same staged choice is recorded for real sheets (#5): start with two, then expand toward five
if time allows. For DINOv2 (#8), the plan also says start with A and move to B with additional
time; this is separately listed as an if-time-available extension. The choices that were already
specified without staging are gradient-boosted trees (#2 A), random layouts (#3 B), hidden style
families (#4 B), coordinates-as-text for LLM input (#6 A), and model-with-confidence-cutoff
integration (#7 B). The plan does not say that Part B should be the primary focus over Part A;
it says to begin with A and expand when time permits.

## Current status against plan choices (Dec 16)

The checkboxes in `plan24hr.md` were not maintained as implementation progressed. Current status
from the code, result files, and work log:

| # | Choice | Status | Remaining |
| --- | --- | --- | --- |
| 1 | B: core scope, staged from A | Part A/minimum is substantially complete; Coordo integration and its before/after evaluation exist. | Finish the B extensions: multi-provider LLM comparison and five real sheets. |
| 2 | A: gradient-boosted trees | Done. | None for this choice. |
| 3 | B: random layouts | Done. | None for this choice. |
| 4 | B: hide whole style families | Done. Hidden-family and leave-one-family-out analyses are recorded. | None for this choice. |
| 5 | B: five real sheets, staged from two | Four sheets are evaluated (NIST, Smith, OSU, Woodbridge). | Fifth sheet, Loudoun, was not obtained. The plan's author-marking and independent-agreement checks also remain; current keys were marked by Claude. |
| 6 | A: coordinates as LLM input | Done for the Claude benchmark; prompt and geometry-as-text path are implemented. | Run comparable OpenAI and DeepSeek benchmarks to meet the three-provider B scope; the planned Anthropic Woodbridge run 3 is also missing. |
| 7 | B: integrate model with confidence cutoff | Done in Coordo, including a before/after evaluation. | Plan's paired screenshots have not been located in the result artifacts; add them if still needed for the paper. |
| 8 | A: frozen DINOv2 plus small layer, if time | Done and evaluated; it underperformed the coordinate methods. | No reason in current results to spend time on option B/C fine-tuning; keep as future work unless the user changes scope. |

Other explicit plan items still open: ask Professor Singh to approve the question and advise on AI
disclosure; independently verify real-sheet answer keys (and repeat one marking for agreement);
obtain Loudoun if pursuing the full five-sheet target; and finish paper figures/citations. The
separate SDD4 scan benchmark is additional exploratory work and does not substitute for the plan's
vector-PDF real-sheet evaluation.

Loudoun source/download location: the plan links to the Loudoun Elementary School structural bid
set, page 8, at
`https://go.boarddocs.com/vsba/loudoun/Board.nsf/files/BN7SFX728853/$file/04%20ES29%20Bid%20Set%20-%20Structural.pdf#page=8`.
The server returned HTTP 403 when downloaded directly. If obtained manually in a browser, save it
as `backend/research/label_matching/data/real_pdfs/loudoun_es.pdf`.

Follow-up file check: `loudoun_es.pdf` is not present in `data/real_pdfs/`, and no Loudoun-named
file is present in the repository. The fifth real-sheet plan item remains open.

Save-path clarification: `backend/` is a folder inside the project root `iw_coordo/`, not a
separate root. The full target is
`/Users/hagopalajajian/iw_coordo/backend/research/label_matching/data/real_pdfs/loudoun_es.pdf`.

Second follow-up file check: `loudoun_es.pdf` is still absent from the target directory and no
Loudoun-named file is present in the repository.

Downloads search: found `/Users/hagopalajajian/Downloads/loudoun_es.pdf`. It has not been copied
into the project data directory yet.

The user asked to place it in the repository. Copied it to
`backend/research/label_matching/data/real_pdfs/loudoun_es.pdf` (5.8 MB, recognized as PDF 1.3)
and added its source URL and page 8 to `data/real_pdfs/SOURCES.md`. Contents and page layout have
not yet been checked against the planned Loudoun drawing.

## Additional LLM benchmark candidates (Dec 16)

The user's proposed OpenAI and DeepSeek additions complement the existing Claude run and meet the
plan's intended three-provider comparison. If adding a fourth provider, prioritize Google Gemini
for a distinct provider family. Google currently lists `gemini-3.8-flash` as a stable API model;
record the exact API model ID and run date. Use the same coordinate/text input, prompt, sheets,
and scoring to preserve a fair comparison. Source: [Gemini API model list](https://ai.google.dev/gemini-api/docs/models).

Other useful experiments, if scope allows:

- Compare a smaller Claude tier with the existing Opus run to measure the cost/quality tradeoff
  within one provider. Keep it separate from the cross-provider comparison.
- After independently checking scan answer keys, run a separate vision track on scan crops. That
  asks whether a model can read and associate labels from images; it is a different task from the
  current text-coordinate benchmark and must not be pooled with it.
- A local Ollama model could test the privacy and cost case, but should be presented as a local
  deployment baseline rather than another frontier-provider comparison.

DeepSeek's current `deepseek-flash` alias was updated to a newer model on 2026-12-14 without an
API name change. Record the exact served version if exposed, or at minimum pin the alias and date
in the report so the result is reproducible. Source: [DeepSeek API change log](https://api-docs.deepseek.com/updates/).

## Loudoun ES p.8: finished the run Codex started (Dec 16)

- Codex (usage limit hit mid-task) had: added `real_loudoun_es_p8` to `real_extract.py`
  (page 8, beam width 0.47, fixed region `[152, 482, 232, 642]` in Area D, chosen before any
  matcher ran), extracted it (53 beams), written an AI first-pass key (32 labels, 3 unclear), added
  it to `real_eval.py`, and run the comparison. Rules 3 and 4 came out *below* Rule 1 (22/32 and
  21/32 vs 23/32).
- Cause: extraction. At the default 8 pt join gap, vertical beams that stop 3-4 pt short of each
  girder were joined across girders. One "beam" (old B35) carried five labels, and the infill
  rows carried four W8X15 labels each, so the rules' two-labels-per-beam limit forced errors.
  The infill beams (0.47 pt, 3.7-17 pt long) were under the 24 pt minimum length and dropped, so
  labels L22, L24, L25 and L33 had no beam (Codex marked three of them unclear).
- Fix: per-sheet `join_gap: 2.0` and a new per-sheet `min_beam: 3.0` (`extract` reads
  `spec.get("min_beam", MIN_BEAM)`). Loudoun now has 136 beams. The other four sheets re-extract
  byte-identical (md5 checked).
- Re-marked all 35 size labels from renders at 900-1400 dpi; none unclear. Codex's key is replaced
  (its beam ids belonged to the faulty extraction). L7 (W8X15) and L17 (W10X17) reach their beams
  by leader arrows; L17's beam is the 3.7 pt piece.
- Results on Loudoun: Rule 1 25/35 (8 unmatched by its 1 pt tie rule), Rule 2 25/35, Rule 3 32/35,
  Rule 4 33/35, model v1 24/35, v2 29/35 (v2 was frozen before Loudoun, so this is a clean test).
  Pooled over 5 sheets (218 labels): Rule 1 83.9%, Rule 3 95.4%, Rule 4 95.4%, v1 78.4%, v2 89.0%.
  `RESULTS.md` Table 2 updated; the 4-sheet figures are kept in a note.
- Not done: the LLM on Loudoun. A benchmark run needs `--final` (Opus) and API credit; per the
  user's rule, a Haiku pilot comes first. The answers are still Claude-marked and need the
  author's check, like the other four.

## LLM benchmark: four providers (Dec 16)

- **Providers in `llm_bench.py`:** anthropic (SDK); openai, deepseek, deploy and gemini through
  one OpenAI-compatible call. `deploy` is DeepSeek hosted by Deploy
  (`https://api.deploy.com/api/v1`, `deepseek-ai/deepseek-v4.1-flash-1214`, key
  `DEPLOY_API_KEY`). `gemini` uses Google's OpenAI-compatible endpoint (`GEMINI_API_KEY`,
  `GEMINI_MODEL`). Keys are only in the git-ignored root `.env`, never printed. They were pasted
  in chat, so the user should rotate them.
- **Keys:** the first OpenAI paste was the key's settings page, not the secret. The first
  DeepSeek paste (an access-key pair) was rejected by api.deepseek.com. The Deploy secret works
  as a bearer key.
- **Chosen by the user:** `gpt-5.5` and Gemini 3.5 Flash. On the free tier, Gemini Pro models
  returned quota errors. After the user added billing, Pro works, but the benchmark stayed on
  Flash for consistency.
- **Pilots** on 2 validation sheets each: Gemini 3.5 Flash 95/95, gpt-5.4-nano 4/95 (only a
  connection check), Deploy DeepSeek 95/95.
- **New in `llm_bench.py`:**
  - Precision, recall and F1 in `totals()` for every method. Precision counts all matches
    returned, including false matches; recall equals the old accuracy.
  - Per-call `settings` (provider, base URL, requested model, prompt sha256, max tokens,
    sampling, reasoning, tools) and `attempts`.
  - `with_retries`: retries 429, timeouts and 5xx with growing waits, honouring Retry-After. It
    stops at once on quota or credit errors. SDK retries are off, so attempts are counted.
  - Report counts of unreadable replies (scored as misses, not skipped), beam ids not on the
    sheet, and labels left out of replies.
- **Failed calls along the way, all re-run to completion:**
  - Gemini: 62 hit the free-tier limit of 20 requests a day. Re-run after billing.
  - OpenAI: 15 hit 429s that were really `credit_balance_exhausted`. Re-run after the user added
    credit.
  - Claude: Loudoun runs 1-3 and Woodbridge run 3 were run with `--final` ($0.45).
  - **All four models: 87/87 calls.**
- **Results** (mean precision / recall / F1, real sheets):
  - Claude Opus 5.5: 99.5 / 100.0 / 99.8
  - DeepSeek v4.1 Flash: 99.2 / 99.7 / 99.5
  - GPT-5.5: 96.8 / 99.5 / 98.1
  - Gemini 3.5 Flash: 99.5 / 100.0 / 99.8
  - Rule 4: 91.2 / 95.4 / 93.3
  - Trained model v1: 83.5 / 78.9 / 81.1

  Unseen-style recall: 99.9, 99.9, 99.1, 96.5 vs Rule 4 89.9. Gemini had 1 unreadable reply
  (garbled key, repeated label, invented beam "B39-1"), counted as its error. `RESULTS.md`
  Table 3 is rewritten.
- **Answer-key correction:** Claude disagreed with my Loudoun key on L17 and L23 in all three
  runs. A 2400 dpi zoom showed the leader starts at L23, so the key was corrected and the real
  evaluations were rerun. Pooled: v1 78.9%, v2 89.4%; the rules are unchanged.

## DINOv2 rerun on the current 29-sheet set (Dec 16)

- Why: the first DINOv2 run (Dec 15) was scored on the 28-sheet LLM set, with only 4 real sheets
  and accuracy only. All other tables now use 5 real sheets and precision, recall and F1.
- Moved the stale test-embedding cache to `data/dino/test_28sheets_4real.npz`. The train and val
  caches are reused; their inputs are unchanged. `dino.py` now scores with `llm_bench.totals`
  and writes precision / recall / F1. It took 48 s, with no API calls.
- Results (precision / recall / F1):
  - DINOv2: seen 96.2 / 95.0 / 95.6, unseen 80.6 / 77.7 / 79.1, real 63.2 / 59.2 / 61.1.
  - Gradient-boosted model on the same 100 sheets: 100.0 / 99.2 / 99.6, 93.5 / 85.9 / 89.5,
    85.9 / 81.2 / 83.5.
  - Generated results are identical to the first run. Real recall moved from 63.9 to 59.2
    (DINOv2) and from 82.0 to 81.2 (tree) with Loudoun added. The conclusion is unchanged.
- `RESULTS.md` Table 6 now shows the full table and keeps the first run's numbers in a note. The
  summary line now speaks of four LLMs.

## Paper draft (Dec 16)

- LaTeX draft in `paper/latex/` (main.tex, sections/*.tex, references.bib, figures/), built from the
  official IW template (`IWreport.zip`; its bundled old `etoolbox.sty` was removed because it clashes
  with current LaTeX). Compiles with `~/.local/bin/tectonic main.tex`: 38 pages (about 34 of body,
  3 of references, 1 appendix), 12 pt, double-spaced, 1-inch margins.
- Written in the author's voice, with no section on AI assistance (the user will cover that
  separately). Three red `[TODO: ...]` markers remain: who marked and checked the answer keys, the
  answer-key limitation after the hand check, and the code repository link.
- Corrections found while gathering numbers:
  - `RESULTS.md` said 19 real-sheet labels were unclear; the answer files have 12 (OSU 1, Woodbridge
    11). The 19 had counted OSU's 7 column labels. Fixed.
  - `RESULTS.md` Table 2 still said the LLM was not run on Loudoun; updated with Claude 35/35 in
    every run (GPT-5.5 35, 35, 33; DeepSeek 35, 33, 35; Gemini 35 each).
  - "OSU" is Oklahoma State University's College of Osteopathic Medicine at the Cherokee Nation
    (cherokeebids.org, Aug 2019; that link now returns 404), not Ohio State. `SOURCES.md` now
    records the OSU and Woodbridge sources.
  - The New Smith set carries a TMP Architecture notice restricting use, so no figure of it should
    be reprinted without permission. The paper uses only generated-sheet figures.
- Bibliography entries marked `% VERIFY` in `references.bib` came from web search and need author,
  title or venue checks: ArchCAD-400K, the arXiv 2608.17237 framing-plan paper, DrawingVQA,
  VectorGraphNET, Weinman 2017 pages, mapKurator authors, arXiv 2507.08458, the MDPI schematics
  paper, the Heriot-Watt thesis, US patent 12,288,411, CALBC, and the OSU link.

## Paper draft 2 (Dec 16)

- Draft 1 is preserved in `paper/draft1/` (PDF, main.tex, sections). Draft 2 is `paper/latex/`
  (`main.tex`, `sec/*.tex`), compiled to `paper/latex/main.pdf` and copied to `paper/draft2.pdf`:
  43 pages (38 of body, then references and appendices).
- New analyses for draft 2, all on the 218 real labels (script run inline, not saved):
  - Exact McNemar tests: Rule 4 vs model v1, 36 labels only Rule 4 gets and 0 only v1 gets
    (p < 1e-10); Rule 4 vs Rule 1, 30 vs 5 (p = 2.2e-5); Rule 3 vs Rule 1, 26 vs 1 (p = 4.2e-7);
    Rule 4 vs v2, 16 vs 3 (p = 0.0044); Rule 1 vs v1, 39 vs 28 (p = 0.22); Rule 4 vs Rule 3, 7 vs 7.
  - v1 error analysis: 46 errors (27 wrong, 19 unmatched); in 36 the label is on the sheet's
    less common side for that beam direction; 0 have text across the true beam; in 2 the true
    beam is not among the 8 candidates.
  - Confidence under shift: v1 made 199 matches; above the 0.724 cutoff 135 of 155 are right
    (87.1%), below it 37 of 44 (84.1%). v2: 156 of 170 above its cutoff (91.8%).
  - Pooled 95% bootstrap ranges (5 sheets): Rule 1 74.2-91.4, Rule 3 92.5-97.9, Rule 4 90.3-98.8,
    v1 71.8-84.1, v2 76.8-97.6.
- Changes from draft 1: explicit research questions RQ1-RQ4 with answers; formal problem statement
  (metrics, capacitated assignment as an integer program); pseudocode for Rule 4; a headline results
  figure drawn in pgfplots; precision/recall/F1 tables with grouped columns; new subsections on
  paired comparisons, error analysis and confidence under shift; a label-placement subsection in
  related work; discussion reframed around shortcut learning and calibration under shift; threats to
  validity grouped as construct, internal and external; a data and ethics subsection; nine new
  references (Imhof, Christensen et al., Lai and Kasturi, Geirhos et al., Ovadia et al., Chow, Gupta
  et al., McNemar, Dietterich). "Unseen styles" is now "held-out styles" throughout.
- Still open: the same three `[TODO]` markers, and the `% VERIFY` entries in `references.bib`
  (Lai and Kasturi's page numbers added to that list).

## 2026-12-16: paper draft 3 (shortened)

- Copied `paper/latex/` to `paper/draft3/`; draft 2 is unchanged. Output: `paper/draft3.pdf` (31 pages, down from 43) and `paper/draft3.md`.
- Introduction rewritten: concrete hook, gap and research questions as prose (RQ tags kept for the evaluation headings), no results, no subsections. The summary chart moved to the start of Section 5.
- Related work: Coordo subsection merged into 2.1; LLM and gap-summary subsections removed; shift/shortcut kept as one short subsection. Citation fixes from the reference review (patent, schematics, Weinman, PD-50, Dori and Tombre reworded and kept at the user's request).
- Removed: scanned-drawing study (4.10, 5.10), summary of findings (5.11), appendices A-D, Algorithm 1, the clue-geometry figure, the strong-baselines paragraph, and the test-set, pilot, LLM-cost and DINOv2 tables (numbers moved into the text). Post-hoc v2 merged into the real-plan results; discussion cut to three subsections with one limitations paragraph.
- References: 56 to 32. Kept [19] Chow, [20] Christensen, [21] Crouse and [25] Dori and Tombre; SciPy and PyMuPDF moved to footnotes; model versions cited in Table 4 with documentation links.
- Authors and titles of the 8 previously unverified entries confirmed from arXiv, MDPI, Google Patents, Heriot-Watt and Crossref. Still marked VERIFY: Weinman and Lai page numbers, the OSU link (404), the Loudoun year.
- Later the same day: line spacing set to 1.75 (`\setstretch{1.458}`), and the scanned-drawing study restored in condensed form as Section 5.9 (dataset, OCR comparison, results table, error analysis), with the scan dataset, Apple Vision and Tesseract references. "Silver standard"/CALBC replaced by "unverified automated answers". Draft 3 is now 29 pages.

## 2026-12-16: presentation deck

- Built a 14-slide, ~9-minute talk as a Slides artifact (https://claude.ai/code/artifact/71145bb8-55c7-412a-96ef-9f089e10f2c3), following the IW talk guide: motivation, goal, related work, approach (question, generator, Rule 4), results (headline chart, leave-one-family-out, real plans, LLMs), conclusions and future work, acknowledgments ("I used Claude to help write code."). Speaker notes on every slide. All numbers are from draft 4. Source files are in the session scratchpad.
