# Real sheets

Size labels matched to the right beam (correct / wrong / unmatched).

| Method | Loudoun ES p.8 (Area D excerpt) | New Smith MS p.17 | NIST office p.30 | OSU medical p.10 | Woodbridge HS p.40 | Pooled |
| --- | --- | --- | --- | --- | --- | --- |
| Rule 1: nearest beam, 20-point limit | 25/35 (71.4%), 2 wrong, 8 unmatched | 48/51 (94.1%), 2 wrong, 1 unmatched | 47/51 (92.2%), 4 wrong, 0 unmatched | 34/41 (82.9%), 7 wrong, 0 unmatched | 29/40 (72.5%), 4 wrong, 7 unmatched | 83.9% (74-91%) |
| Rule 2: nearest beam, no limit | 25/35 (71.4%), 2 wrong, 8 unmatched | 48/51 (94.1%), 2 wrong, 1 unmatched | 47/51 (92.2%), 4 wrong, 0 unmatched | 34/41 (82.9%), 7 wrong, 0 unmatched | 29/40 (72.5%), 4 wrong, 7 unmatched | 83.9% (74-91%) |
| Rule 3: optimal matching | 32/35 (91.4%), 3 wrong, 0 unmatched | 49/51 (96.1%), 2 wrong, 0 unmatched | 51/51 (100.0%), 0 wrong, 0 unmatched | 39/41 (95.1%), 2 wrong, 0 unmatched | 37/40 (92.5%), 3 wrong, 0 unmatched | 95.4% (92-98%) |
| Rule 4: sheet pattern | 33/35 (94.3%), 2 wrong, 0 unmatched | 50/51 (98.0%), 1 wrong, 0 unmatched | 51/51 (100.0%), 0 wrong, 0 unmatched | 40/41 (97.6%), 1 wrong, 0 unmatched | 34/40 (85.0%), 6 wrong, 0 unmatched | 95.4% (90-99%) |
| Trained model | 25/35 (71.4%), 8 wrong, 2 unmatched | 43/51 (84.3%), 2 wrong, 6 unmatched | 42/51 (82.4%), 2 wrong, 7 unmatched | 35/41 (85.4%), 6 wrong, 0 unmatched | 27/40 (67.5%), 9 wrong, 4 unmatched | 78.9% (72-84%) |

Model confidence cutoff 0.724: {"real_loudoun_es_p8": {"below_cutoff": 23, "below_cutoff_wrong": 3, "above_cutoff_wrong": 5}, "real_new_smith_p17": {"below_cutoff": 3, "below_cutoff_wrong": 1, "above_cutoff_wrong": 1}, "real_nist_office_p30": {"below_cutoff": 0, "below_cutoff_wrong": 0, "above_cutoff_wrong": 2}, "real_osu_medical_p10": {"below_cutoff": 10, "below_cutoff_wrong": 2, "above_cutoff_wrong": 4}, "real_woodbridge_hs_p40": {"below_cutoff": 8, "below_cutoff_wrong": 1, "above_cutoff_wrong": 8}}
