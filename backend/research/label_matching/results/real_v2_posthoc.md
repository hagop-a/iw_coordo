# Real sheets

Size labels matched to the right beam (correct / wrong / unmatched).

| Method | New Smith MS p.17 | NIST office p.30 | OSU medical p.10 | Woodbridge HS p.40 | Pooled |
| --- | --- | --- | --- | --- | --- |
| Rule 1: nearest beam, 20-point limit | 48/51 (94.1%), 2 wrong, 1 unmatched | 47/51 (92.2%), 4 wrong, 0 unmatched | 34/41 (82.9%), 7 wrong, 0 unmatched | 29/40 (72.5%), 4 wrong, 7 unmatched | 86.3% (78-93%) |
| Rule 2: nearest beam, no limit | 48/51 (94.1%), 2 wrong, 1 unmatched | 47/51 (92.2%), 4 wrong, 0 unmatched | 34/41 (82.9%), 7 wrong, 0 unmatched | 29/40 (72.5%), 4 wrong, 7 unmatched | 86.3% (78-93%) |
| Rule 3: optimal matching | 49/51 (96.1%), 2 wrong, 0 unmatched | 51/51 (100.0%), 0 wrong, 0 unmatched | 39/41 (95.1%), 2 wrong, 0 unmatched | 37/40 (92.5%), 3 wrong, 0 unmatched | 96.2% (94-99%) |
| Rule 4: sheet pattern | 50/51 (98.0%), 1 wrong, 0 unmatched | 51/51 (100.0%), 0 wrong, 0 unmatched | 40/41 (97.6%), 1 wrong, 0 unmatched | 34/40 (85.0%), 6 wrong, 0 unmatched | 95.6% (89-99%) |
| Trained model | 48/51 (94.1%), 2 wrong, 1 unmatched | 51/51 (100.0%), 0 wrong, 0 unmatched | 40/41 (97.6%), 1 wrong, 0 unmatched | 26/40 (65.0%), 7 wrong, 7 unmatched | 90.2% (74-99%) |

Model confidence cutoff 0.183: {"real_new_smith_p17": {"below_cutoff": 1, "below_cutoff_wrong": 0, "above_cutoff_wrong": 2}, "real_nist_office_p30": {"below_cutoff": 0, "below_cutoff_wrong": 0, "above_cutoff_wrong": 0}, "real_osu_medical_p10": {"below_cutoff": 13, "below_cutoff_wrong": 2, "above_cutoff_wrong": 1}, "real_woodbridge_hs_p40": {"below_cutoff": 17, "below_cutoff_wrong": 0, "above_cutoff_wrong": 7}}
