# -*- coding: utf-8 -*-
"""M5 判分/判别/变异/交付：55/55 与 9/55 报告、9 变体 ALL OK、12 变异 killed、patch 与文档齐全。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _lib import exists, read, require, load_json, finish

ref = load_json("verifier/report.json")
st = load_json("verifier/starter-report.json")
require(ref["summary"]["total"] == 55 and ref["summary"]["passed"] == 55 and ref["summary"]["failed"] == 0, "reference not 55/55")
require(st["summary"]["passed"] == 9 and st["summary"]["failed"] == 46, "starter not 9/55")
dr = load_json("verifier/discrimination-report.json")
require(dr.get("ok") is True and dr.get("verdict") == "ALL OK" and len(dr.get("variants", [])) == 9, "discrimination not ALL OK")
alt = [v for v in dr["variants"] if v["id"] == "ALT"][0]
require(alt["passed"] == 55 and alt["failed"] == 0 and alt["ok"], "ALT not 55/55")
require(all(v["ok"] and v["expected_overall"] == "FAIL" and v["failed"] >= 1 for v in dr["variants"] if v["id"] != "ALT"), "a shortcut variant misbehaved")
mr = load_json("verifier/mutation-report.json")
require(mr["total"] == 12 and mr["killed"] == 12 and mr["alive"] == 0 and mr["ok"], "mutation not 12/12")
pt = read("solution/reference-solution.patch")
require(len(pt) > 30000 and "apps/rx/views.py" in pt and "apps/audit/audit_service.py" in pt, "patch missing/too small")
for rel in ("README.md", "LICENSE", "SOURCES.md", "THIRD-PARTY.md", "UNIQUENESS.md", "rubric.json", "rubric.md",
            "solution/DESIGN.md", "solution/BENCHMARKS.md", "task.toml", "instruction.md", "environment/Dockerfile"):
    require(exists(rel), "missing deliverable " + rel)
for log in ("verifier-reference.log", "verifier-starter.log", "discrimination.log", "mutation.log"):
    require(exists("logs/" + log) and os.path.getsize(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "logs", log)) > 0, "missing log " + log)
sys.exit(finish("m5"))
