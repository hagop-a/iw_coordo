# LLM benchmark

29 sheets: 24 generated (3 per style family, cropped to about 40 size labels) and 5 real. each model's default reasoning setting; no tools.

Each cell: precision / recall / F1 on label-to-beam matches, in percent. Recall equals the share of labels matched correctly (the accuracy reported before).

| Method | Seen styles | Unseen styles | Real sheets |
| --- | --- | --- | --- |
| Rule 1: nearest beam, 20-point limit | 95.4 / 87.7 / 91.4 | 83.7 / 60.1 / 69.9 | 87.6 / 83.9 / 85.7 |
| Rule 2: nearest beam, no limit | 95.2 / 89.4 / 92.2 | 87.0 / 83.4 / 85.2 | 86.3 / 83.9 / 85.1 |
| Rule 3: optimal matching | 96.7 / 96.7 / 96.7 | 87.5 / 87.5 / 87.5 | 91.2 / 95.4 / 93.3 |
| Rule 4: sheet pattern | 99.8 / 99.8 / 99.8 | 89.9 / 89.9 / 89.9 | 91.2 / 95.4 / 93.3 |
| Trained model | 100.0 / 100.0 / 100.0 | 93.9 / 87.2 / 90.4 | 83.5 / 78.9 / 81.1 |
| LLM: claude-opus-5-5 (run 1) | 100.0 / 100.0 / 100.0 | 100.0 / 100.0 / 100.0 | 99.5 / 100.0 / 99.8 |
| LLM: claude-opus-5-5 (run 2) | 100.0 / 100.0 / 100.0 | 99.7 / 99.7 / 99.7 | 99.5 / 100.0 / 99.8 |
| LLM: claude-opus-5-5 (run 3) | 100.0 / 100.0 / 100.0 | 100.0 / 100.0 / 100.0 | 99.5 / 100.0 / 99.8 |
| LLM: gpt-5.5-2026-04-23 (run 1) | 100.0 / 100.0 / 100.0 | 98.9 / 98.9 / 98.9 | 95.6 / 99.5 / 97.5 |
| LLM: gpt-5.5-2026-04-23 (run 2) | 100.0 / 100.0 / 100.0 | 98.9 / 98.9 / 98.9 | 96.0 / 100.0 / 98.0 |
| LLM: gpt-5.5-2026-04-23 (run 3) | 100.0 / 100.0 / 100.0 | 99.5 / 99.5 / 99.5 | 98.6 / 99.1 / 98.9 |
| LLM: deepseek-ai/deepseek-v4.1-flash-1214 (run 1) | 100.0 / 100.0 / 100.0 | 99.7 / 99.7 / 99.7 | 99.5 / 100.0 / 99.8 |
| LLM: deepseek-ai/deepseek-v4.1-flash-1214 (run 2) | 100.0 / 100.0 / 100.0 | 100.0 / 100.0 / 100.0 | 98.6 / 99.1 / 98.9 |
| LLM: deepseek-ai/deepseek-v4.1-flash-1214 (run 3) | 100.0 / 100.0 / 100.0 | 100.0 / 100.0 / 100.0 | 99.5 / 100.0 / 99.8 |
| LLM: gemini-3.5-flash (run 1) | 100.0 / 100.0 / 100.0 | 97.0 / 97.0 / 97.0 | 99.5 / 100.0 / 99.8 |
| LLM: gemini-3.5-flash (run 2) | 100.0 / 100.0 / 100.0 | 95.1 / 94.8 / 95.0 | 99.5 / 100.0 / 99.8 |
| LLM: gemini-3.5-flash (run 3) | 100.0 / 93.2 / 96.5 | 97.6 / 97.6 / 97.6 | 99.5 / 100.0 / 99.8 |

**anthropic** (claude-opus-5-5; run dates 2026-12-15, 2026-12-16): mean generated, seen styles 100.0%, generated, unseen styles 99.9%, real sheets 100.0%. Calls not run (failed after retries): none. Unreadable replies (scored as misses): 0; beam ids not on the sheet: 0; labels left out of replies: 0. API attempts: 87. Labels answered the same in all three runs: 99.8%. 15 s per sheet; 0.068 USD per sheet, 5.92 USD in total.

**openai** (gpt-5.5-2026-04-23; run dates 2026-12-16): mean generated, seen styles 100.0%, generated, unseen styles 99.1%, real sheets 99.5%. Calls not run (failed after retries): none. Unreadable replies (scored as misses): 0; beam ids not on the sheet: 0; labels left out of replies: 0. API attempts: 87. Labels answered the same in all three runs: 98.8%. 53 s per sheet; cost not recorded (no price set).

**deploy** (deepseek-ai/deepseek-v4.1-flash-1214; run dates 2026-12-16): mean generated, seen styles 100.0%, generated, unseen styles 99.9%, real sheets 99.7%. Calls not run (failed after retries): none. Unreadable replies (scored as misses): 0; beam ids not on the sheet: 0; labels left out of replies: 0. API attempts: 87. Labels answered the same in all three runs: 99.7%. 67 s per sheet; cost not recorded (no price set).

**gemini** (gemini-3.5-flash; run dates 2026-12-16): mean generated, seen styles 97.7%, generated, unseen styles 96.5%, real sheets 100.0%. Calls not run (failed after retries): none. Unreadable replies (scored as misses): 1; beam ids not on the sheet: 0; labels left out of replies: 3. API attempts: 87. Labels answered the same in all three runs: 94.9%. 44 s per sheet; cost not recorded (no price set).

Trained model: 0.019 s per sheet.
