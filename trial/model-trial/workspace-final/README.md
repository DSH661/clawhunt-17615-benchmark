# EMR 医疗电子病历平台 — v1 基线（#17615 initial workspace）

Django 5.2 + PostgreSQL 16 的合成医疗 EMR 平台 **v1 基线**：
- `apps/core/`：患者档案（Patient）
- `apps/visit/`：门诊就诊（Visit，含 legacy_fee 遗留收费字段）
- `apps/labs/`：检验结果直接录入（LabResult，flag 由参考范围自动计算）

这是「跨模块功能演进」任务的起点：v1 模块可独立运行、15 条遗留契约测试全过，
但**尚未实现**三轮演进需求（预约挂号联动 / 处方与收费库存联动 / 检验开单与迁移审计），
这些需求的完整规格见 `../TASK.md`（第 3、4、5 节）。

## 快速开始（原生 PostgreSQL）

```powershell
$env:EMR_DB_HOST="127.0.0.1"; $env:EMR_DB_PORT="5432"; $env:EMR_DB_USER="postgres"
$env:EMR_DB_NAME="emr"; $env:EMR_DB_PASSWORD=""
$env:EMR_DEBUG="0"; $env:EMR_SECRET_KEY="local-dev-secret"
python scripts\ensure_db.py
python manage.py migrate --noinput
python scripts\seed.py
python manage.py test tests.legacy -v 1     # Ran 15 tests ... OK
python manage.py runserver 127.0.0.1:8000 --noreload
```

## 环境变量（全部由 settings.py 读取）

| 变量 | 默认 | 说明 |
|---|---|---|
| EMR_DB_HOST / EMR_DB_PORT | 127.0.0.1 / 5432 | PostgreSQL 地址 |
| EMR_DB_USER / EMR_DB_PASSWORD | postgres / 空 | 数据库账号 |
| EMR_DB_NAME | emr | 库名 |
| EMR_DEBUG | 0 | 1 开启调试 |
| EMR_SECRET_KEY | 开发占位值 | Django 密钥 |
| EMR_ALLOWED_HOSTS | 127.0.0.1,localhost,testserver | 逗号分隔 |

## 数据

`scripts/gen_data.py`（固定种子 20260117，`--check` 验证摘要）与 `scripts/seed.py`
生成 100% 合成数据：500 患者 / 1200 就诊 / 3000 检验。无真实人员数据 / 无凭证 / 无 PII。

## 遗留契约

`tests/legacy/test_contracts.py`（L01–L15）钉死 v1 HTTP 契约；演进（R1–R3）不得破坏，
且该文件必须逐字节不变（verifier 与 `goldens/legacy_test_contracts.py` 逐一核对）。
