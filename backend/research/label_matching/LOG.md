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
