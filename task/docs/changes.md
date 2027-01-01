# 变更条目（R1–R3）与验收对照 — #17615

## 变更清单

| 编号 | 轮次 | 变更 | 验收信号（verifier 组） |
|---|---|---|---|
| C1 | R1 | 新增 `apps.booking`：`Appointment`（booked/checked_in/cancelled）+ `GET/POST /api/appointments`、`GET /api/appointments/<id>`、`POST /api/appointments/<id>/cancel`；写审计 `booking/create`、`booking/cancel` | A01–A04 |
| C2 | R1 | `Visit` 增加 `appointment`（OneToOne, NULL）、`status`（默认 closed）、`closed_at`（迁移 `visit/0002_evolution_r1`）；`POST /api/visits {appointment_id,...}` 签到建 open 就诊、翻转预约为 checked_in、按科室表生成 `booking` 收费、审计 `booking/check_in` | A05–A08、X05 |
| C3 | R2 | 新增 `apps.rx`：`Drug`、`Prescription`（draft/signed/dispensed）、`PrescriptionItem`；`GET /api/drugs[/id]`、`POST /api/visits/<vid>/prescriptions`、`GET /api/prescriptions/<pid>`、`POST /api/prescriptions/<pid>/sign|dispense`；行锁 + 状态机 + 库存全有或全无；审计 `rx/create|sign|dispense` | P01–P10 |
| C4 | R2 | 新增 `apps.billing`：`Charge(visit, patient_id, module, source_id, amount)`，唯一 `(module, source_id)`、`amount >= 0`；`GET /api/visits/<vid>/bill` 实时推导（挂号/处方/检验/legacy_fee） | B01–B03、B07–B08 |
| C5 | R2 | 新增 `apps.audit`：`AuditLog` + `audit_service.record` + `GET /api/audit`；迁移中创建 `BEFORE UPDATE OR DELETE` 触发器拒绝篡改 | B04–B06、X08 |
| C6 | R3 | 新增检验目录/订单（`labs/0002_evolution_r3`）：`TestCatalog`、`LabOrder`（ordered/resulted/cancelled，部分唯一索引 `labs_order_pending_uniq`）、`LabResult.order`；`GET /api/lab_tests`、`POST/GET /api/visits/<vid>/lab_orders`、`GET /api/lab_orders/<oid>`、`POST /api/lab_orders/<oid>/results|cancel`；按快照范围算 flag、按快照价生成 `labs` 收费；审计 `labs/order|result|cancel` | T01–T10 |
| C7 | R3 | 就诊闭环：`POST /api/visits/<vid>/finalize`（全部处方 dispensed、无 ordered 检验单才可结案）→ closed；closed 后所有模块写操作 409；审计 `visit/finalize` | X01–X03、X09 |
| C8 | 全程 | 角色门（`X-EMR-Role`）、权限矩阵、遗留接口保持匿名与契约不变、迁移平滑升级、seed 幂等 | X04–X07、X10、L01–L09 |

## 平台 6 条验收对照

1. **Harbor 环境完整可复现**：`task/TASK.md` + `task/docs/{BASELINE,changes,repro}.md` + `task/initial/`（v1 基线，15/15）+ `solution/reference/`（参考解，55/55）+ `verifier/`（55 项独立黑盒判分）+ `environment/Dockerfile` + `solution/solve.sh` + `tests/test.sh` + `task.toml` + `instruction.md`；全部在原生 PostgreSQL 16.10 实测（无 Docker 环境，Dockerfile 未在本机执行，已如实披露）。
2. **参考解通过、空提交不通过**：`verifier/report.json` 55/55 PASS；`verifier/starter-report.json` 9/55 FAIL（46 项设计内失败，仅 legacy 组通过）；初始→参考仅经 `reference-solution.patch` 应用（`logs/patch-apply.log` / `logs/clean-repro.log`）。
3. **变异测试**：`tools/mutate_tests.py` 12 个单点逻辑变异体 → `verifier/mutation-report.json`：killed=12 / alive=0（每个变异体都在其预期检查项上失败）。
4. **里程碑拆解 + 依赖图 + 检查点**：`milestones/milestones.md`（M1–M5 表 + DAG）、`milestones/milestones.json`、`milestones/checkpoints/checkpoint_m1..m5.py`，`logs/milestones.log` 记录 5/5 通过。
5. **模型试做 + 反作弊审计**：`trial/TRIAL.md`、`trial/trial.json`、`trial/model-trial/`（独立会话试做记录，只给题面+initial；如实记录结果）+ `audit/ANTI_CHEAT.md`、`audit/anti_cheat_checks.json` + `logs/trial.log`。
6. **来源与授权**：`LICENSE`（MIT + 中英文 AI 训练/评测/改写授权）、`SOURCES.md`（原创 + 合成数据，无真实数据/凭证/PII）、`THIRD-PARTY.md`（仅 Django/psycopg/PostgreSQL，许可证齐全）、`UNIQUENESS.md`、`rubric.json` / `rubric.md`。
