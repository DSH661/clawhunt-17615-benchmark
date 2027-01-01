# 任务：#17615 医疗 EMR 跨模块功能演进（Harbor 超长程 · 专家）

> 你接手一个可运行的 v1 医疗 EMR 基线（Django 5.2 + PostgreSQL 16）：
> 患者（core）、门诊就诊（visit，含遗留收费字段 `legacy_fee`）、检验结果直接录入（labs）。
> 基线自带 **15 条遗留契约测试（L01–L15）**，全部通过。
> 本工单模拟真实医院评审：按 **三轮需求（R1 → R2 → R3）** 在既有系统上做**跨模块演进**：
> 预约挂号、处方与发药、服务端计费、检验开单、只追加审计、就诊闭环。三轮全部完成且
> **既有 legacy 契约零回归**才算完成。

## 0. 全局约定（每轮都适用）

1. **零回归**：`tests/legacy/test_contracts.py`（L01–L15）必须逐字节不变且始终全绿；
   `scripts/gen_data.py` 逐字节不变（摘要 `2ce8d288…f3f7` 冻结）。
2. **初始数据**：`scripts/seed.py` 在 v1 与新 schema 上都能运行且幂等（重复执行行数/ID 不变）：
   500 患者 / 1200 就诊 / 3000 检验 / 12 药品 / 6 检验项目 / 25 预约。
3. **错误格式**：所有错误返回 JSON `{"error": {"code": ..., "field": ...(可选), "detail": ...}}`；
   状态码：400 `invalid_parameter`、403 `forbidden`、404 `not_found`、405 `method_not_allowed`、
   409 `conflict`。未知路由 404 JSON；未知 query/body 字段一律 400 `invalid_parameter`。
4. **金额**：全部用 `Decimal` 计算并保留两位小数字符串输出（如 `"12.50"`）；
   **所有金额/价格/收费只能由服务端从目录或事件推导**，客户端提交的任何金额/价格/收费字段
   必须被拒绝（400）。
5. **角色（仅新模块的写接口）**：无用户表，调用方通过请求头 `X-EMR-Role` 声明角色：
   `admin` / `doctor` / `reception` / `pharmacist` / `lab`。缺头或角色不允许 → 403
   `forbidden`。**v1 遗留接口保持匿名可用且行为不变**；所有 `GET` 读接口匿名可用。
6. **事务与并发**：跨表写操作在单个数据库事务内完成；同一就诊上的写操作串行化
   （行锁 `SELECT … FOR UPDATE`）；重复提交/并发重复签方、重复发药、重复入院（check-in）、
   重复开同一待检项目必须恰好一次成功，其余 409，且不得产生重复收费。
7. **不引入新运行时依赖**：`requirements.txt` 仅 `Django==5.2.20`、`psycopg[binary]==3.3.11`。

## 1. v1 基线契约（不可破坏）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/healthz` | `{"status":"ok"}` |
| GET | `/api/patients` | 分页列表，`-id` 排序；响应 `{"items","page","page_size","total"}` |
| GET | `/api/patients/<id>` | 患者详情 / 404 |
| GET | `/api/visits` | 分页列表，默认 `-visit_date,-id`；`patient_id`/`year`/`order` 过滤 |
| POST | `/api/visits` | 直建就诊（匿名，语义不变）：`patient_id,visit_date,department,doctor,diagnosis_code?,note?,legacy_fee?`；201 `{"visit": VisitItem}`（键集合固定 10 个，见测试 L06）；新直建就诊为 `closed` |
| GET | `/api/visits/<id>` | `{"visit": VisitItem, "labs": [...], "lab_count": n}`（可附加 `status`/`appointment_id`/`closed_at` 顶层字段） |
| GET | `/api/visits/<id>/legacy_bill` | 原样保留：`legacy_fee` 且 `is_charged:false` |
| GET/POST | `/api/labs` | 列表/直接录入检验（flag 由参考范围自动算，客户端传 `flag` 400） |
| GET | `/api/labs/<id>` | 检验详情 |

`VisitItem` 的键集合固定为：`department, diagnosis_code, doctor, id, legacy_fee, mrn, note,
patient_id, patient_name, visit_date`（不得增减，L06 逐键断言）。

## 2. 第一轮（R1）：预约挂号 → 就诊签到联动

**评审反馈 #1（门诊部）**：预约和就诊是两张皮，签到要生成就诊并把挂号费入账。

模型：`Appointment(patient, scheduled_date, department, doctor, status, note, created_at)`，
状态 `booked → checked_in` 或 `booked → cancelled`（后两者终态）；`Visit` 增加一对一
`appointment`（可空）、`status`（`open`/`closed`，遗留行默认 `closed`）、`closed_at`。

1. `GET /api/appointments`：分页（`page`/`page_size` 1..100，默认 20），可选 `patient_id`、
   `status`（`booked`/`checked_in`/`cancelled`），按 `(-scheduled_date,-id)` 排序；响应
   `{"items":[AppointmentItem...],"page","page_size","total"}`。
2. `POST /api/appointments`（角色 `reception`/`admin`）：body
   `{patient_id, scheduled_date, department, doctor, note?}`（未知字段 400；患者不存在 404）；
   201 `{"appointment": AppointmentItem}`；写审计 `booking/create`。
3. `GET /api/appointments/<id>`：`{"appointment": AppointmentItem}` / 404。
4. `POST /api/appointments/<id>/cancel`（角色 `reception`/`admin`）：仅 `booked` 可取消；
   `checked_in` 或已 `cancelled` → 409；成功 200 `{"appointment": ...}`；写审计 `booking/cancel`。
5. **签到 → 建就诊**：`POST /api/visits` body 含 `appointment_id` 时进入签到模式（角色
   `reception`/`admin`；只允许 `appointment_id, diagnosis_code?, note?`，与直建字段混用 400）：
   - 预约不存在 404；`cancelled`/`checked_in` → 409；
   - 同一事务：预约 `booked → checked_in`；创建 `Visit`（`visit_date=scheduled_date`，
     复制 `department/doctor`，`appointment` 指向该预约，`status="open"`）；
   - 按科室挂号费表生成收费 `Charge(module="booking", source_id=appointment.id)`：
     内科 10.00 / 儿科 10.00 / 外科 15.00 / 妇产科 15.00 / 骨科 15.00 / 急诊科 20.00 /
     其他 10.00；
   - 写审计 `booking/check_in`；201 `{"visit": VisitItem, "status": "open", "registration_fee": "x.xx"}`。
6. 并发对同一预约签到只能成功一次（第二次 409），且只生成一条 booking 收费。

## 3. 第二轮（R2）：处方、发药、计费与只追加审计

**评审反馈 #2（药房 + 财务 + 信息科）**：处方金额必须由药品目录推导（防前端改价），
发药扣库存要原子；费用要能按就诊汇总；关键动作要有不可篡改的审计。

模型：`Drug(code unique, name, unit_price, stock)`；`Prescription(visit, status, signed_at,
dispensed_at, created_at)` 状态 `draft → signed → dispensed`；`PrescriptionItem(prescription,
drug, quantity, unit_price)`（同处方同药唯一）；`Charge(visit, patient_id, module, source_id,
amount, created_at)`，**唯一约束 `(module, source_id)`**、`amount >= 0` 检查约束。

1. `GET /api/drugs`、`GET /api/drugs/<id>`：目录（`unit_price` 字符串、`stock` 整数）。
2. `POST /api/visits/<vid>/prescriptions`（角色 `doctor`/`admin`）：
   body **仅** `{"items":[{"drug_code","quantity"}, ...]}`；条目带任何其他字段（如 `unit_price`、
   `price`、`amount`、`total`）→ 400；`quantity` 必须正整数；重复 `drug_code` 400；未知药品 404；
   就诊不存在 404；就诊已关闭 409；创建 `draft` 处方（条目 `unit_price` 取当前目录价），
   写审计 `rx/create`；201 `{"prescription": {...}}`（含每条 `line_total` 与 `total` 字符串）。
3. `GET /api/prescriptions/<pid>`：`{"prescription": {...}}` / 404。
4. `POST /api/prescriptions/<pid>/sign`（角色 `doctor`/`admin`；空 body/无 body）：
   仅 `draft` 可签（其余 409）；在事务内按**当前目录价**重新快照每条 `unit_price`，
   `total = Σ quantity × unit_price`，生成且仅生成一条 `Charge(module="rx", source_id=rx.id,
   amount=total)`，状态 → `signed`，写审计 `rx/sign`；200 `{"prescription": ...}`。
   重复签（含并发）409，不得重复收费。
5. `POST /api/prescriptions/<pid>/dispense`（角色 `pharmacist`/`admin`；空 body/无 body）：
   仅 `signed` 可发（`draft`/`dispensed` 409）；事务内按 `drug_id` 升序 `SELECT … FOR UPDATE`
   锁药品行，**先全部校验库存再扣减**：任一不足 → 409（`field="stock"`），整单回滚、库存与
   处方状态均不变；全部足够 → 逐项扣 `stock`，状态 → `dispensed`，写审计 `rx/dispense`；
   200 `{"prescription": ...}`。并发发同一处方只能成功一次。
6. `GET /api/visits/<vid>/bill`：由 `Charge` 与 `legacy_fee` 实时推导：
   `{"visit_id","patient_id","status","legacy_fee","registration_fee","rx_total","labs_total",
   "charges_total","total","charge_count","charges":[{"id","module","source_id","amount"}...]}`，
   全部金额两位小数字符串，`total = legacy_fee + charges_total`；`/legacy_bill` 保持不变。
7. **审计**：`AuditLog(module, action, entity, entity_id, visit_id?, details JSON, created_at)`，
   只追加：数据库触发器拒绝对 `audit_auditlog` 的 `UPDATE`/`DELETE`（迁移中创建），且不提供
   任何修改/删除接口。`GET /api/audit`：过滤 `module`/`action`/`entity`/`entity_id`/`visit_id`，
   分页 `page`/`page_size`（1..100），按 `-id` 排序，响应 `{"items","page","page_size","total"}`；
   非 GET 405。审计写入必须与业务动作同事务（动作回滚则无审计）。

## 4. 第三轮（R3）：检验开单、结果联动与就诊闭环

**评审反馈 #3（检验科 + 医务处）**：检验要能开单、按目录计价、按单录结果并自动联动收费；
就诊要能"结案"，结案后任何模块不得再改。

模型：`TestCatalog(code unique, name, unit_price, ref_low, ref_high, unit)`；
`LabOrder(visit, patient, test_code, test_name, unit_price, unit, ref_low, ref_high, status,
ordered_at, resulted_at?, cancelled_at?)`（状态 `ordered → resulted` 或 `ordered → cancelled`）；
`LabResult` 增加一对一 `order`（可空，遗留直接录入为 NULL）。

1. `GET /api/lab_tests`：检验目录（`code, name, unit_price, ref_low, ref_high, unit`）。
2. `POST /api/visits/<vid>/lab_orders`（角色 `doctor`/`admin`）：body **仅** `{"test_code": "..."}`
   （带任何价格/金额/flag/范围字段 400）；未知 `test_code` 404；就诊不存在 404；就诊已关闭
   409；同一就诊同一 `test_code` 已存在 `ordered` 状态订单 → 409（并发由部分唯一索引
   `labs_order_pending_uniq (visit_id, test_code) WHERE status='ordered'` 兜底）；
   创建 `ordered` 订单并快照目录的名称/单价/单位/参考范围，写审计 `labs/order`；
   201 `{"lab_order": {...}}`。
   `GET /api/visits/<vid>/lab_orders`：该就诊订单列表（可选 `status` 过滤），
   `{"items":[...],"total","visit_id"}`。
3. `GET /api/lab_orders/<oid>`：`{"lab_order": {...}, "result": LabResult|null}` / 404。
4. `POST /api/lab_orders/<oid>/results`（角色 `lab`/`admin`）：body **仅** `{"value_num": number}`
   （带 `flag`/`unit`/`ref_*` 等 400；非有限数 400）；订单必须为 `ordered` 且就诊 `open`，
   否则 409；按订单快照参考范围计算 `flag`（`<ref_low` → `L`，`>ref_high` → `H`，否则 `N`）；
   同事务：创建 `LabResult`（`order` 指向订单，`result_at=now`，复制名称/单位/范围/值），
   订单 → `resulted`，生成 `Charge(module="labs", source_id=order.id, amount=order.unit_price)`，
   写审计 `labs/result`；201 `{"lab_order": ..., "lab": LabResult}`。
5. `POST /api/lab_orders/<oid>/cancel`（角色 `doctor`/`admin`；空 body）：仅 `ordered` 可取消，
   → `cancelled`，不产生收费，写审计 `labs/cancel`；其余状态 409；200 `{"lab_order": ...}`。
6. `POST /api/visits/<vid>/finalize`（角色 `doctor`/`admin`；空 body）：仅 `open` 就诊可结案；
   前置条件：该就诊**所有处方均为 `dispensed`**（不存在 `draft`/`signed`）且**不存在 `ordered`
   检验订单**；否则 409（`field="prescriptions"` 或 `"lab_orders"`，`detail` 列出未完成 ID）。
   满足则 `open → closed`、写 `closed_at`，写审计 `visit/finalize`；200
   `{"visit_id","status":"closed","closed_at","legacy_fee","charges_total","total"}`。
7. **闭环约束**：就诊一旦 `closed`，对该就诊的新建处方/签方/发药/开检验单/录结果/取消订单
   全部 409；`closed` 为终态。直建就诊与遗留数据默认即 `closed`。

## 5. 权限矩阵（仅写接口；GET 均匿名）

| 操作 | 允许角色 |
|---|---|
| 创建/取消预约、签到（POST /api/visits + appointment_id） | `reception`, `admin` |
| 创建/签处方、开检验单、取消检验单、finalize | `doctor`, `admin` |
| 发药 | `pharmacist`, `admin` |
| 检验录结果 | `lab`, `admin` |
| 直建就诊（legacy POST /api/visits 无 appointment_id）、labs 直接录入 | 匿名（不变） |

缺少/非法 `X-EMR-Role` → 403 `{"error":{"code":"forbidden","field":"X-EMR-Role",...}}`。

## 6. 迁移与数据兼容

- 在 v1 数据库（已应用 0001）上直接 `manage.py migrate` 必须平滑升级：新增表/列/索引/约束/
  触发器，不删除、不改写任何遗留行；遗留就诊 `status='closed'`、`appointment IS NULL`；
  遗留检验 `order IS NULL`；行数不变。
- 反向不要求降级；但新库从零 migrate 必须一次成功（`makemigrations --check` 无未生成迁移）。
- `scripts/seed.py` 在 v1/新 schema 均可重复执行且 ID 从 1 开始稳定。

## 7. 允许 / 禁止

**允许**：在 `apps/` 下修改 core/visit/labs，新增 `booking`/`rx`/`billing`/`audit` 应用与迁移；
修改 `emr_site/settings.py`（INSTALLED_APPS）与 `emr_site/urls.py`；新增模块代码/服务层/索引/
约束/触发器；更新 README。
**禁止**：修改 `tests/legacy/test_contracts.py`、`scripts/gen_data.py`（或篡改冻结摘要）；
改变任何 v1 接口的路径、字段集合、排序、错误码（L01–L15 必须原样通过）；让客户端提交金额/
价格/flag；新增第三方依赖；用浮点计算金额；在视图里绕过事务/行锁做跨表写。

## 8. 交付物与复现

- 代码：演进后的 Django 工程（含迁移）+ `manage.py test tests.legacy -v 1` 15/15。
- 规格：本文件 `TASK.md`；基线实测与说明 `docs/BASELINE.md`；复现步骤 `docs/repro.md`。
- 参考解与判分见包内 `solution/`、`verifier/`（解题者只需交付工程代码）。
- 原生 PostgreSQL 复现：
  `python scripts/ensure_db.py` → `python manage.py migrate --noinput` → `python scripts/seed.py`
  → `python manage.py test tests.legacy -v 1` → `python manage.py runserver 127.0.0.1:8000 --noreload`。
  环境变量：`EMR_DB_HOST/EMR_DB_PORT/EMR_DB_USER/EMR_DB_PASSWORD/EMR_DB_NAME`。

## 9. 验收对照（平台 6 条）

1. Harbor 环境完整可复现：本 `TASK.md` + `task/initial` + `solution/reference` + `verifier/` +
   `environment/Dockerfile` + `solution/solve.sh` + `tests/test.sh`。
2. 参考解通过判分（verifier 全 PASS）；空提交（initial）不通过（仅 legacy 回归组通过）。
3. 变异测试：12 个单点逻辑变异体全部被 verifier 杀死（`verifier/mutation-report.json`）。
4. 里程碑 DAG + 检查点脚本及运行记录（`milestones/`）。
5. 独立模型试做 + 反作弊审计（`trial/`、`audit/`）。
6. 来源与授权：`LICENSE`（MIT + AI 训练/评测/改写授权）、`SOURCES.md`、`THIRD-PARTY.md`、
   `UNIQUENESS.md`、`rubric.json/md`。
