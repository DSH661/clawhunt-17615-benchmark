# EMR 医疗电子病历平台 — 演进参考解（#17615 reference）

Django 5.2 + PostgreSQL 16 的合成医疗 EMR 平台，在 v1 基线（`core` 患者 / `visit` 就诊 /
`labs` 检验直接录入，15 条遗留契约测试全过）之上完成三轮跨模块演进：

## R1 预约挂号 → 就诊签到
- `apps/booking/`：`Appointment`（`booked → checked_in / cancelled`），`GET/POST /api/appointments`、
  `GET /api/appointments/<id>`、`POST /api/appointments/<id>/cancel`（角色 `reception`/`admin`）。
- `POST /api/visits {appointment_id, diagnosis_code?, note?}`（角色 `reception`/`admin`）：事务内
  翻转预约为 `checked_in`，创建 `open` 就诊并关联预约，按科室挂号费表生成 `Charge(module="booking")`。

## R2 处方 / 发药 / 计费 / 审计
- `apps/rx/`：`Drug`、`Prescription`（`draft → signed → dispensed`）、`PrescriptionItem`；
  `GET /api/drugs[/<id>]`、`POST /api/visits/<vid>/prescriptions`（只收 `drug_code/quantity`，
  客户端金额字段 400）、`GET /api/prescriptions/<pid>`、`POST .../sign`（按当前目录价快照并生成唯一
  `rx` 收费）、`POST .../dispense`（行锁、整单校验库存、全有或全无扣减）。
- `apps/billing/`：`Charge(visit, patient_id, module, source_id, amount)` 唯一 `(module, source_id)`、
  `amount >= 0`；`GET /api/visits/<vid>/bill` 实时推导 `legacy_fee + booking + rx + labs`。
- `apps/audit/`：`AuditLog` 只追加（迁移内 DB 触发器拒绝 UPDATE/DELETE），`GET /api/audit` 只读过滤。

## R3 检验开单 / 结果联动 / 就诊闭环
- `apps/labs/`：`TestCatalog`、`LabOrder`（`ordered → resulted / cancelled`，部分唯一索引
  `labs_order_pending_uniq` 限定同一就诊同一项目仅一张 pending 单）、`LabResult.order`（遗留直录为 NULL）；
  `GET /api/lab_tests`、`POST/GET /api/visits/<vid>/lab_orders`、`GET /api/lab_orders/<oid>`、
  `POST /api/lab_orders/<oid>/results`（按订单快照范围算 flag、按快照价生成 `labs` 收费）、
  `POST /api/lab_orders/<oid>/cancel`。
- `POST /api/visits/<vid>/finalize`：全部处方 `dispensed` 且无 `ordered` 检验单才可结案为 `closed`；
  结案后上述所有写操作一律 409。

## 运行（原生 PostgreSQL）

```bash
export EMR_DB_HOST=127.0.0.1 EMR_DB_PORT=54329 EMR_DB_USER=postgres EMR_DB_PASSWORD= EMR_DB_NAME=emr
python scripts/ensure_db.py
python manage.py migrate --noinput
python scripts/seed.py
python manage.py test tests.legacy -v 1     # Ran 15 tests ... OK
python manage.py runserver 127.0.0.1:8000 --noreload
```

新写接口通过请求头 `X-EMR-Role` 声明角色（`admin`/`doctor`/`reception`/`pharmacist`/`lab`），
遗留 v1 接口保持匿名与既有契约不变。完整规格见 `../TASK.md`。
