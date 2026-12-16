# Real sheets

Size labels matched to the right beam (correct / wrong / unmatched).

| Method | New Smith MS p.17 | NIST office p.30 | Pooled |
| --- | --- | --- | --- |
| Rule 1: nearest beam, 20-point limit | 48/51 (94.1%), 2 wrong, 1 unmatched | 47/51 (92.2%), 4 wrong, 0 unmatched | 93.1% (92-94%) |
| Rule 2: nearest beam, no limit | 48/51 (94.1%), 2 wrong, 1 unmatched | 47/51 (92.2%), 4 wrong, 0 unmatched | 93.1% (92-94%) |
| Rule 3: optimal matching | 49/51 (96.1%), 2 wrong, 0 unmatched | 51/51 (100.0%), 0 wrong, 0 unmatched | 98.0% (96-100%) |
| Rule 4: sheet pattern | 50/51 (98.0%), 1 wrong, 0 unmatched | 51/51 (100.0%), 0 wrong, 0 unmatched | 99.0% (98-100%) |
| Trained model | 48/51 (94.1%), 2 wrong, 1 unmatched | 51/51 (100.0%), 0 wrong, 0 unmatched | 97.1% (94-100%) |

Model confidence cutoff 0.183: {"real_new_smith_p17": {"below_cutoff": 1, "below_cutoff_wrong": 0, "above_cutoff_wrong": 2}, "real_nist_office_p30": {"below_cutoff": 0, "below_cutoff_wrong": 0, "above_cutoff_wrong": 0}}
