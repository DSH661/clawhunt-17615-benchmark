# Harbor 任务指令（#17615 医疗 EMR 跨模块功能演进）

你的工作区（默认 `/workspace`）是医疗 EMR 平台的 **v1 基线**（Django 5.2 + psycopg 3 + PostgreSQL 16）：
`core` 患者、`visit` 门诊就诊（含 `legacy_fee`）、`labs` 检验直接录入；自带 15 条遗留契约测试并全部通过。

目标：在**不破坏既有 HTTP 契约与 15 条遗留测试（L01–L15）**的前提下，完成三轮跨模块演进，
使独立 verifier 的 55 项检查全部通过（目标 55/55）：

1. 阅读 `task/TASK.md`、`task/docs/BASELINE.md`、`task/docs/changes.md`、`task/docs/repro.md`。
2. 复现基线：`scripts/ensure_db.py` → `manage.py migrate --noinput` → `scripts/seed.py`
   → `manage.py test tests.legacy -v 1`（15/15）。
3. 完成演进（严格按 TASK.md 第 2–4 节）：
   - **R1 预约挂号**：`apps.booking`（Appointment 状态机、角色 `X-EMR-Role`）、`POST /api/visits {appointment_id}`
     签到建 open 就诊并按科室表生成 `booking` 收费；
   - **R2 处方/发药/计费/审计**：`apps.rx`（目录价防篡改、draft→signed→dispensed、当前价签方快照、
     `SELECT … FOR UPDATE` 原子扣库存）、`apps.billing`（Charge 唯一 `(module,source_id)`、非负约束、
     `GET /api/visits/<vid>/bill`）、`apps.audit`（只追加表 + DB 触发器拒绝 UPDATE/DELETE、`GET /api/audit`）；
   - **R3 检验扩展与就诊闭环**：`labs` 增加 `TestCatalog`/`LabOrder`/`LabResult.order` 与开单/结果/取消接口
     （部分唯一索引 `labs_order_pending_uniq`、订单快照价/范围、结果计费）、`POST /api/visits/<vid>/finalize`
     （全部处方 dispensed 且无 pending 检验单才可结案；closed 后所有模块写操作 409）。
4. 约束：不新增运行时依赖；金额用 Decimal 且只能服务端推导；`tests/legacy/test_contracts.py` 与
   `scripts/gen_data.py` 逐字节不变；迁移必须可在已有 v1 数据上平滑升级（只增不删）。
5. 自检命令（在包根或工作区）：
   - `python verifier/run_verifier.py --target solution/reference --label reference --out verifier/report.json`（55/55 PASS）
   - `python verifier/run_verifier.py --target task/initial --label initial --out verifier/starter-report.json`（9/55 FAIL）
   - `python verifier/check_discrimination.py`（ALT 55/55；S1–S8 各自 FAIL 命中 must_fail）
   - `python tools/mutate_tests.py`（12 变异体 killed=12 alive=0）
   - `python tools/check_package.py --no-write`（4/4 parts present + manifest ok）

离线环境、无外部服务/凭证；PostgreSQL 16 通过 `EMR_DB_HOST/PORT/USER/PASSWORD/NAME` 配置。
Verdict 以 `tests/test.sh`（调用 `verifier/run_verifier.py --target ${TARGET:-/workspace}`）为准。
