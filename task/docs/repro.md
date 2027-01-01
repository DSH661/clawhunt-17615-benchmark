# 复现步骤（#17615，原生 PostgreSQL 路径）

本机无 Docker/make，以下命令全部在原生 PostgreSQL 16.10 + Python 3.12（Django 5.2.20 /
psycopg 3.3.11）实测通过。Harbor 内可用 `docker compose up -d --build --wait`（见
`environment/README.md`，Docker 路径未在本机执行）。

## 0. 环境变量

```bash
export EMR_DB_HOST=127.0.0.1
export EMR_DB_PORT=54329
export EMR_DB_USER=postgres
export EMR_DB_PASSWORD=
export EMR_DB_NAME=emr_17615_demo
export EMR_DEBUG=0
export PYTHONUTF8=1
```

## 1. 基线（task/initial）

```bash
cd task/initial
python scripts/ensure_db.py
python manage.py migrate --noinput
python scripts/seed.py                    # seeded: patients=500 visits=1200 labs=3000
python scripts/gen_data.py --check        # digest ok: deterministic
python manage.py test tests.legacy -v 1   # Ran 15 tests ... OK
```

空提交判分（9/55，仅遗留组通过）：

```bash
python verifier/run_verifier.py --target task/initial --label initial --out verifier/starter-report.json
```

## 2. 参考解（solution/reference）

```bash
cd solution/reference
python manage.py migrate --noinput
python scripts/seed.py                    # + drugs=12 test_catalog=6 appointments=25
python manage.py test tests.legacy -v 1   # 15/15
python manage.py makemigrations --check --dry-run   # No changes detected
```

参考解判分（55/55）：

```bash
python verifier/run_verifier.py --target solution/reference --label reference --out verifier/report.json
```

## 3. 从 initial 应用补丁得到 reference（干净复现）

```bash
git -c core.autocrlf=false init ws && cp -r task/initial/. ws/ && cd ws
git add -A && git -c user.email=a@b -c user.name=c commit -m initial
git -c core.autocrlf=false apply ../solution/reference-solution.patch
# 此时 ws 与 solution/reference 逐字节一致（logs/clean-repro.log）
```

或直接 `bash solution/solve.sh <workspace>`；判分入口 `bash tests/test.sh`（调用官方 verifier）。

## 4. 判别与变异

```bash
python verifier/check_discrimination.py   # 9 变体：ALT 55/55 PASS；S1–S8 各自 FAIL 且命中 must_fail -> ALL OK
python tools/mutate_tests.py              # 12 变异体：killed=12 alive=0
python milestones/run_all.py              # 5/5 checkpoint OK
```

> 重任务（verifier / discrimination / mutation）建议先取 `build/pg.lock` 目录锁（如与他单并行）。
> verifier 默认连接 127.0.0.1:54329（可用 `EMR_VERIFY_PG_HOST/PORT/USER/PASSWORD` 覆盖），
> 每次运行使用独立数据库 `emr_17615_v_<label>`，启动 `manage.py runserver` 后以 HTTP + 直接 SQL 判分，
> 不 import 目标工程代码。

## 5. 包自检

```bash
python tools/check_package.py            # 写 package-report.json
python tools/make_manifest.py            # 生成 MANIFEST.sha256
python tools/check_package.py --no-write # 4/4 parts present + manifest: ok
```
