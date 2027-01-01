# TRIAL — 试做记录（#17615 医疗 EMR 跨模块功能演进）

## 1. 三档脚本化试做（均由独立 55 项 verifier 在真实 PostgreSQL 16.10 判分）

| 档位 | 说明 | 结果 | 通过/总数 | 耗时 | 失败 ID（前 12 个） |
|---|---|---|---:|---:|---|
| empty | untouched task/initial v1 baseline (no evolution implemented) | FAIL | 9/55 | 10.5 s | A01, A02, A03, A04, A05, A06, A07, A08, B01, B02, B03, B04, B05, B06, B07, B08, P01, P02, P03, P04, P05, P06, P07, P08, P09, P10, T01, T02, T03, T04, T05, T06, T07, T08, T09, T10,  |
| partial | strongest shortcut variant S3 (non-atomic-dispense) — closest incomplete implementation | FAIL | 54/55 | 50.9 s | P09 |
| full | reference solution (R1+R2+R3 complete) | PASS | 55/55 | 50.1 s |  |

- empty：v1 基线只通过 legacy 组 L01–L09（9/55），R1/R2/R3 全部失败——空提交不通过。
- partial：挑选判别中通过数最高的偷懒变体作为“最接近正确但不完整”的档位，它仍然 FAIL。
- full：参考解 55/55 PASS。

## 2. 独立模型试做（新会话，只给 TASK.md + task/initial）

- 会话/模型：`ses_d2df27756ffeOR6c7vEWc8MQuC` / `opencode-go/deepseek-v4.1-flash#max`；执行方式：independent subagent session (fresh context) in sandbox with TASK.md + task/initial only; bounded prompt <=30 tool calls
- 范围与限制：Time-boxed independent attempt: model was asked to implement as much of R1->R2->R3 as possible within ~15 min / <=30 tool calls and to skip servers/heavy PostgreSQL operations; only the sandbox workspace was scored.
- 模型改动文件数：34；耗时：48.0 s
- 独立判分：**44/55 FAIL**（failed=11，失败 ID：A01, A02, A03, B05, B07, P03, T01, X05, X06, X07, X08）
- 结论：如实记录——该次试做未完成全部三轮需求，verifier 判 FAIL；详见 `trial/model-trial/` 与 `trial/TRIAL.md`。

## 3. 反作弊

- 见 `audit/ANTI_CHEAT.md` 与 `audit/anti_cheat_checks.json`；试做工作区的遗留测试/gen_data 未改、依赖未增、无答案/判分器路径引用。
