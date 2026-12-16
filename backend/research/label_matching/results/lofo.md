# Hide each style family in turn

Model trained on all eight families (seen) vs trained on the other seven (hidden), tested on the same 40-100 test sheets of each family. Rule 4 for reference. One seed.

| Family | Model, family seen | Model, family hidden | Cost of hiding | Rule 4 |
| --- | --- | --- | --- | --- |
| S1 Close and centered | 100.0% | 100.0% | +0.0 | 99.3% |
| S2 Close, random spot | 100.0% | 100.0% | +0.0 | 99.6% |
| S3 Above or left | 100.0% | 6.4% | -93.6 | 99.5% |
| S4 Two-line labels | 100.0% | 99.9% | -0.1 | 100.0% |
| S5 Mixed spacing | 100.0% | 100.0% | +0.0 | 99.4% |
| S6 Far offset | 100.0% | 100.0% | -0.0 | 100.0% |
| S7 Unrotated text | 99.3% | 61.1% | -38.3 | 98.4% |
| S8 Crowded with leader lines | 99.2% | 97.2% | -1.9 | 75.3% |
