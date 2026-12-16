# Label matching: results for the paper

Every number here comes from a script in this folder, so it can be regenerated. The work log,
with every decision and deviation from the plan, is `LOG.md`. Tables marked *case study* are
too small for percentages to mean much.

## Research question

When a drawing's label style changes, does a learned model match size labels to the right
beams more reliably than hand-written rules or general-purpose LLMs?

**Short answer: no, not this model.** A gradient-boosted pair scorer trained on five generated
label styles is perfect on those styles. On three held-out styles it falls behind a simple
sheet-pattern rule, and on four real framing plans it does worst of all methods. Hiding each
style family in turn shows why: it handles new positions, spacing and offsets, but collapses
when labels sit on the other side of the beam or text runs across it, which real drafters do.
A frozen DINOv2 image model did worse still. An off-the-shelf LLM given the same coordinates
as text beat every method on every test set. Coordo's current rule (nearest beam within 20
points) is the weakest on generated sheets and third from last on real ones.

## Why the problem is real (pilot, `pilot.py`)

The sample project's 129 design members, redrawn with only the label positions changed and read
by Coordo's real PDF reader (10 random seeds per placement):

| Label placement | Correct | Wrong | Not read |
| --- | --- | --- | --- |
| The sample's own style | 100.0% | 0.0% | 0.0% |
| Same distance, random spot along the beam | 72.6% | 0.8% | 26.7% |
| 21 points away, random spot | 0.2% | 23.8% | 76.0% |

These replace the earlier pilot figures (80.1% / 19.1%), whose script was lost.

## Table 1: generated sheets (`experiment.py`, `results/synthetic.md`)

Size labels matched to the right beam. 95% ranges come from resampling whole sheets. The trained
model is the mean of three seeds. 1,200 training sheets (S1-S5), 200 validation, 200 test sheets
in seen styles, 300 in unseen styles (100 each of S6-S8).

| Method | Seen styles | Unseen styles |
| --- | --- | --- |
| Rule 1: nearest beam, 20-point limit (Coordo today) | 87.7% (86.8-88.5) | 55.5% (51.7-59.3) |
| Rule 2: nearest beam, no limit | 89.2% (88.3-90.1) | 77.5% (75.1-79.9) |
| Rule 3: optimal matching | 97.1% (96.6-97.5) | 84.2% (81.9-86.5) |
| Rule 4: sheet pattern | 99.5% (99.4-99.7) | **90.1% (88.3-91.8)** |
| Trained model | **100.0%** | 83.9% (81.4-86.4); seeds 84.3, 83.4, 84.0 |
| without sheet-pattern clues | 99.5% | 81.9% |
| without leader-line clues | 100.0% | 80.8% |

By hidden style family (correct):

| Family | Rule 1 | Rule 2 | Rule 3 | Rule 4 | Model |
| --- | --- | --- | --- | --- | --- |
| S6 Far offset | 31.6% | 100.0% | 100.0% | 100.0% | 100.0% |
| S7 Unrotated text | 82.8% | 82.8% | 94.3% | **98.4%** | 65.9% |
| S8 Crowded with leader lines | 42.5% | 57.7% | 63.6% | 75.3% | **92.1%** |

What it shows:
- **The model's advantage depends entirely on what changed.** It wins where the change can be
  read from a clue it learned (S8: leader lines, 92 vs 75), and fails where a learned habit stops
  holding (S7: text across the beam, which every training sheet treated as a sign of the wrong
  beam; 26% left unmatched, 9% wrong).
- **S6 doesn't separate the methods.** S6 was capped so a person can solve it, which keeps the
  right beam nearest, so only the fixed 20-point limit fails.
- **Removing clues:** the sheet-pattern clues and the leader-line clue each carry the S8 gain
  (92 down to 86 without either).
- **Most important clues** (rise in log loss when shuffled): label past the beam's end, text
  angle, and deviation from the sheet's usual offset and side.

Figures: `results/figures/fig_problem.png` (easy and hard sheet with Rule 1's matches),
`fig_styles.png` (the eight families), `fig_by_family.png` (accuracy by family).

## Table 2: real sheets (`real_extract.py`, `real_eval.py`, `results/real.md`)

Four public framing plans; a test region was fixed on each before any method ran, and every
size label inside it was marked by hand: NIST office (NIST GCR 21-917-48v1A, p.30, grid 1-3),
New Smith Middle School (bid package 03A, p.17, Zone E lower wing), OSU College of Osteopathic
Medicine (S1.21, p.10, grid E-C) and Woodbridge High School (S11-05C, p.40, the angled wing).
183 labels scored. 19 were left out as unclear, nearly all because their beam is drawn in
another stroke width and was not extracted; each is noted in the answer file. 7 column labels
are counted as "labels no beam". Model v1 was frozen before any marking; v2 before OSU and
Woodbridge were marked. The plan's fifth sheet (Loudoun) could not be downloaded. *Case study.*

| Method | NIST | Smith | OSU | Woodbridge (angled) | Pooled |
| --- | --- | --- | --- | --- | --- |
| Rule 1 (Coordo today) | 47/51 | 48/51 | 34/41 | 29/40 | 86.3% |
| Rule 2 | 47/51 | 48/51 | 34/41 | 29/40 | 86.3% |
| Rule 3 | 51/51 | 49/51 | 39/41 | 37/40 | 96.2% |
| Rule 4 | 51/51 | 50/51 | 40/41 | 34/40 | 95.6% |
| Trained model v1 | 42/51 | 43/51 | 35/41 | 27/40 | 80.3% |
| Trained model v2 (mixed sides) | 51/51 | 48/51 | 40/41 | 26/40 | 90.2% |
| LLM (Table 3) | 51/51 | 51/51 | 41/41 | 40/40 | 100% |

The angled wing is where code methods break: Rule 4's "usual offset" assumes horizontal and
vertical beams, and the trained models never saw text at 45 degrees.

**Why the model fails on real sheets.** Every one of its misses is a label on the side of its
beam opposite the sheet's usual side. Every generated training sheet put all labels on one
side, so the model learned that an off-pattern side means the wrong beam. Real drafters mix
sides (NIST labels short beams from below and girders from above). On Smith, hatching lines that
touch text also set off the leader clue falsely. The gap comes from the generator, not the
learning method. See the post-hoc v2 section.

### Post-hoc check: model v2 trained with mixed sides

Not a clean result: the cause was found on the test sheets, so this only tests that diagnosis.
The same pipeline was retrained with 15% of training labels on the other side of their beam.

| Model | Seen styles | Unseen styles | Real sheets |
| --- | --- | --- | --- |
| v1 (frozen, headline) | 100.0% | 83.9% | 83.3% |
| v2 post-hoc | 100.0% | 83.4% | 97.1% (99 of 102) |
| Rule 4 | 99.5% | 90.1% | 99.0% (101 of 102) |

One change to the generator moved real-sheet accuracy from 83% to 97%. What the generator draws
mattered more than the model. Held-out styles did not improve.

## Table 3: LLM benchmark (`llm_bench.py`, `results/llm/llm_benchmark.md`)

`claude-opus-5-5`, default reasoning (adaptive thinking, effort medium), no tools, run on
2026-12-15. It gets the same information as the model, as text: label boxes and text, beam
lines, and thin lines that start at a text box. 28 sheets: 3 per style family (seeded draw,
cropped to about 40 size labels; every method is scored on the same crops) plus the 4 real
sheets. One Woodbridge call (run 3) was not made: the account ran out of credit. 3 runs per sheet; prompt frozen after checking on 2 validation sheets only.

| Method | Seen styles | Unseen styles | Real sheets |
| --- | --- | --- | --- |
| Rule 1 | 87.7% | 60.1% | 86.3% |
| Rule 4 | 99.8% | 89.9% | 95.6% |
| Trained model | 100.0% | 87.2% | 80.3% |
| LLM, mean of 3 runs | 100.0% | 99.9% | 100.0% |

| Measure | LLM | Trained model / rules |
| --- | --- | --- |
| Invalid or missing replies | 0 of 78 | n/a |
| Labels answered the same in all 3 runs | 99.9% | deterministic |
| Seconds per sheet | 14 | 0.1 |
| Cost per sheet | $0.060 | none |
| Total cost of the benchmark | $5.47 | none |

## Table 5: hide each style family in turn (`lofo.py`, `results/lofo.md`)

Model trained on the other seven families vs on all eight, tested on the hidden family. One
seed.

| Family | Seen | Hidden | Rule 4 |
| --- | --- | --- | --- |
| S1 Close and centered | 100.0% | 100.0% | 99.3% |
| S2 Close, random spot | 100.0% | 100.0% | 99.6% |
| S3 Above or left (other side) | 100.0% | **6.4%** | 99.5% |
| S4 Two-line labels | 100.0% | 99.9% | 100.0% |
| S5 Mixed spacing | 100.0% | 100.0% | 99.4% |
| S6 Far offset | 100.0% | 100.0% | 100.0% |
| S7 Unrotated text | 99.3% | **61.1%** | 98.4% |
| S8 Crowded with leaders | 99.2% | 97.2% | 75.3% |

**The model generalizes across changes in position, spacing and offset, and fails when the side
convention or the text direction is new.** This one finding explains both the hidden-style
results and the real-sheet failures.

## Table 6: DINOv2 (`dino.py`, `results/dino.md`)

Frozen DINOv2 ViT-S/14 plus a logistic layer, trained on 100 sheets (23,904 pictures drawn from
the extracted geometry), tested on the LLM benchmark sheets: seen 95.0%, unseen 77.7%, real
63.9%. The gradient-boosted model trained on the same 100 sheets: 99.2%, 85.9%, 82.0%. Seeing the
drawing did not beat measuring it; a negative result, reported briefly.

## Table 4: Coordo before and after (`before_after.py`, `results/before_after.json`)

*Case study.* Planted mistakes caught by Coordo's full steel checkers (STL-01 to STL-06) with
each label matcher.

| Test | Rule (default) | Model |
| --- | --- | --- |
| KIPP v4 seeded set: caught | 13 of 13 | 13 of 13 |
| KIPP v4: false alarms (seeded / clean set) | 0 / 0 | 0 / 0 |
| KIPP v4: labels sent to review | 0 | 0 |
| KIPP v4: seconds per sheet | 0.76 | 1.11 |
| Repo sample, as drawn: caught | 7 of 7 | 4 of 7 (3 false alarms, 64 to review) |
| Repo sample redrawn, S6 placement (3 seeds) | 1, 1, 1 of 7 | 1, 1, 1 of 7 |
| Repo sample redrawn, S8 placement (3 seeds) | 2, 4, 1 of 7 | 2, 3, 1 of 7 |

The v4 labels all follow one easy style, so both matchers are perfect there. The repo sample
writes horizontal text beside vertical beams, which is S7, the style the model mishandles.
Coordo keeps `LABEL_MATCHER=rule` as the default.

## What the results support

| Safe to say | Avoid |
| --- | --- |
| "A model trained only on generated label styles did not generalize to held-out styles better than a sheet-pattern rule (84% vs 90%)." | "Machine learning doesn't work for this." Only one model type and one generator were tested. |
| "Its advantage on leader lines (92% vs 75%) shows learned clues transfer when the clue itself is present." | "The model handles unseen styles." |
| "On four real plans (183 labels), simple sheet-wide rules got 96% and Coordo's current rule 86%; an angled wing broke every code method." | "Works on real construction drawings." |
| "An off-the-shelf LLM given coordinates matched 99.9% of labels on held-out generated styles." | "LLMs solve drawing reading." Text and lines were already extracted, and only one model on one date was tested. |
| "We found no public dataset that links size labels to beams in steel framing plans." | "No such dataset exists." |

## Limitations

- The label styles come from our own generator, and the generator's one-side-per-sheet habit
  is exactly what broke the model on real sheets.
- Four real sheets (183 labels). The answers were marked by Claude (the AI assistant), not by the
  author, and one marking error (NIST L65) was found and corrected after the LLM disagreed with
  it. The author should re-check the marks independently. A second marking for agreement was
  not done.
- Matching assumes text and beam lines were already extracted from a vector PDF; scanned
  drawings are not covered. On real sheets, beams were picked out by their stroke width.
- The LLM results apply to `claude-opus-5-5` on 2026-12-15 only. The plan's other two LLM
  providers and DINOv2 were not run (option A of the plan).
- The before-and-after test has 13 + 7 planted mistakes: a case study, reported as counts.

## Related work to cite

Training-free detection in structural framing plans (arXiv 2608.17237), ArchCAD-400K (arXiv
2503.22346), DrawingVQA (arXiv 2607.15418), and from this session's search (see `LOG.md`):
Weinman 2017 (map labels to features with placement models), mapKurator (arXiv 2306.17059),
dimension-to-line linking in synthetic engineering drawings (arXiv 2507.08458), and a patent on
ML scoring of label-link pairs in schematics (US 12288411).
