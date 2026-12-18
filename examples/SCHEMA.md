# Training row schema

Same file shape as `data/drivine_instruct.json`. `python/train/train_lora.py` loads the file with `json.loads` and requires a JSON array. One object per line is not a training file.

Each object has these fields, in this order:

| Field | Type | Role |
| --- | --- | --- |
| `id` | string | Row id, unique in the file. |
| `topic` | string | Area label, such as `overview` or `cypher`. |
| `instruction` | non-blank string | The user turn. The task in plain language. |
| `response` | non-blank string | The assistant turn. The answer the model should write. |

The trainer keeps `instruction` and `response` and adds its own system prompt. A refused statement is not a `response`. The instruction says what is wrong. The `response` is the statement to write instead.

In a prose `response`, a dash has one space on each side. A Cypher relationship stays tight, `(a)-[:KNOWS]->(b)`. A line comment is `--` and then one space.
