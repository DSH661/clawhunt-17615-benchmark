# 时间戳记录（timestamps）— #17615

| 阶段 | 完成时间 (UTC) | 距上一阶段 (s) | 产物 | 说明 |
|---|---|---:|---|---|
| M1_initial_baseline | 2027-01-01T16:11:45Z | 0.0 | `task/initial/scripts/seed.py` | v1 基线（initial）补全并 15/15 遗留测试通过；seed 幂等修复 |
| M1_spec_docs | 2027-01-01T16:16:04Z | 259.0 | `task/docs/changes.md` | TASK.md + docs/{BASELINE,changes,repro}.md 完成 |
| M2_R1_booking_visit | 2027-01-01T15:59:03Z | -1021.6 | `solution/reference/apps/visit/views.py` | R1 booking + 签到/挂号费/finalize/bill（visit views/models/migration） |
| M3_R2_rx_billing_audit | 2027-01-01T15:58:20Z | -42.4 | `solution/reference/apps/billing/services.py` | R2 rx/billing/audit 模块与迁移（触发器/约束） |
| M4_R3_labs_finalize | 2027-01-01T16:00:17Z | 116.5 | `solution/reference/apps/labs/migrations/0002_evolution_r3.py` | R3 labs 目录/开单/结果/取消 + 迁移 0002 |
| V_verifier | 2027-01-01T16:35:20Z | 2103.1 | `verifier/report.json` | 55 项独立黑盒 verifier 完成，reference 55/55 PASS，initial 9/55 |
| V_discrimination | 2027-01-01T16:24:18Z | -662.3 | `verifier/discrimination-report.json` | 9 变体判别（ALT + S1-S8）完成 |
| V_mutation | 2027-01-01T16:34:00Z | 582.6 | `verifier/mutation-report.json` | 12 逻辑变异体全部 killed |
| D_docs_tools | 2027-01-01T16:17:56Z | -964.0 | `rubric.json` | DESIGN/BENCHMARKS/README/LICENSE/SOURCES/THIRD-PARTY/UNIQUENESS/rubric/tools 完成 |
| D_milestones | 2027-01-01T16:18:16Z | 20.2 | `milestones/checkpoints/checkpoint_m5.py` | 里程碑 M1-M5 + DAG + 5 检查点脚本 |
| D_trial_audit | 2027-01-01T16:59:26Z | 2469.8 | `trial/trial.json` | 模型试做 + 反作弊审计记录 |
| D_patch | 2027-01-01T16:20:11Z | -2355.4 | `solution/reference-solution.patch` | reference-solution.patch + solve.sh/test.sh/task.toml/instruction.md |

## 有意等待（秒）
- verifier 启动 runserver 后轮询 /healthz：每次约 0.3–0.8 s；
- `build/pg.lock` 目录锁：重任务（reference/initial verifier、discrimination、mutation）串行执行，等待时间取决于其他订单；
- 模型试做独立会话耗时：见 `trial/trial.json`（如完成）。

> 说明：时间戳来自真实文件 mtime（UTC），未手工编造；构建会话跨 2027-01-01/02。
