# DINOv2 version (plan option 8A)

Trained on 100 sheets (23904 pictures); tested on the LLM benchmark sheets (29: crops of generated sheets, and 5 real sheets).

Each cell: precision / recall / F1, in percent (recall is the accuracy used elsewhere).

| Method | Seen styles | Unseen styles | Real sheets |
| --- | --- | --- | --- |
| DINOv2 (frozen) + logistic layer | 96.2 / 95.0 / 95.6 | 80.6 / 77.7 / 79.1 | 63.2 / 59.2 / 61.1 |
| Trained model, same 100 sheets | 100.0 / 99.2 / 99.6 | 93.5 / 85.9 / 89.5 | 85.9 / 81.2 / 83.5 |
