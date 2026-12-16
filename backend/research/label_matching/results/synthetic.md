# Label matching on generated sheets

Accuracy on size labels (share matched to the right beam), with 95% ranges from resampling whole sheets. The trained model's figures are the mean of three seeds.

| Method | Validation | Seen styles | Unseen styles |
| --- | --- | --- | --- |
| Rule 1: nearest beam, 20-point limit | 88.0% (87.1%-88.9%) | 87.7% (86.8%-88.5%) | 55.5% (51.7%-59.3%) |
| Rule 2: nearest beam, no limit | 89.5% (88.6%-90.4%) | 89.2% (88.3%-90.1%) | 77.5% (75.1%-79.9%) |
| Rule 3: optimal matching | 96.9% (96.4%-97.3%) | 97.1% (96.6%-97.5%) | 84.2% (81.9%-86.5%) |
| Rule 4: sheet pattern | 99.4% (99.2%-99.5%) | 99.5% (99.4%-99.7%) | 90.1% (88.3%-91.8%) |
| Trained model | 100.0% (100.0%-100.0%) | 100.0% (100.0%-100.0%) | 83.9% (81.4%-86.4%) |
| Trained model without sheet-pattern clues | 99.7% (99.4%-99.9%) | 99.5% (99.1%-99.9%) | 81.9% (78.4%-85.6%) |
| Trained model without leader-line clues | 100.0% (100.0%-100.0%) | 100.0% (100.0%-100.0%) | 80.8% (78.1%-83.6%) |

## By style family (correct / wrong / unmatched)

| Method | S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Rule 1: nearest beam, 20-point limit | 87.9% / 3.7% / 8.3% | 86.8% / 4.2% / 9.0% | 86.2% / 5.1% / 8.7% | 89.1% / 3.2% / 7.7% | 88.1% / 4.5% / 7.4% | 31.6% / 0.0% / 68.4% | 82.8% / 5.9% / 11.3% | 42.5% / 29.8% / 27.7% |
| Rule 2: nearest beam, no limit | 89.5% / 3.8% / 6.7% | 88.6% / 4.3% / 7.1% | 87.3% / 5.2% / 7.5% | 90.7% / 3.3% / 5.9% | 89.6% / 4.6% / 5.8% | 100.0% / 0.0% / 0.0% | 82.8% / 5.9% / 11.3% | 57.7% / 34.3% / 8.0% |
| Rule 3: optimal matching | 96.8% / 3.2% / 0.0% | 97.1% / 2.9% / 0.0% | 96.2% / 3.8% / 0.0% | 99.2% / 0.8% / 0.0% | 95.9% / 4.1% / 0.0% | 100.0% / 0.0% / 0.0% | 94.3% / 5.7% / 0.0% | 63.6% / 36.4% / 0.0% |
| Rule 4: sheet pattern | 99.3% / 0.7% / 0.0% | 99.6% / 0.4% / 0.0% | 99.5% / 0.5% / 0.0% | 100.0% / 0.0% / 0.0% | 99.4% / 0.6% / 0.0% | 100.0% / 0.0% / 0.0% | 98.4% / 1.6% / 0.0% | 75.3% / 24.7% / 0.0% |
| Trained model | 100.0% / 0.0% / 0.0% | 100.0% / 0.0% / 0.0% | 100.0% / 0.0% / 0.0% | 100.0% / 0.0% / 0.0% | 100.0% / 0.0% / 0.0% | 100.0% / 0.0% / 0.0% | 65.9% / 8.5% / 25.5% | 92.1% / 6.0% / 1.9% |
| Trained model without sheet-pattern clues | 100.0% / 0.0% / 0.0% | 100.0% / 0.0% / 0.0% | 97.6% / 2.4% / 0.0% | 100.0% / 0.0% / 0.0% | 100.0% / 0.0% / 0.0% | 100.0% / 0.0% / 0.0% | 66.9% / 8.9% / 24.2% | 85.8% / 3.2% / 11.0% |
| Trained model without leader-line clues | 100.0% / 0.0% / 0.0% | 100.0% / 0.0% / 0.0% | 100.0% / 0.0% / 0.0% | 100.0% / 0.0% / 0.0% | 100.0% / 0.0% / 0.0% | 100.0% / 0.0% / 0.0% | 63.7% / 8.6% / 27.7% | 86.1% / 11.0% / 2.9% |

Training pairs: 1019912. Candidate recall (right beam among the 8 closest): train 100.0%, val 100.0%, test_seen 100.0%, test_unseen 99.8%.
Frozen model: `models/label_model_v1.pkl` (sha256 de0197ff1b81), confidence cutoff 0.724.

## Clue importance (rise in log loss when shuffled, validation pairs)

- past_end_h: 0.5829
- text_angle: 0.1521
- pattern_dev_minus_best_other: 0.0785
- pattern_side_match: 0.0600
- pattern_dev: 0.0224
- label_has_leader: 0.0054
- gap_ratio: 0.0031
- gap_minus_best_other_h: 0.0027
- pattern_rank: 0.0017
- abs_offset_h: 0.0008
- gap_h: 0.0007
- leader: 0.0002
- side: 0.0000
- rank: 0.0000
- along: 0.0000
- beam_length_h: 0.0000
- beam_vertical: 0.0000
- close_rivals: 0.0000
- label_rotated: 0.0000
