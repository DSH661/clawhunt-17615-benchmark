# environment/ — Harbor 环境说明（#17615）

- `Dockerfile`：Harbor 镜像参考（python:3.12-slim + requirements.txt + task/initial 复制到 /workspace）。
- 数据库服务：Harbor 侧使用 `postgres:16`（见 `task/initial/docker-compose.yml`，`EMR_DB_HOST=db`、
  `EMR_DB_USER=postgres`、`EMR_DB_PASSWORD=postgres`、`EMR_DB_NAME=emr`）。
- **如实披露**：造题主机无 Docker / make，镜像未在本机构建或运行；全部实测均使用本机原生
  PostgreSQL 16.10（127.0.0.1:54329，trust）+ Python 3.12 venv（Django 5.2.20 / psycopg 3.3.11），
  命令与结果见 `task/docs/repro.md`、`logs/`。
- `verifier/common.py` 默认连接 `127.0.0.1:54329`（本机原生路径）；Harbor 中通过环境变量
  `EMR_VERIFY_PG_HOST=db EMR_VERIFY_PG_PORT=5432 EMR_VERIFY_PG_USER=postgres EMR_VERIFY_PG_PASSWORD=postgres`
  覆盖（`tests/test.sh` 会从 `EMR_DB_*` 透传这些变量）。
