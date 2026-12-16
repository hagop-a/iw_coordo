# Real sheets

Size labels matched to the right beam (correct / wrong / unmatched).

| Method | NIST office p.30 | New Smith MS p.17 | Pooled |
| --- | --- | --- | --- |
| Rule 1: nearest beam, 20-point limit | 48/51 (94.1%), 2 wrong, 1 unmatched | 46/51 (90.2%), 5 wrong, 0 unmatched | 92.2% (90-94%) |
| Rule 2: nearest beam, no limit | 48/51 (94.1%), 2 wrong, 1 unmatched | 46/51 (90.2%), 5 wrong, 0 unmatched | 92.2% (90-94%) |
| Rule 3: optimal matching | 49/51 (96.1%), 2 wrong, 0 unmatched | 50/51 (98.0%), 1 wrong, 0 unmatched | 97.1% (96-98%) |
| Rule 4: sheet pattern | 50/51 (98.0%), 1 wrong, 0 unmatched | 50/51 (98.0%), 1 wrong, 0 unmatched | 98.0% (98-98%) |
| Trained model | 43/51 (84.3%), 2 wrong, 6 unmatched | 42/51 (82.4%), 2 wrong, 7 unmatched | 83.3% (82-84%) |

Model confidence cutoff 0.724: {"real_new_smith_p17": {"below_cutoff": 3, "below_cutoff_wrong": 1, "above_cutoff_wrong": 1}, "real_nist_office_p30": {"below_cutoff": 0, "below_cutoff_wrong": 0, "above_cutoff_wrong": 2}}
