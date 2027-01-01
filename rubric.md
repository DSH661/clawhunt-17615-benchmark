# 评分细则（rubric）— #17615 医疗 EMR 跨模块功能演进

所有条目均为 **是/否** 二值判定：满足判据判「是」，否则判「否」；无部分分。
类别：视觉（交付物可得性与表达） / 功能（行为契约） / 定量（可计数/可复现实测）。

| ID | 类别 | 判据（是/否） | 判定方法 | 证据 |
|---|---|---|---|---|
| R01 | 视觉 | 题包四件套目录（task/solution/verifier/docs+provenance）是否齐全且层级清晰？ | 目录树核对 + tools/check_package.py 4/4 parts | package-report.json 4/4；README.md 包结构表 |
| R02 | 视觉 | task/TASK.md 是否以统一格式（背景/每轮需求/权限矩阵/允许禁止/验收）组织且长度 > 8000 字符？ | 文本长度与关键小节关键词检查 | task/TASK.md（约 12KB，含 R1/R2/R3 小节） |
| R03 | 视觉 | 全部错误响应是否统一为 JSON {"error":{"code","field"?,"detail"}} 且不使用 HTML 错误页？ | verifier 全部 4xx 断言 + expect_err 辅助 | verifier/checks.py 55 项中所有负向用例 |
| R04 | 视觉 | reference README 是否包含 R1/R2/R3 概览与一分钟运行命令？ | README 字数与关键词（R1/R2/R3）检查 | solution/reference/README.md |
| R05 | 视觉 | docs/BASELINE.md、docs/changes.md、docs/repro.md 是否可读且含真实实测数字？ | check_package T2 关键词（15/15、55/55、9/55、500/1200/3000） | task/docs/*.md |
| R06 | 视觉 | LICENSE/SOURCES/THIRD-PARTY/UNIQUENESS 是否齐全且在包根可读？ | check_package provenance 文件存在与内容检查 | pkg 根目录 4 个文件 |
| F01 | 功能 | 15 条遗留契约测试（tests/legacy/test_contracts.py）是否逐字节不变且全部通过？ | L01 golden sha256 + L03 manage.py test | logs/legacy-tests.log；verifier/report.json L01/L03 |
| F02 | 功能 | scripts/gen_data.py 是否逐字节不变且冻结摘要 --check 通过？ | L02 golden sha256 + --check | verifier/goldens/gen_data.py |
| F03 | 功能 | v1 既有 HTTP 接口（patients/visits/labs/legacy_bill）是否行为不变（字段/排序/分页/404/405）？ | L04–L09 HTTP + 独立 SQL oracle | verifier/report.json legacy 9/9 |
| F04 | 功能 | 预约 R1 是否实现列表/创建/详情/取消及 booked→checked_in/cancelled 状态机？ | A01–A04 + 角色矩阵 | apps/booking/views.py；verifier A 组 |
| F05 | 功能 | 签到是否原子创建 open 就诊、翻转预约状态并按科室表生成唯一 booking 收费？ | A05–A08（含并发签到 201/409 与单条收费） | verifier A05/A07/A08 |
| F06 | 功能 | 发药是否在单事务内按 drug_id 锁行、整单校验库存、全有或全无扣减？ | P07/P09（不足时库存与状态均不变）+ P10 并发 | verifier P07/P09/P10 |
| F07 | 功能 | 处方建方是否拒绝客户端金额字段且明细单价只取目录价？ | P02/P03（unit_price/price/amount/total 额外字段 400） | verifier P02/P03 |
| F08 | 功能 | 签方是否仅 draft 可签、按当前目录价重新快照并仅生成一条 rx 收费？ | P04–P06（改价后按新价计费、重复签 409、单条 Charge） | verifier P04/P05/P06 |
| F09 | 功能 | 发药是否仅 signed 可发、draft/dispensed 409 且仅扣一次库存？ | P07/P08 + P10 并发发药 | verifier P07/P08/P10 |
| F10 | 功能 | 账单是否由 Charge 与 legacy_fee 实时推导并按模块汇总？ | B01–B03/B08（booking/rx/labs 聚合、legacy_bill 兼容） | verifier B01/B02/B08 |
| F11 | 功能 | Charge 是否有唯一 (module, source_id) 与非负金额的数据库级约束？ | B07 直接 SQL 违反约束 + pg_constraint 名称核对 | verifier B07；billing_charge_unique_source / billing_charge_amount_nonneg |
| F12 | 功能 | 审计是否只追加（DB 触发器拒绝 UPDATE/DELETE）且 GET /api/audit 只读过滤正确？ | B04/B05/B06 + X08 端到端审计序列 | verifier B04/B05/B06/X08 |
| F13 | 功能 | 检验开单是否创建目录快照、拒绝客户端价格、限制同就诊同项目仅一张 pending 单（DB 部分唯一索引兜底）？ | T02/T03 + X07 部分唯一索引 | verifier T02/T03/X07 |
| F14 | 功能 | 检验结果是否仅由已开单进入、按订单快照范围算 L/H/N、按快照价生成 labs 收费且不可重复录？ | T05–T07/T09 + T10 遗留直录共存 | verifier T05/T06/T07/T09/T10 |
| F15 | 功能 | finalize 是否要求所有处方 dispensed 且无 ordered 检验单才可结案，closed 后所有模块写操作 409？ | X01/X02/X03 | verifier X01/X02/X03 |
| F16 | 功能 | 新写接口是否遵守 X-EMR-Role 权限矩阵且遗留接口保持匿名？ | X04（10 个端点 × 缺角色/错角色 403）+ A02/P02/P05/P08/T02/T07/T08 | verifier X04 等 |
| Q01 | 定量 | 参考解 verifier 是否 55/55 全部通过（failed=0）？ | verifier/run_verifier.py --target solution/reference | verifier/report.json summary 55/55 |
| Q02 | 定量 | 空提交（task/initial）是否仅通过 legacy 组 9/9、合计 9/55（46 项设计内失败）？ | verifier/run_verifier.py --target task/initial | verifier/starter-report.json summary 9/55 |
| Q03 | 定量 | 判别测试是否 ALT 55/55 PASS 且 S1–S8 全部 FAIL 并命中各自 must_fail？ | verifier/check_discrimination.py | verifier/discrimination-report.json verdict ALL OK |
| Q04 | 定量 | 变异测试是否 12/12 killed、alive=0？ | tools/mutate_tests.py | verifier/mutation-report.json killed=12 alive=0 |
| Q05 | 定量 | 种子数据规模是否精确为 500 患者 / 1200 就诊 / 3000 检验 / 12 药品 / 6 检验项目 / 25 预约且重复 seed 幂等？ | L08/X10（两次 seed 后计数与 ID 1..N 核对） | verifier/report.json L08/X10 |
| Q06 | 定量 | 5 个里程碑检查点是否全部可执行且 5/5 通过？ | milestones/run_all.py | logs/milestones.log 5/5 |
| Q07 | 定量 | 包自检是否 4/4 parts present 且 manifest ok？ | tools/check_package.py --no-write | logs/check_package.log、MANIFEST.sha256 |
| Q08 | 定量 | verifier 是否独立黑盒（不 import 目标 apps/emr_site，仅 HTTP + psycopg）？ | 源码扫描 + 运行方式检查 | verifier/{checks,common,run_verifier}.py |
| Q09 | 定量 | 迁移是否只增不删且 makemigrations --check 输出 No changes detected？ | X06 静态检查 + 命令输出 | verifier/report.json X06 |
| Q10 | 定量 | 是否完成 1 次独立模型试做并如实记录（trial.log 含 empty/partial/full 三档与真实试做）？ | trial/TRIAL.md + logs/trial.log | trial/trial.json、logs/trial.log |

统计：共 32 项（视觉 6 / 功能 16 / 定量 10）。

判定规则：每条逐项核对证据文件后填「是/否」；任何「否」项视为未达标并需在返修中修正。
