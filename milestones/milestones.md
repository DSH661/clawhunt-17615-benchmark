# 里程碑拆解与依赖图（#17615 医疗 EMR 跨模块功能演进）

## 阶段表（M1–M5）

| 里程碑 | 目标 | 输入 | 产物 | 验收命令 / 检查点脚本 | 预计耗时 | 依赖 |
|---|---|---|---|---|---|---|
| **M1 基线复现与规格锁定** | 跑通 v1 initial，锁定 15 条遗留契约与冻结数据摘要，明确 R1–R3 契约 | `task/initial/`、`scripts/gen_data.py`、`scripts/seed.py` | `task/TASK.md`、`task/docs/{BASELINE,changes,repro}.md`、`verifier/goldens/{legacy_test_contracts,gen_data}.py`、`verifier/starter-report.json`（9/55） | `manage.py test tests.legacy -v 1`（15/15）；`verifier/run_verifier.py --target task/initial`；`checkpoint_m1.py` | 1–2 h | — |
| **M2 R1 预约与签到联动** | 新增 booking 应用与 visit 演进迁移（appointment/status/closed_at、签到建就诊、挂号费、并发锁） | M1 规格 | `apps/booking/*`、`apps/visit/migrations/0002_evolution_r1.py`、`apps/core/access.py`、`apps/billing/services.py`（费用表） | `checkpoint_m2.py`；verifier 组 A01–A08 全过且 L01–L09 零回归 | 2–3 h | M1 |
| **M3 R2 处方/发药/计费/审计** | rx 状态机与原子扣库存、Charge 台账与唯一/非负约束、AuditLog 只追加触发器 | M2 | `apps/rx/*`、`apps/billing/*`、`apps/audit/*` 及 0001 迁移、`visit/views.py` bill | `checkpoint_m3.py`；verifier 组 P01–P10、B01–B08 全过；`makemigrations --check` 干净 | 3–4 h | M2 |
| **M4 R3 检验扩展与就诊闭环** | TestCatalog/LabOrder/LabResult.order、结果计费与取消、finalize 前置条件与 closed 终态 | M3 | `apps/labs/migrations/0002_evolution_r3.py`、`labs/views.py` R3、`visit/views.py` finalize、urls | `checkpoint_m4.py`；verifier 组 T01–T10、X01–X04 全过 | 2–3 h | M3 |
| **M5 判分/判别/变异/交付** | 55 项 verifier 参考解全过、空提交仅 9/55；9 变体、12 变异体；patch 干净应用；文档/里程碑/试做/审计/打包/推送 | M1–M4 | `verifier/report.json`、`discrimination-report.json`、`mutation-report.json`、`reference-solution.patch`、`solution/{DESIGN,BENCHMARKS}.md`、`milestones/`、`trial/`、`audit/`、`records/`、`logs/`、`MANIFEST.sha256` | `verifier/run_verifier.py --target solution/reference`（55/55）；`verifier/check_discrimination.py`（ALL OK）；`tools/mutate_tests.py`（12/12）；`tools/check_package.py --no-write`（4/4 + manifest ok）；`checkpoint_m5.py` | 3–4 h | M4 |

## 依赖图（DAG）

见 `milestones/dag.md`（Mermaid 与 ASCII 两版）：

```
M1 ──> M2 ──> M3 ──> M4 ──> M5
 │                             ▲
 └─────(goldens/初始报告)──────┘
```

## 检查点（可执行）

- `milestones/checkpoints/_lib.py`：公共断言/哈希/JSON 读取。
- `checkpoint_m1.py`：TASK/docs/initial 文件、golden 哈希、initial 无演进模块、starter-report 9/55 且通过项恰为 L01–L09。
- `checkpoint_m2.py`：booking/visit 演进文件与路由、签到翻转与挂号费表、report.json 55/55 且 A/L 全过。
- `checkpoint_m3.py`：rx/billing/audit 文件、约束与触发器 SQL、report.json 中 P/B 全过。
- `checkpoint_m4.py`：labs 0002 迁移、finalize 守卫、全部演进路由、report.json 中 T/X 全过。
- `checkpoint_m5.py`：55/55 与 9/55、判别 ALL OK（ALT 55/55 + S1–S8 FAIL）、变异 12/12、patch 与交付文档/日志齐全。
- `python milestones/run_all.py` 依次运行并输出 `milestones: 5/5 checkpoints OK`（实测记录见 `logs/milestones.log`）。
