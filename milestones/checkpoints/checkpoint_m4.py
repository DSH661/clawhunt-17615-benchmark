# -*- coding: utf-8 -*-
"""M4 R3 检验扩展与就诊闭环：labs 迁移、finalize/closed 守卫与 T/X 组通过。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _lib import exists, read, require, report_ok_ids, finish

for rel in ("solution/reference/apps/labs/migrations/0002_evolution_r3.py",
            "solution/reference/apps/visit/views.py", "solution/reference/emr_site/urls.py"):
    require(exists(rel), "missing " + rel)
lab = read("solution/reference/apps/labs/migrations/0002_evolution_r3.py")
require("labs_order_pending_uniq" in lab and "TestCatalog" in lab and "LabOrder" in lab and "order" in lab, "labs migration incomplete")
vv = read("solution/reference/apps/visit/views.py")
require("def finalize" in vv and "def bill" in vv and "unfinished prescriptions" in vv and "pending lab orders" in vv, "finalize guards missing")
urls = read("solution/reference/emr_site/urls.py")
for route in ("api/lab_tests", "api/lab_orders/<int:oid>/results", "api/lab_orders/<int:oid>/cancel",
              "api/visits/<int:vid>/finalize", "api/visits/<int:vid>/bill", "api/audit"):
    require(route in urls, "route missing " + route)
ok, failed, rep = report_ok_ids("verifier/report.json")
want = set("T%02d" % i for i in range(1, 11)) | set("X%02d" % i for i in range(1, 4))
require(want <= ok and rep["summary"]["passed"] == 55, "T/X checks not all passing")
sys.exit(finish("m4"))
