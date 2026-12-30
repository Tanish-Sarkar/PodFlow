# PodFlow RL environments evaluation

The evaluation used 40 questions across five public resources to assess PodFlow's artifact chat. The local round completed all 40 turns. The Groq round completed 35 and returned provider quota errors on five, including a retry after the provider's suggested wait.

| Measure | Local Phi-4 Mini | Groq Qwen 3.8 27B Instruct |
| --- | ---: | ---: |
| Expected response behavior | 7 / 40 (17.5%) | 24 / 40 (60%) |
| Completed turns, including abstentions | 40 / 40 | 35 / 40 |
| Completed-turn latency P50 | 27.5 seconds | 21.3 seconds |
| Completed-turn latency P95 | 39.0 seconds | 34.7 seconds |
| False abstention on answerable or partially answerable questions | 33 / 36 | 11 / 36 |
| Synthesis questions correctly answered | 0 / 5 | 0 / 5 |

Behavior accuracy compares the observed response type against the expected answer, abstention, or partially supported answer. The Groq denominator includes five failed turns. Failed cases are not treated as correct abstentions. Latency excludes failed turns and cold warm-up.

The mean correctness score was 0.163 across 40 local responses and 0.629 across 35 completed Groq responses. The correctness rubric assigns 0, 0.5, or 1 based on comparison to the golden answer. These different denominators matter when comparing results.

Retrieval recall was measurable for 5 local cases and 25 Groq cases, with means of 0.40 and 0.81 respectively. These are section-overlap proxies on the final ranked evidence, with at most two selected clips in these runs. They are not estimates over all questions. Citation precision was 1.0 for the 3 local and 24 Groq cited responses reviewed. Neither run produced an out-of-scope citation. Low citation sample sizes limit these findings.

Both runs exercised PodFlow's API, retrieval, internal evidence assessment, answer generation, citations, and persistence using five checksum-matched public source copies and an isolated PostgreSQL database. Every case used a fresh conversation. Three combined Markdown briefs and five single-source fixtures provided the artifact scopes. Authentication used a fixture verifier, and the signed-in workspace and browser UI were not evaluated.

The local run used Phi-4 Mini Instruct with Nomic embeddings. Groq Llama 3.1 8B was unavailable to the configured project, so the cloud run used Qwen 3.8 27B Instruct. Groq's default application request failed schema validation. The evaluation applied a process-local schema adapter, instruct mode, rate-limit handling, and a two-clip cap. Embedding providers and internal evidence judges differed between rounds. Local and cloud calls overlapped for part of the run.

The golden question set and full machine-readable results, including all 14 metrics, individual answers, traces, denominators, model configuration, and retry outcomes, are in the repository under `docs/evals/`. Scores recorded as unavailable do not enter metric means.
