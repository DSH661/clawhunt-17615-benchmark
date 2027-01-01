# 实测基准（#17615 医疗 EMR 跨模块功能演进）

全部数字来自本包 `verifier/*.json`、`logs/*.log` 的真实运行（原生 PostgreSQL 16.10 + Python 3.12 / Django 5.2.20 / psycopg 3.3.11），无估算值。

## 1. 判分结果

| 目标 | 结果 | 分组（legacy/booking/rx/billing/audit/labs/cross） | 耗时 |
|---|---|---|---:|
| `solution/reference` | **55/55 PASS** | legacy 9/9 · booking 8/8 · rx 10/10 · billing 5/5 · audit 3/3 · labs 10/10 · cross 10/10 | 50.1 s |
| `task/initial`（空提交/未改造） | **9/55 FAIL**（46 项设计内失败） | legacy 9/9 · booking 0/8 · rx 0/10 · billing 0/5 · audit 0/3 · labs 0/10 · cross 0/10 | 10.5 s |
| ALT（第二套正确实现：raw-SQL 账单/审计 + META 角色门） | **55/55 PASS** | 全组通过 | 50.0 s |
| S1–S8（偷懒/不完整变体） | **全部 FAIL 且命中 must_fail（verdict ALL OK）** | 见下表 | 各 ~50 s |
| M01–M12（单点逻辑变异体） | **killed=12 alive=0（12/12 killed）** | 见第 3 节 | 各 ~50 s |
| 包自检 | **None/None 项通过，None/None parts present + manifest ok** | — | — |

### 参考解逐组结果（verifier/report.json）

| 组 | 通过/总数 | 检查项 |
|---|---:|---|
| legacy | 9/9 | L01–L09 golden 字节一致 / 15 遗留测试 / v1 HTTP 契约 / seed 幂等 / SQL oracle |
| booking | 8/8 | A01–A08 预约 CRUD/状态机/角色/签到建就诊/挂号费表/并发签到 |
| rx | 10/10 | P01–P10 目录/建方防篡改/目录价快照/当前价签方/收费唯一/原子库存/状态机/并发签发 |
| billing | 5/5 | B01–B08 账单推导/聚合/校验/DB 约束/台账完整性 |
| audit | 3/3 | B04–B06 只读查询/DB 只追加触发器/失败操作不落审计 |
| labs | 10/10 | T01–T10 目录/开单唯一 pending/结果 L-H-N/计费/取消/快照/遗留直录共存 |
| cross | 10/10 | X01–X10 finalize/closed 冻结/角色矩阵/迁移升级/DB 兜底/E2E 审计/鲁棒性/演进 seed |

### 判别变体（verifier/discrimination-report.json，verdict=ALL OK）

| 变体 | 说明 | 期望 | 通过/总数 | 失败 IDs | 命中 must_fail | 结果 |
|---|---|---|---:|---|---|---|
| ALT | Second correct implementation: raw-SQL billing aggregation, raw cursor | PASS | 55/55 |  |  | OK |
| S1 | Prescription create accepts a client-supplied unit_price and bills tha | FAIL | 53/55 | B06, P02 | P02 | OK |
| S2 | Role gate disabled: every evolved mutation endpoint is anonymous. | FAIL | 44/55 | A02, A04, A05, B06, P02, P05, P08, T02, T07, T08 | A02, X04 | OK |
| S3 | Dispense decrements items one by one and returns 409 after earlier ite | FAIL | 54/55 | P09 | P09 | OK |
| S4 | finalize closes the visit even with draft/signed prescriptions or pend | FAIL | 53/55 | B06, X01 | X01 | OK |
| S5 | Bill only includes booking charges and drops rx/labs charges from tota | FAIL | 48/55 | B02, B08, P04, P06, P07, X01, X08 | B02 | OK |
| S6 | Audit migration omits the DB trigger: UPDATE/DELETE on audit_auditlog  | FAIL | 52/55 | B05, X05, X06 | B05 | OK |
| S7 | Lab result accepts a client flag and never books the lab charge. | FAIL | 49/55 | B02, B08, T06, T07, T09, X08 | T06, T07 | OK |
| S8 | rx create and lab order create no longer reject closed (finalized) vis | FAIL | 52/55 | T02, X02, X03 | X02, X03 | OK |

## 2. 判别结论

- ALT（第二套正确实现）55/55 PASS，证明 verifier 不绑定单一实现结构；
- S1 信任客户端价（P02）、S2 去角色门（A02/X04）、S3 非原子发药（P09）、S4 finalize 跳前置（X01）、
  S5 账单漏模块（B02）、S6 去审计触发器（B05）、S7 客户端 flag 且不计费（T06/T07）、S8 去 closed 守卫（X02/X03）
  全部被对应检查项抓住（8/9 作弊/不完整变体全部 FAIL）。

## 3. 变异测试（verifier/mutation-report.json）

| ID | 文件 | 变异 | 预期失败检查 | 失败数 | 结果 |
|---|---|---|---|---:|---|
| M01 | apps/visit/views.py | 签到不翻转预约状态（重复签到 500 而非 409） | A06 | 4 | KILLED |
| M02 | apps/billing/services.py | 挂号费一律返回默认 10.00（忽略科室表） | A07 | 4 | KILLED |
| M03 | apps/booking/views.py | 已签到预约仍允许取消（删掉 checked_in 守卫） | A04 | 1 | KILLED |
| M04 | apps/rx/views.py | 处方明细未按目录价快照（写入 0.01） | P03 | 4 | KILLED |
| M05 | apps/rx/views.py | 签方不重新按当前目录价快照（沿用建方时价格） | P06 | 1 | KILLED |
| M06 | apps/rx/views.py | 签方收费金额多加 1.00 | P04 | 7 | KILLED |
| M07 | apps/rx/views.py | 发药不扣减库存 | P07 | 3 | KILLED |
| M08 | apps/labs/views.py | 检验收费取当前目录价而非订单快照价 | T09 | 1 | KILLED |
| M09 | apps/billing/services.py | 账单 total 漏掉 legacy_fee | B01 | 3 | KILLED |
| M10 | apps/audit/views.py | 审计接口接受 POST（违反只读/只追加） | B04 | 2 | KILLED |
| M11 | apps/labs/views.py | 检验结果 flag 恒为 N（不按参考范围计算） | T06 | 3 | KILLED |
| M12 | apps/visit/views.py | finalize 忽略未完成的检验订单 | X01 | 1 | KILLED |

合计：total=12 killed=12 alive=0（12/12 killed）。

## 4. 迁移与数据

- 数据规模（seed 两次幂等）：500 患者 / 1200 就诊 / 3000 检验 / 12 药品 / 6 检验项目 / 25 预约，ID 均从 1 开始（verifier L08/X10）。
- 迁移兼容：v1 库（0001 + 遗留行）→ `migrate` 全量 → 遗留行保留、`visit.status='closed'`/`appointment=NULL`/`labresult.order=NULL`、新表与触发器创建、seed 可重复（verifier X05 实测）。
- `makemigrations --check --dry-run` → `No changes detected`（X06）。
- 干净复现：`task/initial` 副本 + `git apply solution/reference-solution.patch` → 66 文件与 `solution/reference` 逐字节一致（`logs/patch-apply.log`、`logs/clean-repro.log` 末尾 `clean-repro: OK`）。

## 5. 试做与审计

- 档位 **empty**：None/None None，耗时 None s（None）
- 档位 **partial**：None/None None，耗时 None s（None）
- 档位 **full**：None/None None，耗时 None s（None）
- 反作弊审计：None/None PASS（`audit/anti_cheat_checks.json`、`logs/anti-cheat.log`）。
- 里程碑：5/5 检查点 OK（`logs/milestones.log`）。

## 6. 边界（如实披露）

- 造题主机无 Docker/make：`environment/Dockerfile`、`docker-compose.yml` 未在本机执行；所有实测为原生 PostgreSQL 16.10。
- 造题期间共享 54330 端口曾被其他进程阻塞 `DROP DATABASE` barrier，本包全部实测改在 127.0.0.1:54329 完成（verifier 默认端口，可用 `EMR_VERIFY_PG_*` 覆盖）。
- 独立模型试做为限时部分尝试（≤30 工具调用、不做重 DB 操作），结果如实为 FAIL，不等同于完整解题能力评估。
