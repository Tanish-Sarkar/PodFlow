# Chat retrieval and judge evaluation

## 2026-12-28 smoke evaluation

The installed LM Studio model `phi-4-mini-instruct` was loaded as
`podflow-phi-judge` on CPU with a 2,048-token context. The judge used the
same assessment prompt and 0.7 threshold as chat. Five synthetic cases were
run once using `backend/scripts/evaluate_chat_judge.py`; they contain no user data.

| Case | Expected | Result | Score | Seconds |
| --- | --- | --- | ---: | ---: |
| Direct fact | Supported | Supported | 1.0 | 6.61 |
| Missing fact | Insufficient | Insufficient | 0.0 | 4.29 |
| Generic overview | Supported | Insufficient | 0.2 | 6.09 |
| Unrelated text | Insufficient | Insufficient | 0.0 | 7.19 |
| Partially answered two-part question | Insufficient | Insufficient | 0.5 | 6.51 |

Phi-4 matched four of five expected labels, but rejected the overview case that
motivated this work. This small synthetic smoke test is not a benchmark, and no
cloud-judge comparison, signed-in user case, citation-faithfulness measurement,
or generation quality assessment was run. Do not promote this judge based on it.

## Running locally

Start the LM Studio local server bound to `127.0.0.1` on port 1234, and load the
installed model as `podflow-phi-judge`. For example:

```powershell
lms server start --port 1234 --bind 127.0.0.1
lms load phi-4-mini-instruct --identifier podflow-phi-judge --context-length 2048 --gpu off --ttl 600 -y
cd backend
uv run python scripts/evaluate_chat_judge.py
```

For opt-in chat testing, set `CHAT_JUDGE_BACKEND=lmstudio`,
`CHAT_JUDGE_MODEL_ID=podflow-phi-judge`, and `CHAT_JUDGE_PORT=1234` in the
backend environment and restart the backend. `AI_BACKEND` still selects the
answer model. The default `CHAT_JUDGE_BACKEND=same` preserves the existing
judge. An unavailable local judge fails the turn rather than silently switching
providers. The local adapter uses loopback and limits the judge to two clips.
The model and server consume local resources; stop them after testing if not needed.

Chat now searches saved extracted source text within the pinned artifact scope
alongside artifact clips. It uses lexical matching for source text, not a source
vector index. If answer generation abstains, it can assess untried saved source
passages and eligible live pages before one final answer attempt. These steps are
bounded, and citations still refer to the source version or labelled live page.
