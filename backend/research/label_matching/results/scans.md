# Scanned steel plans (SDD4, 37 drawings)

**Provisional.** The answers were written by another Claude session and have not been checked by a person.

OCR (Apple Vision) found and linked 2669 of 3367 labels that name a beam (79.3%); 698 were lost before matching.

| Method | Matching accuracy (95% range) | Wrong | No match | End to end | A: roof and office floors (#238-255, #341-347) | B: #435 | C: tower floors (#436-449) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Rule 1: nearest beam, 20-point limit | 72.0% (66.0-77.4) | 11.9% | 16.1% | 57.1% | 73.4% | 62.8% | 69.2% |
| Rule 2: nearest beam, no limit | 72.0% (66.0-77.4) | 11.9% | 16.1% | 57.1% | 73.4% | 62.8% | 69.2% |
| Rule 3: optimal matching | 76.9% (71.4-81.6) | 23.1% | 0.0% | 60.9% | 78.6% | 93.0% | 72.3% |
| Rule 4: sheet pattern | 77.7% (72.9-81.9) | 22.3% | 0.0% | 61.6% | 79.4% | 97.7% | 72.8% |
| Trained model v1 | 67.1% (62.3-71.8) | 17.8% | 15.1% | 53.2% | 64.7% | 69.8% | 72.3% |
| Trained model v2_posthoc | 75.9% (70.5-80.9) | 14.6% | 9.5% | 60.2% | 74.3% | 72.1% | 79.8% |

Matching accuracy counts only labels OCR found. End to end counts every answer row that names a beam, so OCR losses count as misses. The 95% range resamples whole drawings; drawings from one project are alike, so it is too narrow.
