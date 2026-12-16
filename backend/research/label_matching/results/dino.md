# DINOv2 version (plan option 8A)

Trained on 100 sheets (23904 pictures); tested on the LLM benchmark sheets (crops of generated sheets, and the real sheets).

| Method | Seen styles | Unseen styles | Real sheets |
| --- | --- | --- | --- |
| DINOv2 (frozen) + logistic layer | 95.0% | 77.7% | 63.9% |
| Trained model, same 100 sheets | 99.2% | 85.9% | 82.0% |
