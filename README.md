# #17615 — 医疗 EMR 跨模块功能演进（Harbor 超长程基准题包）

在可运行的 v1 医疗 EMR 基线（Django 5.2 + PostgreSQL 16：患者 / 就诊 / 检验，15 条遗留契约测试全过）上，
按 **R1 预约签到 → R2 处方/发药/计费/只追加审计 → R3 检验开单/结果联动/就诊结案** 三轮需求做跨模块演进；
初始→参考仅应用 `solution/reference-solution.patch`；独立黑盒 verifier 共 **55 项检查**。

## 包结构与四件套

| 部分 | 路径 | 内容 |
|---|---|---|
| **Harbor 入口** | `task.toml`、`instruction.md`、`environment/Dockerfile`、`solution/solve.sh`、`tests/test.sh` | 题元数据、任务指令、环境镜像（参考，未在本机执行）、参考解/判分入口 |
| **task 题** | `task/TASK.md`、`task/docs/{BASELINE,changes,repro}.md`、`task/initial/` | 完整规格（R1–R3 + 角色矩阵 + 迁移兼容 + 允许/禁止）；基线实测；可运行 v1 工程（Django、15 条遗留测试、确定性合成数据 500 患者/1200 就诊/3000 检验） |
| **solution 参考解** | `solution/DESIGN.md`、`solution/BENCHMARKS.md`、`solution/reference/`、`solution/reference-solution.patch` | 4 个新应用（booking/rx/billing/audit）+ core.access + visit/labs 演进迁移（rx/billing/audit 0001、visit 0002、labs 0002）+ 视图；patch 应用后与 reference 逐字节一致（66 文件，`logs/patch-apply.log`） |
| **verifier 判分** | `verifier/run_verifier.py`、`verifier/checks.py`、`verifier/common.py`、`verifier/check_discrimination.py`、`verifier/goldens/`、`verifier/variants/`、`verifier/{report,starter-report,discrimination-report,mutation-report}.json`、`verifier/variant-reports/` | 55 项独立黑盒检查（HTTP + 直接 SQL oracle；不 import 目标工程）；9 变体（ALT + S1–S8）；12 变异体报告 |
| **Harbor 附加件** | `milestones/`（M1–M5 + DAG + 5 检查点）、`records/`（时间戳/等待/token 估算）、`trial/`（empty/partial/full 三档 + 独立模型试做）、`audit/`（反作弊审计）、`logs/`（全部原始输出） | 验收第 4、5 条 |
| **溯源** | `LICENSE`（MIT + 中英文 AI 训练/评测/改写授权）、`SOURCES.md`、`THIRD-PARTY.md`、`UNIQUENESS.md`、`rubric.json`/`rubric.md`（32 项）、`tools/`、`MANIFEST.sha256`、`package-report.json` | 验收第 6 条 + 自检 |

## 结果速查（全部真实实测，原生 PostgreSQL 16.10 + Python 3.12）

| 目标 | 结果 | 分组（legacy/booking/rx/billing/audit/labs/cross） | 耗时 |
|---|---|---|---|
| `solution/reference` | **55/55 PASS** | 9/9 · 8/8 · 10/10 · 5/5 · 3/3 · 10/10 · 10/10 | ~50 s |
| `task/initial`（空提交） | **9/55 FAIL**（46 项设计内失败，仅 legacy 组通过） | 9/9 · 0/8 · 0/10 · 0/5 · 0/3 · 0/10 · 0/10 | ~10.5 s |
| ALT（第二套正确实现：raw-SQL 账单/审计 + META 角色门） | **55/55 PASS** | 全组 | 见 `verifier/discrimination-report.json` |
| S1–S8（偷懒/不完整变体） | **全部 FAIL 且命中各自 must_fail** | 见 `verifier/discrimination-report.json`（verdict: ALL OK） | — |
| M01–M12（单点逻辑变异体） | **12/12 killed，alive=0** | 见 `verifier/mutation-report.json` | — |
| 干净复现（initial + git apply patch） | 与 `solution/reference` 66 文件逐字节一致 | `logs/patch-apply.log`、`logs/clean-repro.log` | — |
| 包自检 | `4/4 parts present` + `manifest: ok` | `logs/check_package.log`、`package-report.json` | — |

## 判分维度（55 项）

- **legacy（9）**：golden 逐字节一致、15 条遗留测试、v1 HTTP 契约（患者/就诊/检验/legacy_bill）、seed 幂等、SQL oracle 对账。
- **booking（8）**：预约列表/创建/详情/取消、签到建 open 就诊、按科室挂号费表生成唯一 `booking` 收费、并发签到 201/409。
- **rx（10）**：目录、建方字段白名单（客户端金额 400）、目录价快照、当前价签方、单条 `rx` 收费、原子库存扣减、状态机、并发签/发。
- **billing（5）**：账单实时推导、模块聚合、404/400/405、`Charge` 唯一 `(module,source_id)` 与 `amount >= 0` 约束、台账完整性。
- **audit（3）**：`GET /api/audit` 过滤/分页/只读、DB 触发器拒绝 UPDATE/DELETE、失败操作不落审计。
- **labs（10）**：6 项目录、开单字段白名单与快照、同就诊同项目唯一 pending（DB 部分唯一索引）、结果 L/H/N 计算与计费、取消不收费、快照不随目录变、遗留直录共存。
- **cross（10）**：finalize 前置条件与 6 字段响应、closed 终态冻结全部写操作、直建就诊即 closed、角色矩阵（10 端点 × 缺/错角色 403）、迁移升级（v1 行→migrate→默认值/新表/触发器）、`makemigrations --check` 干净、DB 约束、E2E 审计顺序、方法/JSON 鲁棒性、演进 seed 确定性。

## 一分钟验证

```bash
# 1) 参考解 55/55；空提交 9/55
python verifier/run_verifier.py --target solution/reference --label reference --out verifier/report.json
python verifier/run_verifier.py --target task/initial --label initial --out verifier/starter-report.json
# 2) 判别（ALT PASS + S1-S8 FAIL -> ALL OK）与变异（12/12 killed）
python verifier/check_discrimination.py
python tools/mutate_tests.py
# 3) 里程碑 5/5、三档试做、反作弊、记录、包自检
python milestones/run_all.py
python tools/run_trial.py
python tools/run_anti_cheat.py
python tools/gen_records.py
python tools/check_package.py --no-write
```

> verifier 默认连接原生 PostgreSQL `127.0.0.1:54329`（user=postgres，trust；可用 `EMR_VERIFY_PG_HOST/PORT/USER/PASSWORD` 覆盖），
> 每次运行使用独立数据库 `emr_17615_v_<label>`。Harbor 内 `tests/test.sh` 会从 `EMR_DB_*` 透传连接参数。

## 边界与如实披露

- 造题主机 **无 Docker / make**：`environment/Dockerfile`、`docker-compose.yml`、`Makefile` 为 Harbor 参考，未在本机执行；
  全部数字来自原生 PostgreSQL 16.10 + venv312 实测。
- 造题期间共享的 54330 端口一度被其他进程阻塞 DROP DATABASE barrier，本包实测改在 127.0.0.1:54329 完成，
  并在 `verifier/common.py` 默认使用该端口（可 env 覆盖）；不影响题目正确性。
- 独立模型试做见 `trial/TRIAL.md` 与 `trial/model-trial/`（只给 `TASK.md` + `task/initial` 的新会话，结果如实记录）。
