# LLM benchmark

28 sheets: 24 generated (3 per style family, cropped to about 40 size labels) and 4 real. each model's default reasoning setting; no tools.

| Method | Seen styles | Unseen styles | Real sheets |
| --- | --- | --- | --- |
| Rule 1: nearest beam, 20-point limit | 87.7% | 60.1% | 86.3% |
| Rule 2: nearest beam, no limit | 89.4% | 83.4% | 86.3% |
| Rule 3: optimal matching | 96.7% | 87.5% | 96.2% |
| Rule 4: sheet pattern | 99.8% | 89.9% | 95.6% |
| Trained model | 100.0% | 87.2% | 80.3% |
| LLM: claude-opus-5-5 (run 1) | 100.0% | 100.0% | 100.0% |
| LLM: claude-opus-5-5 (run 2) | 100.0% | 99.7% | 100.0% |
| LLM: claude-opus-5-5 (run 3) | 100.0% | 100.0% | 100.0% |

**anthropic** (claude-opus-5-5; run dates 2026-12-15): mean generated, seen styles 100.0%, generated, unseen styles 99.9%, real sheets 100.0%. Calls not run: real_woodbridge_hs_p40 run 3. Invalid replies: 0. Labels answered the same in all three runs: 99.8%. 15 s per sheet; 0.066 USD per sheet, 5.47 USD in total.

Trained model: 0.124 s per sheet.
