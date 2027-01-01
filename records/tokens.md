# Token 估算（tokens）— #17615

方法：**char/4 粗估**（基于包内真实文件字节数，仅为规模参考；未使用外部 tokenizer）。

| 范围 | 文件数 | 字符数 | 估算 token |
|---|---:|---:|---:|
| task docs (TASK + docs) | 4 | 25919 | 6479 |
| initial workspace (code + tests + scripts) | 38 | 51790 | 12947 |
| reference solution (code + migrations + README) | 66 | 114887 | 28721 |
| verifier (scripts + variants + goldens + reports) | 40 | 384200 | 96050 |
| docs/rubric/milestones/trial/audit/records | 109 | 285189 | 71297 |
| logs raw outputs | 10 | 21077 | 5269 |
| tools + patch | 10 | 141645 | 35411 |
| **合计** |  | **1024707** | **256176** |

## 模型试做 token（实测原始字段，若已完成）

```json
{
 "overall": "FAIL",
 "passed": 44,
 "total": 55,
 "failed": 11,
 "failed_ids": [
  "A01",
  "A02",
  "A03",
  "B05",
  "B07",
  "P03",
  "T01",
  "X05",
  "X06",
  "X07",
  "X08"
 ],
 "by_category": {
  "legacy": {
   "total": 9,
   "passed": 9,
   "failed": 0
  },
  "booking": {
   "total": 8,
   "passed": 5,
   "failed": 3
  },
  "rx": {
   "total": 10,
   "passed": 9,
   "failed": 1
  },
  "billing": {
   "total": 5,
   "passed": 4,
   "failed": 1
  },
  "audit": {
   "total": 3,
   "passed": 2,
   "failed": 1
  },
  "labs": {
   "total": 10,
   "passed": 9,
   "failed": 1
  },
  "cross": {
   "total": 10,
   "passed": 6,
   "failed": 4
  }
 },
 "boot_error": null,
 "duration_sec": 48.0,
 "session_id": "ses_d2df27756ffeOR6c7vEWc8MQuC",
 "model": "opencode-go/deepseek-v4.1-flash#max",
 "runner": "independent subagent session (fresh context) in sandbox with TASK.md + task/initial only; bounded prompt <=30 tool calls",
 "scope_note": "Time-boxed independent attempt: model was asked to implement as much of R1->R2->R3 as possible within ~15 min / <=30 tool calls and to skip servers/heavy PostgreSQL operations; only the sandbox workspace was scored.",
 "changed_files_count": 34,
 "session_duration_sec": 320.2,
 "tokens_input": 30879,
 "tokens_output": 24970,
 "tokens_reasoning": 41047,
 "tokens_cache_read": 757760,
 "tokens_cache_write": 0,
 "cost": 0.0,
 "tool_calls_total": 27,
 "tool_calls": {
  "read": 4,
  "ctx_batch": 1,
  "ctx_search": 3,
  "execute": 1,
  "ctx_execute": 14,
  "grep": 1,
  "write": 3
 },
 "messages_total": 21
}
```

说明：构建/验证脚本为本地确定性运行，未调用外部 LLM API；模型试做（见 `trial/TRIAL.md`）如单独进行，其 token 以原始字段单列。
