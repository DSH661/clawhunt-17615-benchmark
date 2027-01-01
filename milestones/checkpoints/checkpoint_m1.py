# -*- coding: utf-8 -*-
"""M1 基线复现与规格：initial 可运行、15 条遗留测试与 golden 锁定、初始判分为 9/55。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _lib import exists, read, sha256, require, report_ok_ids, finish

require(exists("task/TASK.md") and len(read("task/TASK.md")) > 4000, "TASK.md missing/short")
require(all(exists("task/docs/" + f) for f in ("BASELINE.md", "changes.md", "repro.md")), "docs missing")
for rel in ("manage.py", "requirements.txt", "emr_site/settings.py", "emr_site/urls.py",
            "apps/core/models.py", "apps/visit/models.py", "apps/labs/models.py",
            "scripts/gen_data.py", "scripts/seed.py", "tests/legacy/test_contracts.py"):
    require(exists("task/initial/" + rel), "initial missing " + rel)
require(sha256("task/initial/tests/legacy/test_contracts.py") == sha256("verifier/goldens/legacy_test_contracts.py"), "legacy golden mismatch")
require(sha256("task/initial/scripts/gen_data.py") == sha256("verifier/goldens/gen_data.py"), "gen_data golden mismatch")
require(not exists("task/initial/apps/booking") and not exists("task/initial/apps/rx")
        and not exists("task/initial/apps/billing") and not exists("task/initial/apps/audit"), "initial must not contain evolved apps")
require("apps.booking" not in read("task/initial/emr_site/settings.py"), "initial settings already evolved")
ok, failed, rep = report_ok_ids("verifier/starter-report.json")
want_ok = set("L%02d" % i for i in range(1, 10))
require(rep["summary"]["total"] == 55 and rep["summary"]["passed"] == 9 and ok == want_ok, "starter report not 9/55 L01-L09")
require("15/15" in read("task/docs/BASELINE.md"), "BASELINE.md lacks 15/15")
sys.exit(finish("m1"))
