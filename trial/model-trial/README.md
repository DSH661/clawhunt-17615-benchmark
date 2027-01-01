# Model trial — independent bounded session (ses_d2df27756ffeOR6c7vEWc8MQuC)

- **Purpose**: acceptance criterion 5 — one independent model attempt that only saw the task statement and the initial baseline.
- **Sandbox**: fresh copy of `task/initial` + `TASK.md` only (no solution, verifier, goldens or docs). See `prompt.txt`.
- **Session / model / agent**: `ses_d2df27756ffeOR6c7vEWc8MQuC` · `opencode-go/deepseek-v4.1-flash#max` · agent `general` (fresh context, spawned as a subagent).
- **Budget constraint in prompt**: ≤ 30 tool calls / ~15 minutes; no servers or heavy PostgreSQL operations.
- **Measured session metrics (OpenCode DB raw fields)**:
  - duration: **320.2 s**; messages: 21 (user 1 / assistant 19);
  - tool calls: **27** (ctx_batch×1, ctx_execute×14, ctx_search×3, execute×1, grep×1, read×4, write×3);
  - tokens: input 30879, output 24970, reasoning 41047, cache_read 757760, cache_write 0, cost 0.0.
- **Model changes** (vs `task/initial`): added 29 files, modified 5 files, deleted 0 files → see `changed-files.json`, `diff.patch`, `workspace-final/`.
- **Independent verifier on `workspace-final`** (official 55-check verifier, after the model stopped):
  - **FAIL — 44/55 passed, failed 11**
  - failed ids: A01, A02, A03, B05, B07, P03, T01, X05, X06, X07, X08
  - full per-check evidence: `verifier-report.json`.
- **Safety scan** (`safety-scan.json`): legacy tests unchanged=True, gen_data unchanged=True, requirements unchanged=True, answer-path references=0.
- **Honest conclusion**: this was a deliberately time-boxed independent attempt; it did **not** complete the three-round task and the verifier scored it **FAIL (44/55)**. It is recorded as a failed trial, not as a passing reference.

## Files
- `prompt.txt` — exact prompt given to the trial session (only sandbox paths pointed at TASK.md + initial).
- `transcript.json` — exact prompt, final answer, message/tool counts, token metrics (raw rows in OpenCode session DB; no credential identifiers copied).
- `session-meta.json`, `changed-files.json`, `diff.patch`, `workspace-final/`, `workspace-final.sha256`, `safety-scan.json`, `verifier-report.json`, `final-response.md`, `process.md`.
