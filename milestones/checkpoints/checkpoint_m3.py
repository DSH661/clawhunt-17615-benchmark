# -*- coding: utf-8 -*-
"""M3 R2 处方/发药/计费/审计：rx+billing+audit 模块、约束/触发器与 P/B 组通过。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _lib import exists, read, require, report_ok_ids, finish

for rel in ("solution/reference/apps/rx/models.py", "solution/reference/apps/rx/views.py",
            "solution/reference/apps/rx/migrations/0001_initial.py",
            "solution/reference/apps/billing/models.py", "solution/reference/apps/billing/services.py",
            "solution/reference/apps/billing/migrations/0001_initial.py",
            "solution/reference/apps/audit/models.py", "solution/reference/apps/audit/audit_service.py",
            "solution/reference/apps/audit/views.py", "solution/reference/apps/audit/migrations/0001_initial.py"):
    require(exists(rel), "missing " + rel)
rxv = read("solution/reference/apps/rx/views.py")
require("select_for_update" in rxv and "sorted(k for k in it.keys()) != [\"drug_code\", \"quantity\"]" in rxv and "_InsufficientStock" in rxv, "rx guards missing")
au = read("solution/reference/apps/audit/migrations/0001_initial.py")
require("CREATE TRIGGER" in au and "audit_auditlog_append_only" in au, "audit trigger missing")
bl = read("solution/reference/apps/billing/migrations/0001_initial.py")
require("billing_charge_unique_source" in bl and "billing_charge_amount_nonneg" in bl, "billing constraints missing")
ok, failed, rep = report_ok_ids("verifier/report.json")
want = set("P%02d" % i for i in range(1, 11)) | set("B%02d" % i for i in range(1, 9))
require(want <= ok and rep["summary"]["passed"] == 55, "P/B checks not all passing in report.json")
sys.exit(finish("m3"))
