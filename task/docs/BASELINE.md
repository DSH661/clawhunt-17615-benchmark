# 基线实测（task/initial，原生 PostgreSQL 16.10）— #17615

## 1. 运行环境与复现结果

| 项目 | 实测值 |
|---|---|
| Python / Django / psycopg | 3.12（venv312） / 5.2.20 / 3.3.11 |
| PostgreSQL | 16.10，原生实例 127.0.0.1:54329（user=postgres，trust） |
| 迁移 | `manage.py migrate --noinput`：core 0001 / visit 0001 / labs 0001 全部 OK |
| 种子 | `scripts/seed.py`：patients=500 visits=1200 labs=3000（digest `2ce8d288…f3f7`，`gen_data.py --check` 通过） |
| 遗留契约测试 | `manage.py test tests.legacy -v 1` → **Ran 15 tests … OK（15/15）** |
| 空提交判分（verifier） | `task/initial` → **9/55 PASS，46 FAIL**（仅 legacy 组 L01–L09 通过；R1/R2/R3 全部 0 分） |
| 参考解判分（verifier） | `solution/reference` → **55/55 PASS，0 FAIL**（实测耗时约 49 s） |

> 种子脚本对重复执行做了 `TRUNCATE … RESTART IDENTITY CASCADE` 处理：连续执行两次后
> 各表计数仍为 500/1200/3000，ID 仍从 1 开始（verifier 的 L08/X10 实测）。

## 2. v1 基线模块与 schema 缺口

| 模块 | 现有模型/接口 | 演进缺口（R1–R3） |
|---|---|---|
| `apps/core` | `Patient`；`GET /api/patients`、`GET /api/patients/<id>` | 无角色/权限概念（新写接口需要 `X-EMR-Role`） |
| `apps/visit` | `Visit(patient, visit_date, department, doctor, diagnosis_code, note, legacy_fee)`；列表/详情/直建/`legacy_bill` | 无预约关联、无 `open/closed` 生命周期、无结案、无账单聚合 |
| `apps/labs` | `LabResult`（flag 由参考范围计算）；`GET/POST /api/labs`、`GET /api/labs/<id>` | 无检验目录、无开单/订单状态机、无按单计价与结果回填、无 `LabResult.order` |
| （缺失）booking | — | 预约状态机 `booked → checked_in / cancelled`、签到建就诊、挂号费 |
| （缺失）rx | — | 药品目录、处方 `draft → signed → dispensed`、防篡改计价、原子扣库存 |
| （缺失）billing | — | `Charge` 统一收费台账（唯一来源 + 非负约束）、账单实时推导 |
| （缺失）audit | — | 只追加审计（DB 触发器拒绝 UPDATE/DELETE）、`GET /api/audit` |

## 3. 基线契约要点（由 15 条测试钉死）

- `VisitItem` 键集合固定 10 个：`department, diagnosis_code, doctor, id, legacy_fee, mrn,
  note, patient_id, patient_name, visit_date`（L06 逐键断言；演进后直建响应仍保持）。
- `POST /api/visits` 直建保持匿名、字段与校验不变；`legacy_bill` 恒为 `is_charged:false`。
- `GET /api/labs` 的 `flag` 只由服务端按参考范围计算，客户端传 `flag` 必须 400（L12）。
- 未知路由/方法返回 JSON 404/405；分页 `page_size` 上限 100（L13/L14/L15）。
- `tests/legacy/test_contracts.py` 与 `scripts/gen_data.py` 必须逐字节不变（golden 哈希核对）。

## 4. 判分分组（55 项）

| 组 | 数量 | 关注点 |
|---|---|---|
| legacy | 9 | golden 字节一致、15 条遗留测试、v1 HTTP 契约、seed 幂等、SQL oracle 对账 |
| booking | 8 | 预约 CRUD/状态机/角色、签到建就诊、挂号费表、并发签到 |
| rx | 10 | 目录、建方防篡改、签方快照当前价、发药原子库存、状态机、并发签/发 |
| billing | 5 | 账单推导/聚合、校验、Charge 唯一与非负约束、台账完整性 |
| audit | 3 | 只读查询/过滤、DB 级只追加、失败操作不落审计 |
| labs | 10 | 目录、开单去重、结果 L/H/N、取消、快照、遗留直录共存 |
| cross | 10 | finalize 前置条件、closed 终态不可变、权限矩阵、迁移升级、DB 兜底、E2E 审计、方法/JSON 鲁棒性、演进种子 |
