# LLM benchmark

26 sheets: 24 generated (3 per style family, cropped to about 40 size labels) and 2 real. Model `claude-opus-5-5`, model default (adaptive thinking, effort medium); no tools. Run dates: 2026-12-15.

| Method | Seen styles | Unseen styles | Real sheets |
| --- | --- | --- | --- |
| Rule 1: nearest beam, 20-point limit | 87.7% | 60.1% | 93.1% |
| Rule 2: nearest beam, no limit | 89.4% | 83.4% | 93.1% |
| Rule 3: optimal matching | 96.7% | 87.5% | 98.0% |
| Rule 4: sheet pattern | 99.8% | 89.9% | 99.0% |
| Trained model | 100.0% | 87.2% | 83.3% |
| LLM: claude-opus-5-5 (run 1) | 100.0% | 100.0% | 100.0% |
| LLM: claude-opus-5-5 (run 2) | 100.0% | 99.7% | 100.0% |
| LLM: claude-opus-5-5 (run 3) | 100.0% | 100.0% | 100.0% |

LLM mean over 3 runs: generated, seen styles 100.0%, generated, unseen styles 99.9%, real sheets 100.0%.
Invalid or missing replies: 0. Labels answered the same in all three runs: 99.9%.
Cost per sheet: 0.060 USD; time per sheet: 14 s (trained model: 0.104 s). Total cost: 4.69 USD.
