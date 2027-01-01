# 第三方组件与许可证（THIRD-PARTY）— #17615

本包除以下通用开源运行时外不包含任何第三方源码/数据/素材；所有业务代码与合成数据为原创。

| 组件 | 版本 | 用途 | 许可证 | 项目主页 |
|---|---|---|---|---|
| Django | 5.2.20 | Web 框架 / ORM / 迁移 / 测试运行器 | BSD-3-Clause | https://www.djangoproject.com/ |
| psycopg[binary] | 3.3.11 | PostgreSQL 驱动 | LGPL-3.0（psycopg 3） | https://www.psycopg.org/psycopg3/ |
| PostgreSQL | 16.10 | 数据库（原生实例/镜像） | PostgreSQL License | https://www.postgresql.org/ |
| Python | 3.12 | 运行时 | PSF License | https://www.python.org/ |

说明：
- `requirements.txt` 只固定 `Django==5.2.20` 与 `psycopg[binary]==3.3.11`，与基线一致；任务禁止新增运行时依赖。
- 造题/判分额外使用的 `pytest` 等仅为本机测试便利，不进入题目运行时依赖。
- Harbor 镜像基于 `python:3.12-slim`、`postgres:16` 官方镜像（参考，不在本机执行）。
- 没有从任何第三方仓库复制代码片段；没有第三方数据集、模型权重、字体、图片或音频素材。
