# Training row schema

One JSON object per line. The trainer in `python/train/train_lora.py` keeps two fields and drops everything else.

| Field | Type | Role |
| --- | --- | --- |
| `instruction` | non-blank string | The user turn. The task in plain language. |
| `response` | non-blank string | The assistant turn. The answer the model should write. |

A fixed system prompt is added by the trainer. It is not a field on the row.

`id` and `topic` appear on `data/drivine_instruct.jsonl`. The trainer does not read them. These samples leave them off.

`source`, `parameters`, `rows`, `verdict`, `error`, `kind`, and `language` are notes about where a line came from. They are not training fields. A parameter the statement needs is named in the instruction. The statement in `response` uses that name.

A refused statement is not a `response`. The instruction says what is wrong. The `response` is the statement to write instead.
