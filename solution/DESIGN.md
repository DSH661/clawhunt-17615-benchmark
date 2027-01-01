# 参考解设计说明（#17615 医疗 EMR 跨模块功能演进）

参考解在 v1 基线（`apps.core` / `apps.visit` / `apps.labs`，15 条遗留契约测试）之上，按
R1 → R2 → R3 三轮需求叠加 4 个新应用与 5 个演进迁移，全部写在 `solution/reference/`。
`task/initial` 与 `solution/reference` 的差异可完全由 `solution/reference-solution.patch` 重现。

## 1. 模块与文件

| 模块 | 文件 | 职责 |
|---|---|---|
| core | `apps/core/access.py` | 统一角色门：读取 `X-EMR-Role`，不在允许集合返回 403 `forbidden`（`field=X-EMR-Role`）；仅新写接口调用，legacy 接口不调用 |
| booking (R1) | `apps/booking/{models,views,migrations/0001}.py` | `Appointment`（booked→checked_in/cancelled）；列表/创建/详情/取消；`select_for_update` 行锁；审计 create/cancel |
| visit (R1/R3) | `apps/visit/{models,views,migrations/0002_evolution_r1}.py` | 新增 `appointment`(O2O)/`status`/`closed_at`；签到分支（`POST /api/visits {appointment_id}`）；`finalize`；`bill`；详情附加 status/appointment_id/closed_at；`visit_dict` 保持 10 键不变 |
| rx (R2) | `apps/rx/{models,views,migrations/0001_initial}.py` | `Drug`/`Prescription`/`PrescriptionItem`；建方只收 `drug_code/quantity`（额外字段 400）；签方按**当前**目录价重新快照并生成唯一 `rx` 收费；发药锁行、先全量校验再扣减，失败整单回滚；审计 create/sign/dispense |
| billing (R2) | `apps/billing/{models,services,migrations/0001_initial}.py` | `Charge` 统一收费台账，唯一约束 `(module, source_id)` + `CHECK amount >= 0`；`bill_summary` 按模块汇总；科室挂号费表 |
| audit (R2) | `apps/audit/{models,audit_service,views,migrations/0001_initial}.py` | `AuditLog` + `record()` 同事务写入；迁移内 `CREATE TRIGGER audit_auditlog_append_only BEFORE UPDATE OR DELETE` 拒绝改删；`GET /api/audit` 只读 |
| labs (R3) | `apps/labs/{models,views,migrations/0002_evolution_r3}.py` | `TestCatalog`、`LabOrder`（快照名称/价格/单位/参考范围，部分唯一索引 `labs_order_pending_uniq` 限定 `status='ordered'`）、`LabResult.order`（遗留直录为 NULL）；开单/列表/详情/结果/取消；结果按快照范围算 flag、按快照价生成 `labs` 收费；审计 order/result/cancel |
| urls/settings | `emr_site/urls.py`, `emr_site/settings.py` | 注册新应用与路由（含 `lab_orders/<id>/cancel`） |

## 2. 并发与一致性（根因 → 方案）

| 风险 | 根因 | 参考解方案 |
|---|---|---|
| 重复签到/双就诊/双挂号费 | 并发 POST 同时读到 `booked` | `transaction.atomic` + `Appointment.select_for_update()`；`Visit.appointment` 唯一；`Charge(module,source_id)` 唯一兜底 |
| 重复签方/双收费 | 并发 sign 同时读到 `draft` | 先锁 `Visit` 行（`select_for_update`）再锁 `Prescription` 行并复查状态；收费唯一约束兜底 |
| 发药超卖/部分扣库 | 逐项扣减中途失败 | 按 `drug_id` 升序 `select_for_update` 锁全部药品 → 先全部校验库存 → 再统一扣减；不足抛内部异常回滚整个事务并返回 409 `field=stock` |
| 结案与在途操作竞态 | finalize 与开方/开单/录结果并发 | 所有就诊写路径统一先锁 `Visit` 行并检查 `status == "open"`；finalize 持锁检查处方全 `dispensed`、无 `ordered` 检验单后置 `closed` |
| 重复开同一待检项目 | 检查-插入竞态 | 应用检查 + 部分唯一索引 `labs_order_pending_uniq (visit_id, test_code) WHERE status='ordered'` 双重保障 |
| 客户端改价/篡改金额 | 客户端传 `unit_price/amount/total/flag/ref_*` | 严格字段白名单（多一个键即 400）；金额/价格/flag/范围一律服务端从目录或订单快照推导 |

## 3. 迁移与数据兼容

- `visit/0002_evolution_r1`：只 `AddField`（`appointment` 可空、`status` 默认 `closed`、`closed_at` 可空），
  遗留就诊自动回填 `closed`/`appointment=NULL`。
- `labs/0002_evolution_r3`：`CreateModel TestCatalog/LabOrder`、`AddField LabResult.order`（可空）、
  索引与部分唯一约束；遗留检验 `order=NULL`。
- `rx/0001`、`billing/0001`、`audit/0001`：新表 + 约束 + 触发器；`audit/0001` 末尾 `RunSQL` 创建
  `audit_auditlog_forbid_mutation()` 与 `audit_auditlog_append_only` 触发器（`BEFORE UPDATE OR DELETE`，
  不拦截 `TRUNCATE` 以便 seed 维护）。
- 所有新迁移只做新增（无 Remove/Delete/Rename）；`makemigrations --check --dry-run` 输出
  `No changes detected`；v1 库升级路径由 verifier X05 实测（先 `migrate labs 0001` 灌遗留行 →
  `migrate` 全量 → 行数/默认值/新表/触发器核对）。

## 4. 计费推导规则

- `booking`：签到事务内按科室挂号费表生成一条 `Charge(module="booking", source_id=appointment.id)`：
  内科/儿科/其他 10.00，外科/妇产科/骨科 15.00，急诊科 20.00。
- `rx`：签方事务内按当前目录价重算每条明细并生成一条 `Charge(module="rx", source_id=prescription.id)`；
  发药不重复收费。
- `labs`：录结果事务内按订单快照价生成一条 `Charge(module="labs", source_id=lab_order.id)`；
  取消不收费。
- `GET /api/visits/<vid>/bill` 实时汇总 `legacy_fee + charges_total`，与 `legacy_bill`（保持
  `is_charged:false` 的原契约）完全独立。

## 5. verifier 独立性与判分

- `verifier/` 不 import 目标工程任何模块：`common.py` 负责重建独立数据库、`migrate`、双次 `seed`、
  启动 `manage.py runserver`，`checks.py` 只通过 HTTP 与直接 SQL（psycopg）断言；goldens 保存
  `tests/legacy/test_contracts.py` 与 `scripts/gen_data.py` 的逐字节副本。
- 55 项检查：legacy 9 / booking 8 / rx 10 / billing 5 / audit 3 / labs 10 / cross 10。
  参考解 55/55 PASS；空提交（initial）9/55 FAIL（仅 legacy 组通过）。
- 判别：ALT（raw-SQL 账单聚合 + raw cursor 审计写入 + META 角色门，行为等价）55/55 PASS；
  S1–S8（信任客户端价、去角色门、非原子发药、finalize 跳前置、账单漏模块、去审计触发器、
  客户端 flag 且不计费、去 closed 守卫）各自 FAIL 且命中 must_fail。
- 变异：12 个单点逻辑变异体（M01–M12）全部被 verifier 杀死。
