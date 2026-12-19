---
name: evalstop
description: Use when comparing two prompts, models, agents or RAG pipelines on an eval set, or when asked whether an eval improvement is real. Runs both versions and stops as soon as the answer is statistically clear.
---

# evalstop

1. Find the eval set and a scorer that returns 0 to 1 per example. If there is no scorer, ask for one. Never invent scores.
2. Ask for the smallest difference that matters (`--margin`, default 0.05) if the user has not said.
3. Finished results: `evalstop replay a.jsonl b.jsonl` (each line has `id` and `score`).
   New run: `evalstop run --data cases.jsonl --a "<current>" --b "<new>"`.
4. Report the verdict, the interval and the number of examples used. Never report only the observed difference.
5. `UNDECIDED` means "we do not know yet". Do not call it a tie, and do not rerun with new seeds or margins until it passes.
6. Exit code 2 is an error, not a verdict. Fix the cause and rerun.
