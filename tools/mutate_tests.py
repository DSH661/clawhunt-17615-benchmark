#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mutation testing for #17615 (12 single-point logic mutants on the reference solution).

Each mutant applies one source-level defect to a scratch copy of solution/reference;
the independent 55-check verifier is run on it.  A mutant is KILLED iff at least one
check fails AND the expected check id is among the failures.

Usage:
    python tools/mutate_tests.py                 # all 12 mutants (~9 min)
    python tools/mutate_tests.py --only M01 M05  # subset (report is cumulative)
Writes verifier/mutation-report.json and prints one line per mutant.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "solution" / "reference"
OUT = ROOT / "verifier" / "mutation-report.json"
WORK = ROOT / "verifier" / ".work"
SKIP = ("__pycache__", "*.pyc", "*.pyo", ".pytest_cache", ".git", ".work")

MUTANTS = [
    ("M01", "apps/visit/views.py", "签到不翻转预约状态（重复签到 500 而非 409）",
     [('        appt.status = Appointment.STATUS_CHECKED_IN\n        appt.save(update_fields=["status"])\n',
       '        # M01: appointment status not updated\n')], "A06"),
    ("M02", "apps/billing/services.py", "挂号费一律返回默认 10.00（忽略科室表）",
     [('def registration_fee(department):\n    return REGISTRATION_FEES.get(department, DEFAULT_REGISTRATION_FEE)\n',
       'def registration_fee(department):\n    return DEFAULT_REGISTRATION_FEE\n')], "A07"),
    ("M03", "apps/booking/views.py", "已签到预约仍允许取消（删掉 checked_in 守卫）",
     [('            if a.status == Appointment.STATUS_CHECKED_IN:\n                return _err("conflict", "status", "checked-in appointments cannot be cancelled", 409)\n',
       '            # M03: checked_in cancel guard removed\n')], "A04"),
    ("M04", "apps/rx/views.py", "处方明细未按目录价快照（写入 0.01）",
     [('            PrescriptionItem.objects.create(\n                prescription=rx, drug=drug, quantity=quantity, unit_price=drug.unit_price)\n            total += drug.unit_price * quantity\n',
       '            PrescriptionItem.objects.create(\n                prescription=rx, drug=drug, quantity=quantity, unit_price=Decimal("0.01"))\n            total += Decimal("0.01") * quantity\n')], "P03"),
    ("M05", "apps/rx/views.py", "签方不重新按当前目录价快照（沿用建方时价格）",
     [('        for it in items:\n            it.unit_price = it.drug.unit_price  # snapshot current catalog price\n            total += it.quantity * it.drug.unit_price\n',
       '        for it in items:\n            total += it.quantity * it.unit_price\n')], "P06"),
    ("M06", "apps/rx/views.py", "签方收费金额多加 1.00",
     [('        Charge.objects.create(visit=visit, patient_id=visit.patient_id, module="rx",\n                              source_id=rx.id, amount=total)\n',
       '        Charge.objects.create(visit=visit, patient_id=visit.patient_id, module="rx",\n                              source_id=rx.id, amount=total + Decimal("1.00"))\n')], "P04"),
    ("M07", "apps/rx/views.py", "发药不扣减库存",
     [('                drug.stock -= it.quantity\n                drug.save(update_fields=["stock"])\n',
       '                pass  # M07: stock not decremented\n')], "P07"),
    ("M08", "apps/labs/views.py", "检验收费取当前目录价而非订单快照价",
     [('        Charge.objects.create(visit_id=order.visit_id, patient_id=order.patient_id, module="labs",\n                              source_id=order.id, amount=order.unit_price)\n',
       '        Charge.objects.create(visit_id=order.visit_id, patient_id=order.patient_id, module="labs",\n                              source_id=order.id, amount=TestCatalog.objects.get(code=order.test_code).unit_price)\n')], "T09"),
    ("M09", "apps/billing/services.py", "账单 total 漏掉 legacy_fee",
     [('        "total": _fmt(legacy + charges_total),\n', '        "total": _fmt(charges_total),\n')], "B01"),
    ("M10", "apps/audit/views.py", "审计接口接受 POST（违反只读/只追加）",
     [('def audit_logs(request):\n    if request.method != "GET":\n        return _err("method_not_allowed", None, "use GET", 405)\n',
       'def audit_logs(request):\n    if request.method == "POST":\n        return JsonResponse({"ok": True}, status=200)\n    if request.method != "GET":\n        return _err("method_not_allowed", None, "use GET", 405)\n')], "B04"),
    ("M11", "apps/labs/views.py", "检验结果 flag 恒为 N（不按参考范围计算）",
     [('        flag = _flag_for(value, order.ref_low, order.ref_high)\n', '        flag = "N"\n')], "T06"),
    ("M12", "apps/visit/views.py", "finalize 忽略未完成的检验订单",
     [('        pending = list(LabOrder.objects.filter(visit_id=v.id, status=LabOrder.STATUS_ORDERED)\n                       .order_by("id").values_list("id", flat=True))\n        if pending:\n            return _err("conflict", "lab_orders",\n                        "pending lab orders: " + ", ".join(str(i) for i in pending), 409)\n',
       '        # M12: pending lab orders ignored\n')], "X01"),
]


def apply_mutant(ws: Path, rel: str, reps):
    p = ws / rel
    s = p.read_text(encoding="utf-8")
    orig = s
    for old, new in reps:
        if old not in s:
            raise RuntimeError("pattern not found in %s: %r" % (rel, old[:70]))
        s = s.replace(old, new)
    if s == orig:
        raise RuntimeError("mutant produced no change: " + rel)
    p.write_text(s, encoding="utf-8", newline="\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None)
    args = ap.parse_args()
    only = set(args.only or [])
    prev = {}
    if OUT.is_file():
        try:
            prev = {m["id"]: m for m in json.loads(OUT.read_text(encoding="utf-8")).get("mutants", [])}
        except Exception:
            prev = {}
    entries = dict(prev)
    WORK.mkdir(parents=True, exist_ok=True)
    for mid, rel, desc, reps, expect in MUTANTS:
        if only and mid not in only:
            continue
        t0 = time.time()
        tmp = tempfile.mkdtemp(prefix="mut_%s_" % mid, dir=str(WORK))
        ws = os.path.join(tmp, "ws")
        shutil.copytree(str(REF), ws, ignore=shutil.ignore_patterns(*SKIP))
        try:
            apply_mutant(Path(ws), rel, reps)
            out = os.path.join(tmp, "report.json")
            subprocess.run(
                [sys.executable, "-X", "utf8", str(ROOT / "verifier" / "run_verifier.py"),
                 "--target", ws, "--label", "mut_" + mid.lower(), "--out", out],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1200,
            )
            rep = json.loads(Path(out).read_text(encoding="utf-8")) if os.path.isfile(out) else None
            if rep is None or not rep.get("checks"):
                failed_ids = ["NO_REPORT"]
            else:
                failed_ids = sorted(c["id"] for c in rep["checks"] if not c["ok"])
            killed = len(failed_ids) > 0 and expect in failed_ids
            entries[mid] = {"id": mid, "file": rel, "description": desc, "expected_fail": expect,
                            "killed": killed, "failed_ids": failed_ids, "failed_count": len(failed_ids),
                            "boot_error": (rep or {}).get("boot_error"), "secs": round(time.time() - t0, 1)}
            print(("[KILLED] " if killed else "[ALIVE ] ") + "%s %s -> failed=%s (%ss)" % (mid, desc, failed_ids[:8], entries[mid]["secs"]), flush=True)
        except Exception as exc:  # noqa: BLE001
            entries[mid] = {"id": mid, "file": rel, "description": desc, "expected_fail": expect,
                            "killed": False, "failed_ids": [], "failed_count": 0,
                            "error": str(exc)[:240], "secs": round(time.time() - t0, 1)}
            print("[ERROR ] %s %s: %s" % (mid, desc, str(exc)[:160]), flush=True)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        ordered = [entries[k] for k in sorted(entries)]
        killed_n = sum(1 for m in ordered if m.get("killed"))
        report = {"total": len(ordered), "killed": killed_n, "alive": len(ordered) - killed_n,
                  "ok": len(ordered) == 12 and killed_n == 12,
                  "note": "12 single-point logic mutants of solution/reference, each judged by the independent 55-check verifier",
                  "mutants": ordered}
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    rep = json.loads(OUT.read_text(encoding="utf-8"))
    print("mutation: total=%d killed=%d alive=%d" % (rep["total"], rep["killed"], rep["alive"]))
    return 0 if rep.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
