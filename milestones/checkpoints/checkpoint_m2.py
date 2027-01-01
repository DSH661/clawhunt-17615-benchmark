# -*- coding: utf-8 -*-
"""M2 R1 预约与签到联动：booking/visit 演进文件、迁移与 A01-A08 通过。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _lib import exists, read, require, report_ok_ids, finish

for rel in ("solution/reference/apps/booking/models.py", "solution/reference/apps/booking/views.py",
            "solution/reference/apps/booking/migrations/0001_initial.py",
            "solution/reference/apps/visit/migrations/0002_evolution_r1.py",
            "solution/reference/apps/core/access.py"):
    require(exists(rel), "missing " + rel)
require("select_for_update" in read("solution/reference/apps/booking/views.py"), "booking lock missing")
require("Appointment.STATUS_CHECKED_IN" in read("solution/reference/apps/visit/views.py"), "check-in flip missing")
require("REGISTRATION_FEES" in read("solution/reference/apps/billing/services.py"), "fee schedule missing")
require("api/appointments" in read("solution/reference/emr_site/urls.py"), "appointments route missing")
ok, failed, rep = report_ok_ids("verifier/report.json")
want = set(["A%02d" % i for i in range(1, 9)]) | set("L%02d" % i for i in range(1, 10))
require(rep["summary"]["passed"] == 55 and rep["summary"]["failed"] == 0, "reference report not 55/55")
require(want <= ok, "A/L checks not all passing")
sys.exit(finish("m2"))
