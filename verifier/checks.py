# -*- coding: utf-8 -*-
"""verifier/checks.py — independent black-box checks for #17615 (55 checks).

Groups:
  L01-L09  legacy v1 regression (goldens + 15 tests + HTTP contract + seed/oracle)
  A01-A08  R1 booking -> check-in -> registration fee -> concurrency
  P01-P10  R2 pharmacy: prescription / sign / dispense / stock / concurrency
  B01-B08  R2 billing ledger + append-only audit + DB constraints
  T01-T10  R3 lab catalog / orders / results / cancel / snapshots
  X01-X08  cross-module: finalize, closed visit, roles, migration upgrade, DB guards, E2E audit
  X09-X10  HTTP robustness + evolved seed determinism
The verifier never imports the target project; it uses HTTP + direct SQL.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import threading
import time
from decimal import Decimal

from common import (HERE, PKG, Suite, Workspace, db_url, drop_db, expect, expect_err, fmt2,
                    log, money, must, recreate_db, sha256_file, sql_one, sql_rows)

DRUGS = {
    "DRG-001": ("12.50", 500), "DRG-002": ("8.50", 800), "DRG-003": ("15.00", 1200),
    "DRG-004": ("22.00", 300), "DRG-005": ("35.50", 900), "DRG-006": ("18.00", 600),
    "DRG-007": ("9.00", 400), "DRG-008": ("13.50", 700), "DRG-009": ("16.00", 350),
    "DRG-010": ("7.50", 1000), "DRG-011": ("28.00", 250), "DRG-012": ("3.50", 1500),
}
TESTS = {
    "ALT": ("22.00", 9.0, 50.0, "U/L"), "CREA": ("28.00", 44.0, 104.0, "umol/L"),
    "GLU": ("20.00", 3.9, 6.1, "mmol/L"), "HGB": ("25.00", 115.0, 175.0, "g/L"),
    "K": ("15.00", 3.5, 5.5, "mmol/L"), "WBC": ("18.00", 3.5, 9.5, "10^9/L"),
}
FEES = {"内科": "10.00", "儿科": "10.00", "外科": "15.00", "妇产科": "15.00",
        "骨科": "15.00", "急诊科": "20.00", "皮肤科": "10.00"}
VISIT_KEYS = {"department", "diagnosis_code", "doctor", "id", "legacy_fee", "mrn", "note",
              "patient_id", "patient_name", "visit_date"}
APPT_KEYS = {"id", "patient_id", "patient_name", "mrn", "scheduled_date", "department",
             "doctor", "status", "note"}
LAB_KEYS = {"id", "visit_id", "patient_id", "test_code", "test_name", "value_num", "unit",
            "ref_low", "ref_high", "flag", "result_at"}
BILL_KEYS = {"visit_id", "patient_id", "status", "legacy_fee", "registration_fee", "rx_total",
             "labs_total", "charges_total", "total", "charge_count", "charges"}


class Ctx:
    def __init__(self, ws: Workspace):
        self.ws = ws
        self.http = ws.http
        self.db = ws.db_name
        self.target = ws.tree
        self.boot = ws.boot_info

    # ---- SQL oracle helpers ----
    def q(self, sql, params=()):
        return sql_rows(self.db, sql, params)

    def q1(self, sql, params=()):
        rows = self.q(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql, params=()):
        row = self.q1(sql, params)
        return list(row.values())[0] if row else None

    def exec(self, sql, params=()):
        import psycopg
        with psycopg.connect(db_url(self.db), autocommit=True) as conn:
            return conn.execute(sql, params)

    def table_exists(self, name):
        return bool(self.scalar("SELECT to_regclass(%s)", ("public." + name,)))

    def reset_drugs(self):
        for code, (price, stock) in DRUGS.items():
            self.exec("UPDATE rx_drug SET unit_price=%s, stock=%s WHERE code=%s", (price, stock, code))

    def reset_catalog(self):
        for code, (price, lo, hi, unit) in TESTS.items():
            self.exec("UPDATE labs_testcatalog SET unit_price=%s, ref_low=%s, ref_high=%s, unit=%s WHERE code=%s",
                      (price, lo, hi, unit, code))


# ------------------------------------------------------------------ helpers ----
def H(ctx):
    return ctx.http


def mk_appt(ctx, patient_id=1, dept="内科", date="2026-08-01", role="reception"):
    code, body = H(ctx).post("/api/appointments", {
        "patient_id": patient_id, "scheduled_date": date, "department": dept,
        "doctor": "医生张", "note": "verifier",
    }, role=role)
    must(code == 201, "appointment create failed: %s %s" % (code, body))
    return body["appointment"]


def mk_visit(ctx, patient_id=1, dept="内科", date="2026-08-01"):
    a = mk_appt(ctx, patient_id, dept, date)
    code, body = H(ctx).post("/api/visits", {"appointment_id": a["id"]}, role="reception")
    must(code == 201, "check-in failed: %s %s" % (code, body))
    return a, body["visit"], body


def create_rx(ctx, vid, items, role="doctor"):
    return H(ctx).post("/api/visits/%d/prescriptions" % vid, {"items": items}, role=role)


def sign_rx(ctx, rxid, role="doctor"):
    return H(ctx).post("/api/prescriptions/%d/sign" % rxid, role=role)


def dispense_rx(ctx, rxid, role="pharmacist"):
    return H(ctx).post("/api/prescriptions/%d/dispense" % rxid, role=role)


def create_order(ctx, vid, test_code, role="doctor"):
    return H(ctx).post("/api/visits/%d/lab_orders" % vid, {"test_code": test_code}, role=role)


def enter_result(ctx, oid, value, role="lab"):
    return H(ctx).post("/api/lab_orders/%d/results" % oid, {"value_num": value}, role=role)


def cancel_order(ctx, oid, role="doctor"):
    return H(ctx).post("/api/lab_orders/%d/cancel" % oid, role=role)


def finalize_visit(ctx, vid, role="doctor"):
    return H(ctx).post("/api/visits/%d/finalize" % vid, role=role)


def must_visit(ctx, vid):
    code, body = H(ctx).get("/api/visits/%d" % vid)
    must(code == 200, "GET visit %s failed: %s %s" % (vid, code, body))
    return body


def parallel(fns):
    barrier = threading.Barrier(len(fns))
    out = [None] * len(fns)

    def runner(i, fn):
        barrier.wait()
        try:
            out[i] = fn()
        except Exception as exc:  # noqa: BLE001
            out[i] = (0, {"exc": str(exc)})

    ts = [threading.Thread(target=runner, args=(i, fn)) for i, fn in enumerate(fns)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=60)
    return out


def audit_count(ctx, **filters):
    sql = "SELECT count(*) AS n FROM audit_auditlog WHERE 1=1"
    params = []
    for k, v in filters.items():
        sql += " AND %s = %%s" % k
        params.append(v)
    return ctx.scalar(sql, tuple(params))


# ============================================================ L: legacy ========
def group_l(ctx, suite):
    T = ctx.target

    def l01():
        a = os.path.join(T, "tests", "legacy", "test_contracts.py")
        b = os.path.join(HERE, "goldens", "legacy_test_contracts.py")
        must(os.path.isfile(a), "tests/legacy/test_contracts.py missing")
        must(sha256_file(a) == sha256_file(b), "legacy test file differs from golden")
        return "sha256=" + sha256_file(a)[:16]
    suite.run("L01", "legacy", "tests/legacy/test_contracts.py byte-identical to golden", l01)

    def l02():
        a = os.path.join(T, "scripts", "gen_data.py")
        b = os.path.join(HERE, "goldens", "gen_data.py")
        must(os.path.isfile(a), "scripts/gen_data.py missing")
        must(sha256_file(a) == sha256_file(b), "gen_data.py differs from golden")
        r = subprocess.run([ctx.ws.python, "-X", "utf8", "scripts/gen_data.py", "--check"], cwd=T,
                           env=ctx.ws.env(), capture_output=True, text=True, encoding="utf-8", timeout=60)
        must(r.returncode == 0 and "digest ok" in r.stdout, "gen_data --check failed: " + (r.stdout + r.stderr)[-200:])
        return "digest ok"
    suite.run("L02", "legacy", "scripts/gen_data.py byte-identical to golden and frozen digest passes", l02)

    def l03():
        r = ctx.ws.run_legacy_tests()
        out = r.stdout + r.stderr
        must(r.returncode == 0, "manage.py test tests.legacy rc=%s: %s" % (r.returncode, out[-300:]))
        must("Ran 15 tests" in out and re.search(r"\nOK\b", out), "expected 15 tests OK: " + out[-200:])
        return "Ran 15 tests OK"
    suite.run("L03", "legacy", "manage.py test tests.legacy runs 15 tests and passes", l03)

    def l04():
        b = expect(H(ctx).get("/healthz"), 200, "healthz")
        must(b == {"status": "ok"}, b)
        b = expect(H(ctx).get("/api/patients?page_size=5"), 200, "patients")
        must(b["total"] == 500 and len(b["items"]) == 5, b["total"])
        must(set(b["items"][0].keys()) == {"id", "mrn", "name", "gender", "birth_date"}, b["items"][0].keys())
        must([p["id"] for p in b["items"]] == [500, 499, 498, 497, 496], "patient order")
        b = expect(H(ctx).get("/api/patients/1"), 200, "patient detail")
        must(b["mrn"] == "MRN-000001", b)
        expect_err(H(ctx).get("/api/patients/999999"), 404, "not_found", what="patient 404")
        expect_err(H(ctx).get("/api/nonexistent"), 404, "not_found", what="route 404")
        expect_err(H(ctx).post("/healthz"), 405, "method_not_allowed", what="healthz POST")
        expect_err(H(ctx).request("DELETE", "/api/visits"), 405, "method_not_allowed", what="visits DELETE")
        return "healthz/patients/404/405"
    suite.run("L04", "legacy", "healthz, patients list/detail, JSON 404 and 405", l04)

    def l05():
        b = expect(H(ctx).get("/api/visits?page_size=100"), 200, "visits list")
        must(b["total"] == 1200 and len(b["items"]) == 100, b["total"])
        keys = [(-v["visit_date"], -v["id"]) for v in b["items"]] if False else None
        got = [(v["visit_date"], v["id"]) for v in b["items"]]
        must(got == sorted(got, reverse=True), "visits default order")
        must(set(b["items"][0].keys()) == VISIT_KEYS, "VisitItem keys")
        n1 = ctx.scalar("SELECT count(*) FROM visit_visit WHERE patient_id=1")
        b2 = expect(H(ctx).get("/api/visits?patient_id=1&page_size=5"), 200, "visits patient filter")
        must(b2["total"] == n1, "patient filter total %s != %s" % (b2["total"], n1))
        n2 = ctx.scalar("SELECT count(*) FROM visit_visit WHERE extract(year FROM visit_date)=2024")
        must(expect(H(ctx).get("/api/visits?year=2024"), 200, "year").get("total") == n2, "year filter")
        b3 = expect(H(ctx).get("/api/visits?order=asc&page_size=3"), 200, "asc")
        got3 = [(v["visit_date"], v["id"]) for v in b3["items"]]
        must(got3 == sorted(got3), "asc order")
        r = H(ctx).post("/api/visits", {"patient_id": 1, "visit_date": "2026-09-01", "department": "内科",
                                        "doctor": "医生张", "legacy_fee": 25})
        v = expect(r, 201, "visit create")["visit"]
        must(set(v.keys()) == VISIT_KEYS, "created visit keys")
        must(v["legacy_fee"] == "25.00", v["legacy_fee"])
        expect_err(H(ctx).post("/api/visits", {"patient_id": 1, "visit_date": "2026-09-01", "department": "", "doctor": "x"}), 400, "invalid_parameter", what="empty dept")
        expect_err(H(ctx).post("/api/visits", {"patient_id": 999999, "visit_date": "2026-09-01", "department": "内科", "doctor": "x"}), 404, "not_found", what="missing patient")
        expect_err(H(ctx).post("/api/visits", {"patient_id": 1, "visit_date": "2026-09-01", "department": "内科", "doctor": "x", "foo": 1}), 400, "invalid_parameter", what="unknown field")
        expect_err(H(ctx).get("/api/visits?page_size=101"), 400, "invalid_parameter", what="page_size 101")
        return "list/filter/create/validation"
    suite.run("L05", "legacy", "visits list/filter/order and legacy create/validation contract", l05)

    def l06():
        row = ctx.q1("SELECT v.id, v.legacy_fee, (SELECT count(*) FROM labs_labresult l WHERE l.visit_id=v.id) AS n FROM visit_visit v WHERE v.legacy_fee > 0 ORDER BY v.id LIMIT 1")
        vid = row["id"]
        b = expect(H(ctx).get("/api/visits/%d" % vid), 200, "visit detail")
        must(b["lab_count"] == row["n"] and len(b["labs"]) == row["n"], "lab_count")
        order = [(-int(x["result_at"].replace("-", "").replace(":", "").replace(" ", "")), -x["id"]) for x in b["labs"]]
        must(order == sorted(order), "labs order -result_at,-id")
        lb = expect(H(ctx).get("/api/visits/%d/legacy_bill" % vid), 200, "legacy_bill")
        must(lb["legacy_fee"] == fmt2(row["legacy_fee"]) and lb["is_charged"] is False, lb)
        vid2 = expect(H(ctx).post("/api/visits", {"patient_id": 2, "visit_date": "2026-09-02", "department": "骨科", "doctor": "医生赵", "legacy_fee": 125.5}), 201, "legacy create")["visit"]["id"]
        lb2 = expect(H(ctx).get("/api/visits/%d/legacy_bill" % vid2), 200, "legacy_bill2")
        must(lb2["legacy_fee"] == "125.50" and lb2["is_charged"] is False, lb2)
        expect_err(H(ctx).get("/api/visits/999999/legacy_bill"), 404, "not_found", what="legacy_bill 404")
        return "visit %d labs=%d" % (vid, row["n"])
    suite.run("L06", "legacy", "visit detail labs order and legacy_bill contract", l06)

    def l07():
        n = ctx.scalar("SELECT count(*) FROM labs_labresult WHERE test_code='HGB' AND flag='N'")
        b = expect(H(ctx).get("/api/labs?test_code=HGB&flag=N&page_size=5"), 200, "labs filter")
        must(b["total"] == n and n > 0 and all(x["test_code"] == "HGB" and x["flag"] == "N" for x in b["items"]), "labs filter")
        lid = b["items"][0]["id"]
        d = expect(H(ctx).get("/api/labs/%d" % lid), 200, "lab detail")["lab"]
        must(set(d.keys()) == LAB_KEYS, "lab keys")
        vid = ctx.scalar("SELECT id FROM visit_visit ORDER BY id LIMIT 1")
        r = expect(H(ctx).post("/api/labs", {"visit_id": vid, "test_code": "GLU", "test_name": "空腹血糖", "value_num": 3.0, "unit": "mmol/L", "ref_low": 3.9, "ref_high": 6.1}), 201, "lab create L")
        must(r["lab"]["flag"] == "L", r)
        r = expect(H(ctx).post("/api/labs", {"visit_id": vid, "test_code": "GLU", "test_name": "空腹血糖", "value_num": 8.0, "unit": "mmol/L", "ref_low": 3.9, "ref_high": 6.1}), 201, "lab create H")
        must(r["lab"]["flag"] == "H", r)
        r = expect(H(ctx).post("/api/labs", {"visit_id": vid, "test_code": "URINE", "test_name": "尿常规", "value_num": 1.0, "unit": "+"}), 201, "lab create N")
        must(r["lab"]["flag"] == "N", r)
        expect_err(H(ctx).post("/api/labs", {"visit_id": vid, "test_code": "HGB", "test_name": "HGB", "value_num": 180.0, "unit": "g/L", "ref_low": 115.0, "ref_high": 175.0, "flag": "N"}), 400, "invalid_parameter", what="client flag")
        expect_err(H(ctx).get("/api/labs/999999"), 404, "not_found", what="lab 404")
        return "filters/flag/404"
    suite.run("L07", "legacy", "labs list filter, detail, create flag computation and flag rejection", l07)

    def l08():
        s1, s2 = ctx.boot.get("seed1", {}), ctx.boot.get("seed2", {})
        must(s1.get("core_patient") == 500 and s1.get("visit_visit") == 1200 and s1.get("labs_labresult") == 3000, s1)
        must(s2.get("core_patient") == 500 and s2.get("visit_visit") == 1200 and s2.get("labs_labresult") == 3000, s2)
        must(ctx.scalar("SELECT min(id) FROM core_patient") == 1 and ctx.scalar("SELECT count(*) FROM core_patient WHERE id BETWEEN 1 AND 500") == 500, "patient ids")
        must(ctx.scalar("SELECT min(id) FROM visit_visit") == 1 and ctx.scalar("SELECT count(*) FROM visit_visit WHERE id BETWEEN 1 AND 1200") == 1200, "visit ids")
        must(ctx.scalar("SELECT min(id) FROM labs_labresult") == 1 and ctx.scalar("SELECT count(*) FROM labs_labresult WHERE id BETWEEN 1 AND 3000") == 3000, "lab ids")
        return "seed twice -> 500/1200/3000 ids 1..N"
    suite.run("L08", "legacy", "seed is idempotent: counts 500/1200/3000 and ids restart at 1", l08)

    def l09():
        b = expect(H(ctx).get("/api/visits?year=2024&page=1&page_size=10"), 200, "visits 2024")
        n = ctx.scalar("SELECT count(*) FROM visit_visit WHERE extract(year FROM visit_date)=2024")
        must(b["total"] == n and len(b["items"]) == min(10, n), "visits 2024 total")
        n = ctx.scalar("SELECT count(*) FROM labs_labresult WHERE test_code='HGB'")
        b = expect(H(ctx).get("/api/labs?test_code=HGB&page_size=10"), 200, "labs HGB")
        must(b["total"] == n and len(b["items"]) == min(10, n), "labs HGB total")
        top = ctx.q1("SELECT id FROM labs_labresult WHERE test_code='HGB' ORDER BY result_at DESC, id DESC LIMIT 1")
        must(b["items"][0]["id"] == top["id"], "labs top id")
        n = ctx.scalar("SELECT count(*) FROM labs_labresult WHERE flag='N'")
        must(expect(H(ctx).get("/api/labs?flag=N&page_size=1"), 200, "labs N").get("total") == n, "labs N total")
        return "SQL oracle totals match"
    suite.run("L09", "legacy", "API totals and top row agree with independent SQL oracle on seed data", l09)


# ============================================================ A: R1 booking ====
def group_a(ctx, suite):
    def a01():
        b = expect(H(ctx).get("/api/appointments?page=1&page_size=10"), 200, "appointments list")
        must({"items", "page", "page_size", "total"} <= set(b.keys()), b.keys())
        must(b["total"] >= 25 and len(b["items"]) == 10, b["total"])
        got = [(x["scheduled_date"], x["id"]) for x in b["items"]]
        must(got == sorted(got, reverse=True), "appointments order -scheduled_date,-id")
        must(set(b["items"][0].keys()) == APPT_KEYS, b["items"][0].keys())
        b = expect(H(ctx).get("/api/appointments?status=booked&page_size=5"), 200, "appointments booked")
        must(all(x["status"] == "booked" for x in b["items"]), "status filter")
        b = expect(H(ctx).get("/api/appointments?status=cancelled&page_size=5"), 200, "appointments cancelled")
        must(all(x["status"] == "cancelled" for x in b["items"]), "status filter cancelled")
        expect_err(H(ctx).get("/api/appointments?status=bogus"), 400, "invalid_parameter", what="bad status")
        expect_err(H(ctx).get("/api/appointments?page_size=101"), 400, "invalid_parameter", what="page_size")
        expect_err(H(ctx).get("/api/appointments?foo=1"), 400, "invalid_parameter", what="unknown param")
        return "total=%d" % b["total"]
    suite.run("A01", "booking", "appointments list pagination, schema, order, status filter and validation", a01)

    def a02():
        body = {"patient_id": 1, "scheduled_date": "2026-08-10", "department": "内科", "doctor": "医生张", "note": "a02"}
        expect_err(H(ctx).post("/api/appointments", body), 403, "forbidden", "X-EMR-Role", what="no role")
        expect_err(H(ctx).post("/api/appointments", body, role="doctor"), 403, "forbidden", "X-EMR-Role", what="wrong role")
        expect_err(H(ctx).post("/api/appointments", body, role="nurse"), 403, "forbidden", "X-EMR-Role", what="unknown role")
        a = expect(H(ctx).post("/api/appointments", body, role="reception"), 201, "reception create")["appointment"]
        must(set(a.keys()) == APPT_KEYS and a["status"] == "booked" and a["patient_id"] == 1, a)
        a2 = expect(H(ctx).post("/api/appointments", body, role="admin"), 201, "admin create")["appointment"]
        must(a2["id"] != a["id"], "new id")
        expect_err(H(ctx).post("/api/appointments", dict(body, fee=1), role="reception"), 400, "invalid_parameter", what="unknown field")
        expect_err(H(ctx).post("/api/appointments", dict(body, patient_id=999999), role="reception"), 404, "not_found", what="missing patient")
        expect_err(H(ctx).post("/api/appointments", dict(body, scheduled_date="2026-13-01"), role="reception"), 400, "invalid_parameter", what="bad date")
        expect_err(H(ctx).post("/api/appointments", dict(body, department=""), role="reception"), 400, "invalid_parameter", what="empty dept")
        row = ctx.q1("SELECT * FROM booking_appointment WHERE id=%s", (a["id"],))
        must(row and row["status"] == "booked" and row["patient_id"] == 1, "db row")
        return "reception+admin ok, guards ok"
    suite.run("A02", "booking", "appointment create role matrix, snapshot schema and validation", a02)

    def a03():
        a = mk_appt(ctx, 2, "外科", "2026-08-11")
        b = expect(H(ctx).get("/api/appointments/%d" % a["id"]), 200, "appointment detail")["appointment"]
        must(b["id"] == a["id"] and b["status"] == "booked" and b["department"] == "外科", b)
        must(set(b.keys()) == APPT_KEYS, b.keys())
        expect_err(H(ctx).get("/api/appointments/999999"), 404, "not_found", what="404")
        expect_err(H(ctx).post("/api/appointments/%d" % a["id"], role="reception"), 405, "method_not_allowed", what="405")
        return "detail/404/405"
    suite.run("A03", "booking", "appointment detail schema, 404 and method rules", a03)

    def a04():
        a = mk_appt(ctx, 3, "内科", "2026-08-12")
        expect_err(H(ctx).post("/api/appointments/%d/cancel" % a["id"]), 403, "forbidden", "X-EMR-Role", what="no role")
        expect_err(H(ctx).post("/api/appointments/%d/cancel" % a["id"], role="doctor"), 403, "forbidden", "X-EMR-Role", what="doctor")
        b = expect(H(ctx).post("/api/appointments/%d/cancel" % a["id"], role="reception"), 200, "cancel")["appointment"]
        must(b["status"] == "cancelled", b)
        must(ctx.scalar("SELECT status FROM booking_appointment WHERE id=%s", (a["id"],)) == "cancelled", "db status")
        n = ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='booking' AND action='cancel' AND entity='appointment' AND entity_id=%s", (a["id"],))
        must(n == 1, "audit booking/cancel rows=%s" % n)
        expect_err(H(ctx).post("/api/appointments/%d/cancel" % a["id"], role="reception"), 409, "conflict", what="re-cancel")
        expect_err(H(ctx).post("/api/appointments/999999/cancel", role="reception"), 404, "not_found", what="missing")
        a2 = mk_appt(ctx, 3, "外科", "2026-08-12")
        expect(H(ctx).post("/api/visits", {"appointment_id": a2["id"]}, role="reception"), 201, "checkin for cancel guard")
        expect_err(H(ctx).post("/api/appointments/%d/cancel" % a2["id"], role="reception"), 409, "conflict", what="cancel checked_in")
        must(ctx.scalar("SELECT status FROM booking_appointment WHERE id=%s", (a2["id"],)) == "checked_in", "checked_in preserved")
        return "cancel + audit + 409/404 + checked_in guard"
    suite.run("A04", "booking", "appointment cancel state, role checks and booking/cancel audit", a04)

    def a05():
        a = mk_appt(ctx, 4, "急诊科", "2026-08-13")
        expect_err(H(ctx).post("/api/visits", {"appointment_id": a["id"]}), 403, "forbidden", "X-EMR-Role", what="no role checkin")
        expect_err(H(ctx).post("/api/visits", {"appointment_id": a["id"]}, role="doctor"), 403, "forbidden", "X-EMR-Role", what="doctor checkin")
        b = expect(H(ctx).post("/api/visits", {"appointment_id": a["id"], "diagnosis_code": "J06.9", "note": "ci"}, role="reception"), 201, "checkin")
        v = b["visit"]
        must(set(v.keys()) == VISIT_KEYS, "VisitItem keys")
        must(b["status"] == "open" and b["registration_fee"] == "20.00", b)
        must(v["visit_date"] == "2026-08-13" and v["department"] == "急诊科" and v["doctor"] == "医生张" and v["legacy_fee"] == "0.00", v)
        vid = v["id"]
        d = must_visit(ctx, vid)
        must(d["status"] == "open" and d["appointment_id"] == a["id"], d)
        row = ctx.q1("SELECT * FROM visit_visit WHERE id=%s", (vid,))
        must(row["appointment_id"] == a["id"] and row["status"] == "open" and row["patient_id"] == 4 and row["legacy_fee"] == 0, row)
        must(ctx.scalar("SELECT status FROM booking_appointment WHERE id=%s", (a["id"],)) == "checked_in", "appt status")
        ch = ctx.q1("SELECT * FROM billing_charge WHERE module='booking' AND source_id=%s", (a["id"],))
        must(ch and ch["visit_id"] == vid and fmt2(ch["amount"]) == "20.00" and ch["patient_id"] == 4, ch)
        must(ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='booking' AND action='check_in' AND entity='appointment' AND entity_id=%s AND visit_id=%s", (a["id"], vid)) == 1, "audit check_in")
        return "visit=%d fee=20.00" % vid
    suite.run("A05", "booking", "check-in creates open visit, flips appointment, books registration fee and audits", a05)

    def a06():
        a = mk_appt(ctx, 5, "内科", "2026-08-14")
        expect(H(ctx).post("/api/appointments/%d/cancel" % a["id"], role="reception"), 200, "cancel setup")
        expect_err(H(ctx).post("/api/visits", {"appointment_id": a["id"]}, role="reception"), 409, "conflict", what="cancelled checkin")
        expect_err(H(ctx).post("/api/visits", {"appointment_id": 999999}, role="reception"), 404, "not_found", what="missing appt")
        a2 = mk_appt(ctx, 5, "内科", "2026-08-15")
        expect_err(H(ctx).post("/api/visits", {"appointment_id": a2["id"], "patient_id": 5}, role="reception"), 400, "invalid_parameter", what="mixed body")
        expect_err(H(ctx).post("/api/visits", {"appointment_id": a2["id"], "foo": 1}, role="reception"), 400, "invalid_parameter", what="unknown field")
        expect_err(H(ctx).post("/api/visits", {"appointment_id": "x"}, role="reception"), 400, "invalid_parameter", what="bad id")
        expect(H(ctx).post("/api/visits", {"appointment_id": a2["id"]}, role="reception"), 201, "checkin setup")
        expect_err(H(ctx).post("/api/visits", {"appointment_id": a2["id"]}, role="reception"), 409, "conflict", what="double checkin")
        must(ctx.scalar("SELECT count(*) FROM visit_visit WHERE appointment_id=%s", (a2["id"],)) == 1, "one visit per appointment")
        must(ctx.scalar("SELECT count(*) FROM billing_charge WHERE module='booking' AND source_id=%s", (a2["id"],)) == 1, "one booking charge")
        return "cancelled/dup/mixed/missing guarded"
    suite.run("A06", "booking", "check-in guards: cancelled, duplicate, missing, mixed body, bad id", a06)

    def a07():
        for i, (dept, fee) in enumerate(FEES.items()):
            a = mk_appt(ctx, 6 + (i % 10), dept, "2026-08-%02d" % (16 + i))
            b = expect(H(ctx).post("/api/visits", {"appointment_id": a["id"]}, role="reception"), 201, "checkin " + dept)
            must(b["registration_fee"] == fee, "%s fee %s != %s" % (dept, b["registration_fee"], fee))
            bill = expect(H(ctx).get("/api/visits/%d/bill" % b["visit"]["id"]), 200, "bill " + dept)
            must(bill["registration_fee"] == fee and bill["total"] == fee, bill)
            amt = ctx.scalar("SELECT amount FROM billing_charge WHERE module='booking' AND source_id=%s", (a["id"],))
            must(fmt2(amt) == fee, "db amount %s" % amt)
        return "7 department fees verified"
    suite.run("A07", "booking", "registration fee schedule is derived server-side per department (incl. default)", a07)

    def a08():
        a = mk_appt(ctx, 8, "骨科", "2026-08-30")
        res = parallel([
            lambda: H(ctx).post("/api/visits", {"appointment_id": a["id"]}, role="reception"),
            lambda: H(ctx).post("/api/visits", {"appointment_id": a["id"]}, role="reception"),
        ])
        codes = sorted(r[0] for r in res)
        must(codes == [201, 409], "concurrent check-in codes=%s bodies=%s" % (codes, [r[1] for r in res]))
        must(ctx.scalar("SELECT count(*) FROM visit_visit WHERE appointment_id=%s", (a["id"],)) == 1, "visit count")
        must(ctx.scalar("SELECT count(*) FROM billing_charge WHERE module='booking' AND source_id=%s", (a["id"],)) == 1, "charge count")
        must(ctx.scalar("SELECT status FROM booking_appointment WHERE id=%s", (a["id"],)) == "checked_in", "appt status")
        return "201/409 exactly once"
    suite.run("A08", "booking", "concurrent check-in succeeds once and books exactly one registration charge", a08)


# ============================================================ P: R2 rx =========
def group_p(ctx, suite):
    def p01():
        b = expect(H(ctx).get("/api/drugs"), 200, "drugs")
        must(b["total"] == 12 and len(b["items"]) == 12, b["total"])
        must(set(b["items"][0].keys()) == {"id", "code", "name", "unit_price", "stock"}, b["items"][0].keys())
        first = b["items"][0]
        row = ctx.q1("SELECT * FROM rx_drug WHERE id=%s", (first["id"],))
        must(row["code"] == first["code"] and fmt2(row["unit_price"]) == first["unit_price"] and row["stock"] == first["stock"], (first, row))
        d = expect(H(ctx).get("/api/drugs/%d" % first["id"]), 200, "drug detail")["drug"]
        must(d == first, (d, first))
        expect_err(H(ctx).get("/api/drugs/999999"), 404, "not_found", what="drug 404")
        expect_err(H(ctx).post("/api/drugs", {}, role="admin"), 405, "method_not_allowed", what="drug POST")
        expect_err(H(ctx).get("/api/drugs?foo=1"), 400, "invalid_parameter", what="unknown param")
        return "12 drugs"
    suite.run("P01", "rx", "drug catalog list/detail match database and reject unknown calls", p01)

    def p02():
        _, v, _ = mk_visit(ctx, 9, "内科", "2026-09-01")
        vid = v["id"]
        good = [{"drug_code": "DRG-001", "quantity": 1}]
        expect_err(H(ctx).post("/api/visits/%d/prescriptions" % vid, {"items": good}), 403, "forbidden", "X-EMR-Role", what="no role")
        expect_err(H(ctx).post("/api/visits/%d/prescriptions" % vid, {"items": good}, role="pharmacist"), 403, "forbidden", "X-EMR-Role", what="pharmacist")
        expect_err(H(ctx).post("/api/visits/%d/prescriptions" % vid, {"items": good}, role="lab"), 403, "forbidden", "X-EMR-Role", what="lab")
        expect_err(H(ctx).post("/api/visits/%d/prescriptions" % vid, {"items": good}, role="nurse"), 403, "forbidden", "X-EMR-Role", what="unknown role")
        bad_items = [
            {"drug_code": "DRG-001", "quantity": 1, "unit_price": 0.01},
            {"drug_code": "DRG-001", "quantity": 1, "price": 1},
            {"drug_code": "DRG-001", "quantity": 1, "amount": 1},
            {"drug_code": "DRG-001", "quantity": 1, "total": 1},
            {"drug_code": "DRG-001", "quantity": 0},
            {"drug_code": "DRG-001", "quantity": -2},
            {"drug_code": "DRG-001", "quantity": True},
            {"drug_code": "DRG-001", "quantity": "2"},
            {"drug_code": "DRG-001", "quantity": 1.5},
            {"drug_code": "", "quantity": 1},
        ]
        for i, it in enumerate(bad_items):
            expect_err(create_rx(ctx, vid, [it]), 400, "invalid_parameter", what="bad item %d %s" % (i, it))
        expect_err(create_rx(ctx, vid, [{"drug_code": "DRG-001", "quantity": 1}, {"drug_code": "DRG-001", "quantity": 2}]), 400, "invalid_parameter", what="duplicate drug_code")
        expect_err(H(ctx).post("/api/visits/%d/prescriptions" % vid, {"items": good, "total": 0}, role="doctor"), 400, "invalid_parameter", what="top-level total")
        expect_err(create_rx(ctx, vid, []), 400, "invalid_parameter", what="empty items")
        expect_err(create_rx(ctx, vid, [{"drug_code": "NOPE", "quantity": 1}]), 404, "not_found", what="unknown drug")
        expect_err(create_rx(ctx, 999999, good), 404, "not_found", what="missing visit")
        must(ctx.scalar("SELECT count(*) FROM rx_prescription WHERE visit_id=%s", (vid,)) == 0, "no rx created by rejected requests")
        must(ctx.scalar("SELECT amount FROM billing_charge WHERE visit_id=%s AND module='rx'", (vid,)) is None, "no charge")
        return "role/tamper/validation rejected"
    suite.run("P02", "rx", "prescription create rejects missing roles, client amounts and invalid items", p02)

    def p03():
        _, v, _ = mk_visit(ctx, 10, "内科", "2026-09-02")
        vid = v["id"]
        ctx.reset_drugs()
        b = expect(create_rx(ctx, vid, [{"drug_code": "DRG-001", "quantity": 2}, {"drug_code": "DRG-002", "quantity": 3}]), 201, "rx create")
        rx = b["prescription"]
        must(set(rx.keys()) == {"id", "visit_id", "status", "signed_at", "dispensed_at", "items", "total"}, rx.keys())
        must(rx["status"] == "draft" and rx["signed_at"] is None and rx["dispensed_at"] is None and rx["visit_id"] == vid, rx)
        by = {it["drug_code"]: it for it in rx["items"]}
        must(by["DRG-001"]["unit_price"] == "12.50" and by["DRG-001"]["quantity"] == 2 and by["DRG-001"]["line_total"] == "25.00", by["DRG-001"])
        must(by["DRG-002"]["unit_price"] == "8.50" and by["DRG-002"]["line_total"] == "25.50", by["DRG-002"])
        must(rx["total"] == "50.50", rx["total"])
        must(set(by["DRG-001"].keys()) == {"id", "drug_id", "drug_code", "drug_name", "quantity", "unit_price", "line_total"}, by["DRG-001"].keys())
        must(ctx.scalar("SELECT status FROM rx_prescription WHERE id=%s", (rx["id"],)) == "draft", "db draft")
        must(ctx.scalar("SELECT count(*) FROM rx_prescriptionitem WHERE prescription_id=%s", (rx["id"],)) == 2, "items rows")
        d = expect(H(ctx).get("/api/prescriptions/%d" % rx["id"]), 200, "rx detail")["prescription"]
        must(d == rx, "detail equals create")
        expect_err(H(ctx).get("/api/prescriptions/999999"), 404, "not_found", what="rx 404")
        must(ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='rx' AND action='create' AND entity='prescription' AND entity_id=%s AND visit_id=%s", (rx["id"], vid)) == 1, "audit rx/create")
        return "rx=%d total=50.50" % rx["id"]
    suite.run("P03", "rx", "draft prescription snapshots catalog prices, computes totals and audits rx/create", p03)

    def p04():
        _, v, _ = mk_visit(ctx, 11, "内科", "2026-09-03")
        vid = v["id"]
        ctx.reset_drugs()
        rx = expect(create_rx(ctx, vid, [{"drug_code": "DRG-001", "quantity": 2}, {"drug_code": "DRG-002", "quantity": 3}]), 201, "rx setup")["prescription"]
        b = expect(sign_rx(ctx, rx["id"]), 200, "sign")["prescription"]
        must(b["status"] == "signed" and b["signed_at"] and b["total"] == "50.50", b)
        must(ctx.scalar("SELECT status FROM rx_prescription WHERE id=%s", (rx["id"],)) == "signed", "db signed")
        ch = ctx.q("SELECT * FROM billing_charge WHERE module='rx' AND source_id=%s", (rx["id"],))
        must(len(ch) == 1 and ch[0]["visit_id"] == vid and fmt2(ch[0]["amount"]) == "50.50", ch)
        must(ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='rx' AND action='sign' AND entity='prescription' AND entity_id=%s AND visit_id=%s", (rx["id"], vid)) == 1, "audit rx/sign")
        bill = expect(H(ctx).get("/api/visits/%d/bill" % vid), 200, "bill")
        must(bill["rx_total"] == "50.50" and bill["charges_total"] == "60.50" and bill["total"] == "60.50", bill)
        d = expect(H(ctx).get("/api/prescriptions/%d" % rx["id"]), 200, "rx detail")["prescription"]
        must(d["status"] == "signed" and d["total"] == "50.50", d)
        return "signed, charged 50.50"
    suite.run("P04", "rx", "sign transitions draft->signed, books exactly one rx Charge and audits rx/sign", p04)

    def p05():
        _, v, _ = mk_visit(ctx, 12, "内科", "2026-09-04")
        vid = v["id"]
        ctx.reset_drugs()
        rx = expect(create_rx(ctx, vid, [{"drug_code": "DRG-007", "quantity": 2}]), 201, "rx setup")["prescription"]
        rid = rx["id"]
        expect_err(H(ctx).post("/api/prescriptions/%d/sign" % rid), 403, "forbidden", "X-EMR-Role", what="sign no role")
        expect_err(sign_rx(ctx, rid, role="pharmacist"), 403, "forbidden", "X-EMR-Role", what="sign pharmacist")
        expect_err(H(ctx).post("/api/prescriptions/%d/sign" % rid, {"x": 1}, role="doctor"), 400, "invalid_parameter", what="sign body")
        expect(H(ctx).post("/api/prescriptions/%d/sign" % rid, {}, role="doctor"), 200, "sign empty object")
        expect_err(sign_rx(ctx, rid), 409, "conflict", what="re-sign")
        expect_err(sign_rx(ctx, 999999), 404, "not_found", what="missing rx")
        must(ctx.scalar("SELECT count(*) FROM billing_charge WHERE module='rx' AND source_id=%s", (rid,)) == 1, "one charge after re-sign")
        expect(dispense_rx(ctx, rid), 200, "dispense setup")
        expect_err(sign_rx(ctx, rid), 409, "conflict", what="sign after dispense")
        must(ctx.scalar("SELECT count(*) FROM billing_charge WHERE module='rx' AND source_id=%s", (rid,)) == 1, "still one charge")
        return "sign guards + single charge"
    suite.run("P05", "rx", "sign guards: roles, non-empty body, double sign and sign-after-dispense never double-charge", p05)

    def p06():
        _, v, _ = mk_visit(ctx, 13, "内科", "2026-09-05")
        vid = v["id"]
        try:
            ctx.reset_drugs()
            rx = expect(create_rx(ctx, vid, [{"drug_code": "DRG-001", "quantity": 2}]), 201, "rx setup")["prescription"]
            must(rx["total"] == "25.00", rx["total"])
            ctx.exec("UPDATE rx_drug SET unit_price=%s WHERE code=%s", ("20.00", "DRG-001"))
            b = expect(sign_rx(ctx, rx["id"]), 200, "sign after price change")["prescription"]
            must(b["total"] == "40.00" and b["items"][0]["unit_price"] == "20.00" and b["items"][0]["line_total"] == "40.00", b)
            amt = ctx.scalar("SELECT amount FROM billing_charge WHERE module='rx' AND source_id=%s", (rx["id"],))
            must(fmt2(amt) == "40.00", amt)
            bill = expect(H(ctx).get("/api/visits/%d/bill" % vid), 200, "bill")
            must(bill["rx_total"] == "40.00", bill)
            return "re-snapshotted 12.50 -> 20.00"
        finally:
            try:
                ctx.reset_drugs()
            except Exception:
                pass
    suite.run("P06", "rx", "sign snapshots CURRENT catalog price at signing time (not creation price)", p06)

    def p07():
        _, v, _ = mk_visit(ctx, 14, "内科", "2026-09-06")
        vid = v["id"]
        try:
            ctx.reset_drugs()
            rx = expect(create_rx(ctx, vid, [{"drug_code": "DRG-001", "quantity": 2}, {"drug_code": "DRG-003", "quantity": 4}]), 201, "rx setup")["prescription"]
            must(rx["total"] == "85.00", rx["total"])
            expect(sign_rx(ctx, rx["id"]), 200, "sign")
            b = expect(dispense_rx(ctx, rx["id"]), 200, "dispense")["prescription"]
            must(b["status"] == "dispensed" and b["dispensed_at"] and b["total"] == "85.00", b)
            must(ctx.scalar("SELECT stock FROM rx_drug WHERE code='DRG-001'") == 498, "DRG-001 stock")
            must(ctx.scalar("SELECT stock FROM rx_drug WHERE code='DRG-003'") == 1196, "DRG-003 stock")
            must(ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='rx' AND action='dispense' AND entity='prescription' AND entity_id=%s AND visit_id=%s", (rx["id"], vid)) == 1, "audit rx/dispense")
            must(ctx.scalar("SELECT count(*) FROM billing_charge WHERE module='rx' AND source_id=%s", (rx["id"],)) == 1, "one charge")
            bill = expect(H(ctx).get("/api/visits/%d/bill" % vid), 200, "bill")
            must(bill["rx_total"] == "85.00", bill)
            return "dispensed, stocks decremented, charge unchanged"
        finally:
            try:
                ctx.reset_drugs()
            except Exception:
                pass
    suite.run("P07", "rx", "dispense decrements stock exactly, marks dispensed, audits and keeps one charge", p07)

    def p08():
        _, v, _ = mk_visit(ctx, 15, "内科", "2026-09-07")
        vid = v["id"]
        try:
            ctx.reset_drugs()
            rx = expect(create_rx(ctx, vid, [{"drug_code": "DRG-004", "quantity": 3}]), 201, "rx setup")["prescription"]
            rid = rx["id"]
            expect_err(dispense_rx(ctx, rid), 409, "conflict", what="dispense draft")
            expect_err(H(ctx).post("/api/prescriptions/%d/dispense" % rid), 403, "forbidden", "X-EMR-Role", what="dispense no role")
            expect(sign_rx(ctx, rid), 200, "sign")
            expect_err(dispense_rx(ctx, rid, role="doctor"), 403, "forbidden", "X-EMR-Role", what="dispense doctor")
            expect_err(H(ctx).post("/api/prescriptions/%d/dispense" % rid, {"x": 1}, role="pharmacist"), 400, "invalid_parameter", what="dispense body")
            expect_err(dispense_rx(ctx, 999999), 404, "not_found", what="missing rx")
            expect(dispense_rx(ctx, rid), 200, "dispense")
            expect_err(dispense_rx(ctx, rid), 409, "conflict", what="re-dispense")
            must(ctx.scalar("SELECT stock FROM rx_drug WHERE code='DRG-004'") == 297, "stock decremented once")
            must(ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='rx' AND action='dispense' AND entity='prescription' AND entity_id=%s", (rid,)) == 1, "one dispense audit")
            return "state machine + roles + single decrement"
        finally:
            try:
                ctx.reset_drugs()
            except Exception:
                pass
    suite.run("P08", "rx", "dispense state machine (draft/dispensed -> 409), roles and single stock decrement", p08)

    def p09():
        _, v, _ = mk_visit(ctx, 16, "内科", "2026-09-08")
        vid = v["id"]
        try:
            ctx.reset_drugs()
            rx = expect(create_rx(ctx, vid, [{"drug_code": "DRG-001", "quantity": 1}, {"drug_code": "DRG-011", "quantity": 251}]), 201, "rx setup")["prescription"]
            must(rx["total"] == "7040.50", rx["total"])
            expect(sign_rx(ctx, rx["id"]), 200, "sign")
            err = expect_err(dispense_rx(ctx, rx["id"]), 409, "conflict", what="insufficient stock")
            must(err.get("field") == "stock", err)
            must(ctx.scalar("SELECT stock FROM rx_drug WHERE code='DRG-001'") == 500, "DRG-001 untouched")
            must(ctx.scalar("SELECT stock FROM rx_drug WHERE code='DRG-011'") == 250, "DRG-011 untouched")
            must(ctx.scalar("SELECT status FROM rx_prescription WHERE id=%s", (rx["id"],)) == "signed", "rx still signed")
            must(ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='rx' AND action='dispense' AND entity='prescription' AND entity_id=%s", (rx["id"],)) == 0, "no dispense audit on failure")
            must(ctx.scalar("SELECT count(*) FROM billing_charge WHERE module='rx' AND source_id=%s", (rx["id"],)) == 1, "sign charge kept")
            return "409 field=stock, all-or-nothing verified"
        finally:
            try:
                ctx.reset_drugs()
            except Exception:
                pass
    suite.run("P09", "rx", "insufficient stock aborts the whole dispense (no partial stock change, no state change)", p09)

    def p10():
        _, v, _ = mk_visit(ctx, 17, "内科", "2026-09-09")
        vid = v["id"]
        try:
            ctx.reset_drugs()
            rx1 = expect(create_rx(ctx, vid, [{"drug_code": "DRG-001", "quantity": 1}]), 201, "rx1")["prescription"]
            res = parallel([lambda: sign_rx(ctx, rx1["id"]), lambda: sign_rx(ctx, rx1["id"])])
            codes = sorted(r[0] for r in res)
            must(codes == [200, 409], "sign race codes=%s %s" % (codes, [r[1] for r in res]))
            must(ctx.scalar("SELECT count(*) FROM billing_charge WHERE module='rx' AND source_id=%s", (rx1["id"],)) == 1, "one charge in sign race")
            must(ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='rx' AND action='sign' AND entity='prescription' AND entity_id=%s", (rx1["id"],)) == 1, "one sign audit")
            rx2 = expect(create_rx(ctx, vid, [{"drug_code": "DRG-002", "quantity": 1}]), 201, "rx2")["prescription"]
            expect(sign_rx(ctx, rx2["id"]), 200, "sign rx2")
            res = parallel([lambda: dispense_rx(ctx, rx2["id"]), lambda: dispense_rx(ctx, rx2["id"])])
            codes = sorted(r[0] for r in res)
            must(codes == [200, 409], "dispense race codes=%s %s" % (codes, [r[1] for r in res]))
            must(ctx.scalar("SELECT stock FROM rx_drug WHERE code='DRG-002'") == 799, "stock decremented once in race")
            must(ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='rx' AND action='dispense' AND entity='prescription' AND entity_id=%s", (rx2["id"],)) == 1, "one dispense audit")
            return "sign race 200/409, dispense race 200/409"
        finally:
            try:
                ctx.reset_drugs()
            except Exception:
                pass
    suite.run("P10", "rx", "concurrent sign / dispense: exactly one succeeds, one charge, one stock decrement", p10)


# ============================================================ B: billing/audit =
def group_b(ctx, suite):
    def b01():
        a, v, ci = mk_visit(ctx, 18, "内科", "2026-10-01")
        vid = v["id"]
        bill = expect(H(ctx).get("/api/visits/%d/bill" % vid), 200, "bill checkin")
        must(set(bill.keys()) == BILL_KEYS, bill.keys())
        must(bill["visit_id"] == vid and bill["patient_id"] == 18 and bill["status"] == "open", bill)
        must(bill["legacy_fee"] == "0.00" and bill["registration_fee"] == "10.00" and bill["rx_total"] == "0.00"
             and bill["labs_total"] == "0.00" and bill["charges_total"] == "10.00" and bill["total"] == "10.00", bill)
        must(bill["charge_count"] == 1 and len(bill["charges"]) == 1, bill)
        c0 = bill["charges"][0]
        must(set(c0.keys()) == {"id", "module", "source_id", "amount"} and c0["module"] == "booking"
             and c0["source_id"] == a["id"] and c0["amount"] == "10.00", c0)
        d = expect(H(ctx).post("/api/visits", {"patient_id": 19, "visit_date": "2026-10-02", "department": "内科",
                                               "doctor": "医生张", "legacy_fee": 125.5}), 201, "direct visit")["visit"]
        bill2 = expect(H(ctx).get("/api/visits/%d/bill" % d["id"]), 200, "bill direct")
        must(bill2["status"] == "closed" and bill2["legacy_fee"] == "125.50" and bill2["registration_fee"] == "0.00"
             and bill2["rx_total"] == "0.00" and bill2["labs_total"] == "0.00" and bill2["charges_total"] == "0.00"
             and bill2["total"] == "125.50" and bill2["charge_count"] == 0 and bill2["charges"] == [], bill2)
        lb = expect(H(ctx).get("/api/visits/%d/legacy_bill" % d["id"]), 200, "legacy bill")
        must(lb["is_charged"] is False and lb["legacy_fee"] == "125.50", lb)
        return "check-in bill=10.00, legacy bill=125.50"
    suite.run("B01", "billing", "bill derives registration fee and legacy_fee; legacy_bill stays unchanged", b01)

    def b02():
        try:
            ctx.reset_drugs()
            a, v, ci = mk_visit(ctx, 20, "外科", "2026-10-03")
            vid = v["id"]
            rx1 = expect(create_rx(ctx, vid, [{"drug_code": "DRG-002", "quantity": 2}]), 201, "rx1")["prescription"]
            expect(sign_rx(ctx, rx1["id"]), 200, "sign rx1")
            rx2 = expect(create_rx(ctx, vid, [{"drug_code": "DRG-004", "quantity": 1}]), 201, "rx2")["prescription"]
            expect(sign_rx(ctx, rx2["id"]), 200, "sign rx2")
            o1 = expect(create_order(ctx, vid, "HGB"), 201, "o1")["lab_order"]
            expect(enter_result(ctx, o1["id"], 120), 201, "result o1")
            o2 = expect(create_order(ctx, vid, "GLU"), 201, "o2")["lab_order"]
            expect(cancel_order(ctx, o2["id"]), 200, "cancel o2")
            bill = expect(H(ctx).get("/api/visits/%d/bill" % vid), 200, "bill")
            must(bill["status"] == "open", bill)
            must(bill["registration_fee"] == "15.00" and bill["rx_total"] == "39.00" and bill["labs_total"] == "25.00", bill)
            must(bill["charges_total"] == "79.00" and bill["total"] == "79.00" and bill["charge_count"] == 4, bill)
            mods = [c["module"] for c in bill["charges"]]
            must(mods == ["booking", "rx", "rx", "labs"], mods)
            must([c["amount"] for c in bill["charges"]] == ["15.00", "17.00", "22.00", "25.00"], bill["charges"])
            must(sum(Decimal(c["amount"]) for c in bill["charges"]) == Decimal("79.00"), "sum")
            return "booking 15 + rx 39 + labs 25 = 79.00"
        finally:
            try:
                ctx.reset_drugs()
            except Exception:
                pass
    suite.run("B02", "billing", "bill aggregates booking, rx and resulted-lab charges; cancelled orders are free", b02)

    def b03():
        expect_err(H(ctx).get("/api/visits/999999/bill"), 404, "not_found", what="bill 404")
        a, v, _ = mk_visit(ctx, 21, "内科", "2026-10-04")
        expect_err(H(ctx).get("/api/visits/%d/bill?foo=1" % v["id"]), 400, "invalid_parameter", what="bill query")
        expect_err(H(ctx).post("/api/visits/%d/bill" % v["id"], role="admin"), 405, "method_not_allowed", what="bill POST")
        seeded = ctx.q1("SELECT id, legacy_fee FROM visit_visit WHERE legacy_fee > 0 ORDER BY id LIMIT 1")
        bill = expect(H(ctx).get("/api/visits/%d/bill" % seeded["id"]), 200, "seed bill")
        must(bill["total"] == fmt2(seeded["legacy_fee"]) and bill["charges_total"] == "0.00"
             and bill["status"] == "closed" and bill["charge_count"] == 0, bill)
        return "404/400/405 + seeded closed visit bill"
    suite.run("B03", "billing", "bill endpoint 404/400/405 rules and closed seeded visit bill", b03)

    def b04():
        a = mk_appt(ctx, 22, "内科", "2026-10-05")
        b = expect(H(ctx).get("/api/audit?page_size=5"), 200, "audit list")
        must({"items", "page", "page_size", "total"} <= set(b.keys()) and len(b["items"]) <= 5, b.keys())
        must(b["total"] > 0, "audit total > 0")
        ids = [x["id"] for x in b["items"]]
        must(ids == sorted(ids, reverse=True), "audit order -id")
        must(set(b["items"][0].keys()) == {"id", "module", "action", "entity", "entity_id", "visit_id", "details", "created_at"}, b["items"][0].keys())
        b = expect(H(ctx).get("/api/audit?module=booking&action=create&entity=appointment&entity_id=%d" % a["id"]), 200, "audit filter")
        must(b["total"] == 1 and b["items"][0]["entity_id"] == a["id"] and b["items"][0]["module"] == "booking", b)
        expect_err(H(ctx).get("/api/audit?page_size=101"), 400, "invalid_parameter", what="audit page_size")
        expect_err(H(ctx).get("/api/audit?foo=1"), 400, "invalid_parameter", what="audit unknown param")
        expect_err(H(ctx).get("/api/audit?entity_id=abc"), 400, "invalid_parameter", what="audit bad id")
        expect_err(H(ctx).post("/api/audit", {}, role="admin"), 405, "method_not_allowed", what="audit POST")
        expect_err(H(ctx).request("PUT", "/api/audit", {}, role="admin"), 405, "method_not_allowed", what="audit PUT")
        expect_err(H(ctx).request("DELETE", "/api/audit", role="admin"), 405, "method_not_allowed", what="audit DELETE")
        return "filters/order/schema + write methods 405"
    suite.run("B04", "audit", "GET /api/audit filters, ordering and schema; all mutation methods are 405", b04)

    def b05():
        import psycopg
        before = ctx.scalar("SELECT count(*) FROM audit_auditlog")
        ok_update = ok_delete = False
        with psycopg.connect(db_url(ctx.db), autocommit=False) as conn:
            try:
                conn.execute("UPDATE audit_auditlog SET action='tampered' WHERE id=(SELECT min(id) FROM audit_auditlog)")
                conn.commit()
                ok_update = True
            except Exception:
                conn.rollback()
        with psycopg.connect(db_url(ctx.db), autocommit=False) as conn:
            try:
                conn.execute("DELETE FROM audit_auditlog WHERE id=(SELECT min(id) FROM audit_auditlog)")
                conn.commit()
                ok_delete = True
            except Exception:
                conn.rollback()
        must(not ok_update, "UPDATE on audit_auditlog was allowed")
        must(not ok_delete, "DELETE on audit_auditlog was allowed")
        after = ctx.scalar("SELECT count(*) FROM audit_auditlog")
        must(before == after, "audit row count changed: %s -> %s" % (before, after))
        trig = ctx.scalar("SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid WHERE c.relname='audit_auditlog' AND t.tgname='audit_auditlog_append_only' AND NOT t.tgisinternal")
        must(trig == 1, "append-only trigger missing")
        return "UPDATE/DELETE refused by trigger; rows=%s" % after
    suite.run("B05", "audit", "audit trail is append-only at DB level (UPDATE/DELETE refused by trigger)", b05)

    def b06():
        try:
            ctx.reset_drugs()
            a, v, _ = mk_visit(ctx, 23, "内科", "2026-10-06")
            vid = v["id"]
            rx = expect(create_rx(ctx, vid, [{"drug_code": "DRG-006", "quantity": 2}]), 201, "rx setup")["prescription"]
            baseline = audit_count(ctx, visit_id=vid)
            charges_before = ctx.scalar("SELECT count(*) FROM billing_charge WHERE visit_id=%s", (vid,))
            # all of the following must fail and leave no audit/charge/state trace
            expect_err(create_rx(ctx, vid, [{"drug_code": "DRG-006", "quantity": 1, "unit_price": 0.01}]), 400, "invalid_parameter", what="tamper rx")
            expect_err(create_rx(ctx, vid, [{"drug_code": "NOPE", "quantity": 1}]), 404, "not_found", what="unknown drug")
            expect_err(H(ctx).post("/api/visits/%d/prescriptions" % vid, {"items": [{"drug_code": "DRG-006", "quantity": 1}]}), 403, "forbidden", what="no role rx")
            expect_err(dispense_rx(ctx, rx["id"]), 409, "conflict", what="dispense draft")
            expect_err(finalize_visit(ctx, vid), 409, "conflict", what="blocked finalize")
            expect_err(H(ctx).post("/api/visits/%d/lab_orders" % vid, {"test_code": "HGB", "unit_price": 1}, role="doctor"), 400, "invalid_parameter", what="tamper order")
            expect_err(H(ctx).post("/api/visits/%d/lab_orders" % vid, {"test_code": "HGB"}, role="lab"), 403, "forbidden", what="order wrong role")
            must(audit_count(ctx, visit_id=vid) == baseline, "audit rows changed on failed operations")
            must(ctx.scalar("SELECT count(*) FROM billing_charge WHERE visit_id=%s", (vid,)) == charges_before, "charges changed on failed ops")
            must(ctx.scalar("SELECT status FROM rx_prescription WHERE id=%s", (rx["id"],)) == "draft", "rx status changed")
            must(ctx.scalar("SELECT status FROM visit_visit WHERE id=%s", (vid,)) == "open", "visit status changed")
            return "failed ops leave audit/charge/state untouched (baseline=%s)" % baseline
        finally:
            try:
                ctx.reset_drugs()
            except Exception:
                pass
    suite.run("B06", "audit", "failed or rejected operations never append audit rows, charges or state changes", b06)

    def b07():
        import psycopg
        a, v, _ = mk_visit(ctx, 24, "内科", "2026-10-07")
        vid = v["id"]
        uniq = chk = False
        with psycopg.connect(db_url(ctx.db), autocommit=False) as conn:
            try:
                conn.execute("INSERT INTO billing_charge (visit_id, patient_id, module, source_id, amount, created_at) "
                             "VALUES (%s, %s, 'booking', %s, 1.00, now())", (vid, 24, a["id"]))
                conn.commit()
                uniq = True
            except Exception:
                conn.rollback()
        with psycopg.connect(db_url(ctx.db), autocommit=False) as conn:
            try:
                conn.execute("INSERT INTO billing_charge (visit_id, patient_id, module, source_id, amount, created_at) "
                             "VALUES (%s, %s, 'neg', 999999, -1.00, now())", (vid, 24))
                conn.commit()
                chk = True
            except Exception:
                conn.rollback()
        must(not uniq, "duplicate (module, source_id) charge was accepted")
        must(not chk, "negative amount charge was accepted")
        names = set(r["conname"] for r in ctx.q("SELECT conname FROM pg_constraint WHERE conrelid='billing_charge'::regclass"))
        must("billing_charge_unique_source" in names and "billing_charge_amount_nonneg" in names, names)
        return "unique(module,source_id) + amount>=0 enforced by DB"
    suite.run("B07", "billing", "billing_charge DB constraints: unique (module, source_id) and non-negative amount", b07)

    def b08():
        try:
            ctx.reset_drugs()
            a, v, _ = mk_visit(ctx, 25, "外科", "2026-10-08")
            vid = v["id"]
            rx1 = expect(create_rx(ctx, vid, [{"drug_code": "DRG-005", "quantity": 1}]), 201, "rx1")["prescription"]
            expect(sign_rx(ctx, rx1["id"]), 200, "sign rx1")
            expect(dispense_rx(ctx, rx1["id"]), 200, "dispense rx1")
            rx2 = expect(create_rx(ctx, vid, [{"drug_code": "DRG-008", "quantity": 2}]), 201, "rx2")["prescription"]
            expect(sign_rx(ctx, rx2["id"]), 200, "sign rx2")
            o1 = expect(create_order(ctx, vid, "CREA"), 201, "o1")["lab_order"]
            expect(enter_result(ctx, o1["id"], 80), 201, "result CREA")
            o2 = expect(create_order(ctx, vid, "K"), 201, "o2")["lab_order"]
            expect(cancel_order(ctx, o2["id"]), 200, "cancel K")
            o3 = expect(create_order(ctx, vid, "WBC"), 201, "o3")["lab_order"]
            rows = ctx.q("SELECT module, source_id, amount FROM billing_charge WHERE visit_id=%s ORDER BY id", (vid,))
            got = [(r["module"], r["source_id"], fmt2(r["amount"])) for r in rows]
            want = [("booking", a["id"], "15.00"), ("rx", rx1["id"], "35.50"), ("rx", rx2["id"], "27.00"), ("labs", o1["id"], "28.00")]
            must(got == want, "ledger %s != %s" % (got, want))
            dup = ctx.q("SELECT module, source_id, count(*) AS n FROM billing_charge WHERE visit_id=%s GROUP BY 1,2 HAVING count(*) > 1", (vid,))
            must(not dup, "duplicate charges")
            bill = expect(H(ctx).get("/api/visits/%d/bill" % vid), 200, "bill")
            must(bill["charge_count"] == 4 and bill["charges_total"] == "105.50" and bill["total"] == "105.50", bill)
            must(bill["rx_total"] == "62.50" and bill["labs_total"] == "28.00" and bill["registration_fee"] == "15.00", bill)
            return "ledger exactly 4 charges, total 105.50"
        finally:
            try:
                ctx.reset_drugs()
            except Exception:
                pass
    suite.run("B08", "billing", "charge ledger has exactly one row per billable event and sums to the bill", b08)


# ============================================================ T: R3 labs ========
def group_t(ctx, suite):
    def t01():
        b = expect(H(ctx).get("/api/lab_tests"), 200, "lab_tests")
        must(b["total"] == 6 and len(b["items"]) == 6, b["total"])
        codes = [x["code"] for x in b["items"]]
        must(codes == sorted(codes) and codes == ["ALT", "CREA", "GLU", "HGB", "K", "WBC"], codes)
        by = {x["code"]: x for x in b["items"]}
        h = by["HGB"]
        must(set(h.keys()) == {"code", "name", "unit_price", "ref_low", "ref_high", "unit"}, h.keys())
        must(h["unit_price"] == "25.00" and h["ref_low"] == 115.0 and h["ref_high"] == 175.0 and h["unit"] == "g/L" and h["name"] == "血红蛋白", h)
        for row in ctx.q("SELECT * FROM labs_testcatalog"):
            it = by[row["code"]]
            must(it["unit_price"] == fmt2(row["unit_price"]) and it["ref_low"] == float(row["ref_low"]) and it["ref_high"] == float(row["ref_high"]) and it["unit"] == row["unit"], (it, row))
        expect_err(H(ctx).post("/api/lab_tests", {}, role="admin"), 405, "method_not_allowed", what="POST")
        expect_err(H(ctx).get("/api/lab_tests?foo=1"), 400, "invalid_parameter", what="param")
        return "6 tests match catalog"
    suite.run("T01", "labs", "GET /api/lab_tests returns the 6-item server catalog matching DB", t01)

    def t02():
        a, v, _ = mk_visit(ctx, 26, "内科", "2026-11-01")
        vid = v["id"]
        good = {"test_code": "HGB"}
        expect_err(H(ctx).post("/api/visits/%d/lab_orders" % vid, good), 403, "forbidden", "X-EMR-Role", what="no role")
        expect_err(create_order(ctx, vid, "HGB", role="lab"), 403, "forbidden", "X-EMR-Role", what="lab role")
        expect_err(create_order(ctx, vid, "HGB", role="pharmacist"), 403, "forbidden", "X-EMR-Role", what="pharmacist role")
        for i, extra in enumerate([{"unit_price": 1}, {"amount": 0}, {"price": 1}, {"flag": "N"}, {"ref_low": 0}, {"value_num": 1}]):
            body = dict(good, **extra)
            expect_err(H(ctx).post("/api/visits/%d/lab_orders" % vid, body, role="doctor"), 400, "invalid_parameter", what="tamper %s" % extra)
        expect_err(H(ctx).post("/api/visits/%d/lab_orders" % vid, {"test_code": "NOPE"}, role="doctor"), 404, "not_found", what="unknown test")
        expect_err(H(ctx).post("/api/visits/%d/lab_orders" % vid, {}, role="doctor"), 400, "invalid_parameter", what="empty body")
        expect_err(H(ctx).post("/api/visits/999999/lab_orders", good, role="doctor"), 404, "not_found", what="missing visit")
        dv = expect(H(ctx).post("/api/visits", {"patient_id": 27, "visit_date": "2026-11-02", "department": "内科", "doctor": "医生张"}), 201, "direct visit")["visit"]
        expect_err(H(ctx).post("/api/visits/%d/lab_orders" % dv["id"], good, role="doctor"), 409, "conflict", what="closed visit")
        o = expect(H(ctx).post("/api/visits/%d/lab_orders" % vid, good, role="doctor"), 201, "create order")["lab_order"]
        must(set(o.keys()) == {"id", "visit_id", "patient_id", "test_code", "test_name", "unit", "ref_low", "ref_high", "unit_price", "status", "ordered_at", "resulted_at", "cancelled_at"}, o.keys())
        must(o["status"] == "ordered" and o["visit_id"] == vid and o["patient_id"] == 26 and o["test_code"] == "HGB"
             and o["test_name"] == "血红蛋白" and o["unit"] == "g/L" and o["unit_price"] == "25.00"
             and o["ref_low"] == 115.0 and o["ref_high"] == 175.0 and o["resulted_at"] is None and o["cancelled_at"] is None, o)
        row = ctx.q1("SELECT * FROM labs_laborder WHERE id=%s", (o["id"],))
        must(row["status"] == "ordered" and fmt2(row["unit_price"]) == "25.00" and row["test_code"] == "HGB", row)
        must(ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='labs' AND action='order' AND entity='lab_order' AND entity_id=%s AND visit_id=%s", (o["id"], vid)) == 1, "audit labs/order")
        return "order id=%d snapshot ok" % o["id"]
    suite.run("T02", "labs", "lab order create: roles, strict body, catalog snapshot, closed visit 409, audit", t02)

    def t03():
        a, v, _ = mk_visit(ctx, 28, "内科", "2026-11-03")
        vid = v["id"]
        o1 = expect(create_order(ctx, vid, "HGB"), 201, "o1")["lab_order"]
        expect_err(create_order(ctx, vid, "HGB"), 409, "conflict", what="duplicate pending")
        o2 = expect(create_order(ctx, vid, "GLU"), 201, "o2")["lab_order"]
        expect(enter_result(ctx, o1["id"], 130), 201, "result HGB")
        o3 = expect(create_order(ctx, vid, "HGB"), 201, "reorder after result")["lab_order"]
        expect(cancel_order(ctx, o3["id"]), 200, "cancel reorder")
        o4 = expect(create_order(ctx, vid, "HGB"), 201, "reorder after cancel")["lab_order"]
        must(len({o1["id"], o2["id"], o3["id"], o4["id"]}) == 4, "distinct ids")
        a2, v2, _ = mk_visit(ctx, 29, "内科", "2026-11-04")
        o5 = expect(create_order(ctx, v2["id"], "HGB"), 201, "other visit same test")["lab_order"]
        must(o5["visit_id"] == v2["id"], o5)
        return "pending duplicate 409; reorder after resulted/cancelled ok"
    suite.run("T03", "labs", "one pending order per (visit, test); reorder allowed after resulted/cancelled", t03)

    def t04():
        a, v, _ = mk_visit(ctx, 30, "内科", "2026-11-05")
        vid = v["id"]
        o1 = expect(create_order(ctx, vid, "HGB"), 201, "o1")["lab_order"]
        o2 = expect(create_order(ctx, vid, "GLU"), 201, "o2")["lab_order"]
        b = expect(H(ctx).get("/api/visits/%d/lab_orders" % vid), 200, "orders list")
        must(b["total"] == 2 and b["visit_id"] == vid and [x["id"] for x in b["items"]] == [o1["id"], o2["id"]], b)
        expect(enter_result(ctx, o1["id"], 140), 201, "result")
        b = expect(H(ctx).get("/api/visits/%d/lab_orders?status=resulted" % vid), 200, "resulted filter")
        must(b["total"] == 1 and b["items"][0]["id"] == o1["id"], b)
        b = expect(H(ctx).get("/api/visits/%d/lab_orders?status=ordered" % vid), 200, "ordered filter")
        must(b["total"] == 1 and b["items"][0]["id"] == o2["id"], b)
        expect_err(H(ctx).get("/api/visits/%d/lab_orders?status=bogus" % vid), 400, "invalid_parameter", what="bad status")
        expect_err(H(ctx).get("/api/visits/%d/lab_orders?foo=1" % vid), 400, "invalid_parameter", what="bad param")
        expect_err(H(ctx).get("/api/visits/999999/lab_orders"), 404, "not_found", what="missing visit")
        return "list + filters + 404/400"
    suite.run("T04", "labs", "GET /api/visits/<vid>/lab_orders list, status filter and validation", t04)

    def t05():
        a, v, _ = mk_visit(ctx, 31, "内科", "2026-11-06")
        vid = v["id"]
        o = expect(create_order(ctx, vid, "HGB"), 201, "order")["lab_order"]
        d = expect(H(ctx).get("/api/lab_orders/%d" % o["id"]), 200, "detail")
        must(d["lab_order"]["id"] == o["id"] and d["lab_order"]["status"] == "ordered" and d["result"] is None, d)
        r = expect(enter_result(ctx, o["id"], 110), 201, "result")["lab"]
        d = expect(H(ctx).get("/api/lab_orders/%d" % o["id"]), 200, "detail after")
        must(d["lab_order"]["status"] == "resulted" and d["result"]["id"] == r["id"] and d["result"]["flag"] == "L", d)
        must(set(d["result"].keys()) == LAB_KEYS, d["result"].keys())
        must(ctx.scalar("SELECT order_id FROM labs_labresult WHERE id=%s", (r["id"],)) == o["id"], "LabResult.order_id")
        expect_err(H(ctx).get("/api/lab_orders/999999"), 404, "not_found", what="404")
        return "ordered->resulted detail with linked lab result"
    suite.run("T05", "labs", "lab order detail shows null result before and the linked LabResult after result entry", t05)

    def t06():
        a, v, _ = mk_visit(ctx, 32, "内科", "2026-11-07")
        vid = v["id"]
        cases = [("HGB", 110, "L", "25.00", "g/L", 115.0, 175.0), ("HGB", 180, "H", "25.00", "g/L", 115.0, 175.0), ("GLU", 5.0, "N", "20.00", "mmol/L", 3.9, 6.1)]
        for test_code, val, flag, price, unit, lo, hi in cases:
            o = expect(create_order(ctx, vid, test_code), 201, "order " + test_code)["lab_order"]
            b = expect(enter_result(ctx, o["id"], val), 201, "result %s %s" % (test_code, val))
            lo_d, r = b["lab_order"], b["lab"]
            must(lo_d["status"] == "resulted" and lo_d["resulted_at"], lo_d)
            must(set(r.keys()) == LAB_KEYS, r.keys())
            must(r["flag"] == flag and r["test_code"] == test_code and r["value_num"] == float(val)
                 and r["unit"] == unit and r["ref_low"] == lo and r["ref_high"] == hi, r)
            must(r["visit_id"] == vid and r["patient_id"] == 32, r)
            row = ctx.q1("SELECT * FROM labs_labresult WHERE id=%s", (r["id"],))
            must(row["order_id"] == o["id"] and row["flag"] == flag and row["result_at"] is not None, row)
            ch = ctx.q("SELECT * FROM billing_charge WHERE module='labs' AND source_id=%s", (o["id"],))
            must(len(ch) == 1 and ch[0]["visit_id"] == vid and fmt2(ch[0]["amount"]) == price, ch)
            must(ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='labs' AND action='result' AND entity='lab_order' AND entity_id=%s AND visit_id=%s", (o["id"], vid)) == 1, "audit labs/result")
        return "L/H/N flags, linked results, 3 lab charges"
    suite.run("T06", "labs", "result entry computes L/H/N from snapshot range, links LabResult, books catalog charge, audits", t06)

    def t07():
        a, v, _ = mk_visit(ctx, 33, "内科", "2026-11-08")
        vid = v["id"]
        o = expect(create_order(ctx, vid, "HGB"), 201, "order")["lab_order"]
        oid = o["id"]
        expect_err(H(ctx).post("/api/lab_orders/%d/results" % oid, {"value_num": 120}), 403, "forbidden", "X-EMR-Role", what="no role")
        expect_err(enter_result(ctx, oid, 120, role="doctor"), 403, "forbidden", "X-EMR-Role", what="doctor")
        expect_err(enter_result(ctx, oid, 120, role="pharmacist"), 403, "forbidden", "X-EMR-Role", what="pharmacist")
        for i, body in enumerate([{"value_num": 120, "flag": "H"}, {"value_num": 120, "unit": "x"}, {"value_num": 120, "ref_low": 0},
                                  {"value_num": "120"}, {"value_num": True}, {"value_num": None}, {}, {"value_num": 120, "amount": 1}]):
            expect_err(H(ctx).post("/api/lab_orders/%d/results" % oid, body, role="lab"), 400, "invalid_parameter", what="bad result body %d %s" % (i, body))
        expect_err(enter_result(ctx, 999999, 120), 404, "not_found", what="missing order")
        must(ctx.scalar("SELECT status FROM labs_laborder WHERE id=%s", (oid,)) == "ordered", "order untouched")
        must(ctx.scalar("SELECT count(*) FROM labs_labresult WHERE order_id=%s", (oid,)) == 0, "no lab row")
        expect(enter_result(ctx, oid, 120), 201, "valid result")
        expect_err(enter_result(ctx, oid, 121), 409, "conflict", what="result twice")
        o2 = expect(create_order(ctx, vid, "GLU"), 201, "order2")["lab_order"]
        expect(cancel_order(ctx, o2["id"]), 200, "cancel o2")
        expect_err(enter_result(ctx, o2["id"], 5.0), 409, "conflict", what="result cancelled")
        must(ctx.scalar("SELECT count(*) FROM billing_charge WHERE module='labs' AND source_id=%s", (oid,)) == 1, "one charge")
        must(ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='labs' AND action='result' AND entity='lab_order' AND entity_id=%s", (oid,)) == 1, "one result audit")
        return "roles/tamper/state guards verified"
    suite.run("T07", "labs", "result entry guards: role matrix, strict body, ordered-only state, no side effects", t07)

    def t08():
        a, v, _ = mk_visit(ctx, 34, "内科", "2026-11-09")
        vid = v["id"]
        o = expect(create_order(ctx, vid, "HGB"), 201, "order")["lab_order"]
        oid = o["id"]
        expect_err(H(ctx).post("/api/lab_orders/%d/cancel" % oid), 403, "forbidden", "X-EMR-Role", what="cancel no role")
        expect_err(cancel_order(ctx, oid, role="lab"), 403, "forbidden", "X-EMR-Role", what="cancel lab")
        expect_err(H(ctx).post("/api/lab_orders/%d/cancel" % oid, {"x": 1}, role="doctor"), 400, "invalid_parameter", what="cancel body")
        b = expect(cancel_order(ctx, oid), 200, "cancel")["lab_order"]
        must(b["status"] == "cancelled" and b["cancelled_at"], b)
        must(ctx.scalar("SELECT count(*) FROM billing_charge WHERE module='labs' AND source_id=%s", (oid,)) == 0, "cancelled => no charge")
        must(ctx.scalar("SELECT count(*) FROM labs_labresult WHERE order_id=%s", (oid,)) == 0, "cancelled => no result")
        must(ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='labs' AND action='cancel' AND entity='lab_order' AND entity_id=%s AND visit_id=%s", (oid, vid)) == 1, "audit labs/cancel")
        expect_err(cancel_order(ctx, oid), 409, "conflict", what="re-cancel")
        expect_err(enter_result(ctx, oid, 120), 409, "conflict", what="result cancelled")
        o2 = expect(create_order(ctx, vid, "HGB"), 201, "reorder")["lab_order"]
        expect(enter_result(ctx, o2["id"], 120), 201, "result reorder")
        expect_err(cancel_order(ctx, o2["id"]), 409, "conflict", what="cancel resulted")
        expect_err(cancel_order(ctx, 999999), 404, "not_found", what="missing")
        return "cancel flow + no charge + audit"
    suite.run("T08", "labs", "cancel: ordered->cancelled only, no charge/result, audit labs/cancel, reorder allowed", t08)

    def t09():
        try:
            ctx.reset_catalog()
            a, v, _ = mk_visit(ctx, 35, "内科", "2026-11-10")
            vid = v["id"]
            o = expect(create_order(ctx, vid, "HGB"), 201, "order")["lab_order"]
            ctx.exec("UPDATE labs_testcatalog SET unit_price=%s, ref_low=%s, ref_high=%s WHERE code=%s", ("99.00", 0.0, 1.0, "HGB"))
            b = expect(enter_result(ctx, o["id"], 120), 201, "result after catalog change")
            must(b["lab"]["flag"] == "N" and b["lab"]["ref_low"] == 115.0 and b["lab"]["ref_high"] == 175.0, b["lab"])
            ch = ctx.q("SELECT amount FROM billing_charge WHERE module='labs' AND source_id=%s", (o["id"],))
            must(len(ch) == 1 and fmt2(ch[0]["amount"]) == "25.00", ch)
            d = expect(H(ctx).get("/api/lab_orders/%d" % o["id"]), 200, "detail")["lab_order"]
            must(d["unit_price"] == "25.00" and d["ref_low"] == 115.0 and d["ref_high"] == 175.0, d)
            return "snapshot price 25.00 / range 115-175 used after catalog change"
        finally:
            try:
                ctx.reset_catalog()
            except Exception:
                pass
    suite.run("T09", "labs", "lab order uses its catalog snapshot (price + reference range) even if catalog changes later", t09)

    def t10():
        a, v, _ = mk_visit(ctx, 36, "内科", "2026-11-11")
        vid = v["id"]
        leg = expect(H(ctx).post("/api/labs", {"visit_id": vid, "test_code": "CUSTOM", "test_name": "自定义", "value_num": 2.0, "unit": "x", "ref_low": 1.0, "ref_high": 3.0}), 201, "legacy lab")
        lid = leg["lab"]["id"]
        must(leg["lab"]["flag"] == "N" and ctx.scalar("SELECT order_id FROM labs_labresult WHERE id=%s", (lid,)) is None, "legacy order_id null")
        must(ctx.scalar("SELECT count(*) FROM billing_charge WHERE visit_id=%s AND module='labs'", (vid,)) == 0, "legacy lab not charged")
        o = expect(create_order(ctx, vid, "HGB"), 201, "order")["lab_order"]
        r = expect(enter_result(ctx, o["id"], 110), 201, "result")["lab"]
        d = must_visit(ctx, vid)
        must(d["lab_count"] == 2 and len(d["labs"]) == 2, d["lab_count"])
        must(d["labs"][0]["id"] == r["id"] and d["labs"][1]["id"] == lid, [x["id"] for x in d["labs"]])
        b = expect(H(ctx).get("/api/labs?visit_id=%d&test_code=HGB" % vid), 200, "labs filter")
        must(b["total"] == 1 and b["items"][0]["id"] == r["id"] and b["items"][0]["flag"] == "L", b)
        g = expect(H(ctx).get("/api/labs/%d" % lid), 200, "legacy detail")
        must(g["lab"]["test_code"] == "CUSTOM" and g["lab"]["flag"] == "N", g)
        return "legacy direct LabResult (order NULL) coexists with order results"
    suite.run("T10", "labs", "legacy direct lab entry keeps order=NULL and stays uncharged alongside order results", t10)


# ============================================================ X: cross-module ===
def group_x(ctx, suite):
    def x01():
        try:
            ctx.reset_drugs()
            a, v, _ = mk_visit(ctx, 37, "内科", "2026-12-01")
            vid = v["id"]
            rx = expect(create_rx(ctx, vid, [{"drug_code": "DRG-001", "quantity": 1}]), 201, "rx")["prescription"]
            e = expect_err(finalize_visit(ctx, vid), 409, "conflict", what="draft rx blocks")
            must(e.get("field") == "prescriptions", e)
            expect(sign_rx(ctx, rx["id"]), 200, "sign")
            e = expect_err(finalize_visit(ctx, vid), 409, "conflict", what="signed rx blocks")
            must(e.get("field") == "prescriptions", e)
            expect(dispense_rx(ctx, rx["id"]), 200, "dispense")
            o = expect(create_order(ctx, vid, "HGB"), 201, "order")["lab_order"]
            e = expect_err(finalize_visit(ctx, vid), 409, "conflict", what="pending order blocks")
            must(e.get("field") == "lab_orders", e)
            expect(cancel_order(ctx, o["id"]), 200, "cancel order")
            bill = expect(H(ctx).get("/api/visits/%d/bill" % vid), 200, "bill")
            b = expect(finalize_visit(ctx, vid), 200, "finalize")
            must(set(b.keys()) == {"visit_id", "status", "closed_at", "legacy_fee", "charges_total", "total"}, b.keys())
            must(b["visit_id"] == vid and b["status"] == "closed" and b["closed_at"] and b["total"] == "22.50"
                 and b["charges_total"] == "22.50" and b["legacy_fee"] == "0.00", b)
            must(b["total"] == bill["total"], "finalize total == bill total")
            row = ctx.q1("SELECT status, closed_at FROM visit_visit WHERE id=%s", (vid,))
            must(row["status"] == "closed" and row["closed_at"] is not None, row)
            must(ctx.scalar("SELECT count(*) FROM audit_auditlog WHERE module='visit' AND action='finalize' AND entity='visit' AND entity_id=%s AND visit_id=%s", (vid, vid)) == 1, "audit finalize")
            expect_err(finalize_visit(ctx, vid), 409, "conflict", what="finalize twice")
            d = must_visit(ctx, vid)
            must(d["status"] == "closed" and d["closed_at"], d)
            return "blocked 3x then closed, total 22.50"
        finally:
            try:
                ctx.reset_drugs()
            except Exception:
                pass
    suite.run("X01", "cross", "finalize requires all prescriptions dispensed and no pending lab orders, then closes + audits", x01)

    def x02():
        try:
            ctx.reset_drugs()
            a, v, _ = mk_visit(ctx, 38, "内科", "2026-12-02")
            vid = v["id"]
            rx = expect(create_rx(ctx, vid, [{"drug_code": "DRG-007", "quantity": 1}]), 201, "rx")["prescription"]
            expect(sign_rx(ctx, rx["id"]), 200, "sign")
            expect(dispense_rx(ctx, rx["id"]), 200, "dispense")
            o = expect(create_order(ctx, vid, "HGB"), 201, "order")["lab_order"]
            expect(enter_result(ctx, o["id"], 140), 201, "result")
            expect(finalize_visit(ctx, vid), 200, "finalize")
            snap = {
                "charges": ctx.scalar("SELECT count(*) FROM billing_charge WHERE visit_id=%s", (vid,)),
                "audit": audit_count(ctx, visit_id=vid),
                "labs": ctx.scalar("SELECT count(*) FROM labs_labresult WHERE visit_id=%s", (vid,)),
                "rx": ctx.scalar("SELECT count(*) FROM rx_prescription WHERE visit_id=%s", (vid,)),
                "orders": ctx.scalar("SELECT count(*) FROM labs_laborder WHERE visit_id=%s", (vid,)),
            }
            checks = [
                ("rx create", create_rx(ctx, vid, [{"drug_code": "DRG-008", "quantity": 1}]), 409, "conflict"),
                ("lab order create", create_order(ctx, vid, "WBC"), 409, "conflict"),
                ("finalize", finalize_visit(ctx, vid), 409, "conflict"),
                ("sign dispensed rx", sign_rx(ctx, rx["id"]), 409, "conflict"),
                ("dispense dispensed rx", dispense_rx(ctx, rx["id"]), 409, "conflict"),
                ("result resulted order", enter_result(ctx, o["id"], 130), 409, "conflict"),
                ("cancel resulted order", cancel_order(ctx, o["id"]), 409, "conflict"),
            ]
            for name, resp, st, code in checks:
                expect_err(resp, st, code, what=name + " on closed visit")
            now = {
                "charges": ctx.scalar("SELECT count(*) FROM billing_charge WHERE visit_id=%s", (vid,)),
                "audit": audit_count(ctx, visit_id=vid),
                "labs": ctx.scalar("SELECT count(*) FROM labs_labresult WHERE visit_id=%s", (vid,)),
                "rx": ctx.scalar("SELECT count(*) FROM rx_prescription WHERE visit_id=%s", (vid,)),
                "orders": ctx.scalar("SELECT count(*) FROM labs_laborder WHERE visit_id=%s", (vid,)),
            }
            must(now == snap, "closed visit mutated: %s -> %s" % (snap, now))
            must(ctx.scalar("SELECT status FROM visit_visit WHERE id=%s", (vid,)) == "closed", "visit closed")
            return "7 mutations refused on closed visit, state frozen"
        finally:
            try:
                ctx.reset_drugs()
            except Exception:
                pass
    suite.run("X02", "cross", "closed visit rejects every module mutation and never changes state", x02)

    def x03():
        d = expect(H(ctx).post("/api/visits", {"patient_id": 39, "visit_date": "2026-12-03", "department": "内科", "doctor": "医生张", "legacy_fee": 50}), 201, "direct create")["visit"]
        vid = d["id"]
        det = must_visit(ctx, vid)
        must(det["status"] == "closed" and det["appointment_id"] is None and det["closed_at"] is None, det)
        expect_err(create_rx(ctx, vid, [{"drug_code": "DRG-001", "quantity": 1}]), 409, "conflict", what="rx on legacy closed visit")
        expect_err(create_order(ctx, vid, "HGB"), 409, "conflict", what="order on legacy closed visit")
        expect_err(finalize_visit(ctx, vid), 409, "conflict", what="finalize legacy closed visit")
        bill = expect(H(ctx).get("/api/visits/%d/bill" % vid), 200, "bill")
        must(bill["status"] == "closed" and bill["total"] == "50.00" and bill["charges_total"] == "0.00" and bill["charge_count"] == 0, bill)
        lb = expect(H(ctx).get("/api/visits/%d/legacy_bill" % vid), 200, "legacy bill")
        must(lb["legacy_fee"] == "50.00" and lb["is_charged"] is False, lb)
        return "direct visit is born closed and immutable"
    suite.run("X03", "cross", "legacy direct POST /api/visits creates a closed visit: no rx/orders/finalize, bill=legacy_fee", x03)

    def x04():
        a = mk_appt(ctx, 40, "内科", "2026-12-04")
        a2 = mk_appt(ctx, 40, "内科", "2026-12-05")
        a3 = mk_appt(ctx, 40, "内科", "2026-12-06")
        code, ci = H(ctx).post("/api/visits", {"appointment_id": a3["id"]}, role="reception")
        must(code == 201, ci)
        vid = ci["visit"]["id"]
        rx = expect(create_rx(ctx, vid, [{"drug_code": "DRG-001", "quantity": 1}]), 201, "rx")["prescription"]
        expect(sign_rx(ctx, rx["id"]), 200, "sign")
        o = expect(create_order(ctx, vid, "HGB"), 201, "order")["lab_order"]
        matrix = [
            ("POST", "/api/appointments", {"patient_id": 1, "scheduled_date": "2026-12-07", "department": "内科", "doctor": "医生张"}, "doctor", "appointment create"),
            ("POST", "/api/appointments/%d/cancel" % a["id"], None, "doctor", "appointment cancel"),
            ("POST", "/api/visits", {"appointment_id": a2["id"]}, "doctor", "check-in"),
            ("POST", "/api/visits/%d/prescriptions" % vid, {"items": [{"drug_code": "DRG-001", "quantity": 1}]}, "pharmacist", "rx create"),
            ("POST", "/api/prescriptions/%d/sign" % rx["id"], None, "pharmacist", "rx sign"),
            ("POST", "/api/prescriptions/%d/dispense" % rx["id"], None, "doctor", "rx dispense"),
            ("POST", "/api/visits/%d/lab_orders" % vid, {"test_code": "GLU"}, "lab", "lab order create"),
            ("POST", "/api/lab_orders/%d/cancel" % o["id"], None, "lab", "lab order cancel"),
            ("POST", "/api/lab_orders/%d/results" % o["id"], {"value_num": 5.0}, "doctor", "lab result"),
            ("POST", "/api/visits/%d/finalize" % vid, None, "lab", "finalize"),
        ]
        for method, path, body, wrong_role, name in matrix:
            expect_err(H(ctx).request(method, path, body), 403, "forbidden", "X-EMR-Role", what=name + " missing role")
            expect_err(H(ctx).request(method, path, body, role=wrong_role), 403, "forbidden", "X-EMR-Role", what=name + " wrong role")
        r = expect(H(ctx).post("/api/visits", {"patient_id": 41, "visit_date": "2026-12-08", "department": "内科", "doctor": "医生张"}, role="bogus"), 201, "legacy visit with junk role")
        must(set(r["visit"].keys()) == VISIT_KEYS, "legacy unaffected")
        r = expect(H(ctx).post("/api/labs", {"visit_id": 1, "test_code": "ZZ", "test_name": "z", "value_num": 1.0}, role="bogus"), 201, "legacy lab with junk role")
        must(r["lab"]["flag"] == "N", "legacy lab unaffected")
        # make sure the still-booked appointment a2 was not checked in by the rejected request
        must(ctx.scalar("SELECT status FROM booking_appointment WHERE id=%s", (a2["id"],)) == "booked", "rejected check-in had side effects")
        return "10 endpoints x (missing, wrong role) = 403; legacy anonymous ok"
    suite.run("X04", "cross", "role matrix: every evolved mutation endpoint returns 403 without the right role", x04)

    def x05():
        import psycopg
        scratch = ctx.db + "_up"
        recreate_db(scratch)
        try:
            r = ctx.ws.manage("migrate", "labs", "0001", "--noinput", db_name=scratch)
            must(r.returncode == 0, "migrate labs 0001 failed: " + (r.stdout + r.stderr)[-300:])
            with psycopg.connect(db_url(scratch), autocommit=True) as conn:
                conn.execute("INSERT INTO core_patient (mrn, name, gender, birth_date, created_at) VALUES ('MRN-UP1','升级患者','M','1980-01-01', now())")
                conn.execute("INSERT INTO visit_visit (patient_id, visit_date, department, doctor, diagnosis_code, note, legacy_fee) VALUES (1,'2025-01-02','内科','医生张','J06.9','legacy row',25.50)")
                conn.execute("INSERT INTO labs_labresult (visit_id, patient_id, test_code, test_name, value_num, unit, ref_low, ref_high, flag, result_at) VALUES (1,1,'HGB','血红蛋白',110.0,'g/L',115.0,175.0,'L', now())")
            r = ctx.ws.manage("migrate", "--noinput", db_name=scratch)
            must(r.returncode == 0, "upgrade migrate failed: " + (r.stdout + r.stderr)[-400:])
            v = sql_one(scratch, "SELECT * FROM visit_visit WHERE id=1")
            must(v["status"] == "closed" and v["appointment_id"] is None and v["closed_at"] is None and fmt2(v["legacy_fee"]) == "25.50" and v["note"] == "legacy row", v)
            l = sql_one(scratch, "SELECT * FROM labs_labresult WHERE id=1")
            must(l["order_id"] is None and l["flag"] == "L" and l["test_code"] == "HGB", l)
            must(sql_one(scratch, "SELECT count(*) AS n FROM core_patient")["n"] == 1, "patient row kept")
            tables = set(r["tablename"] for r in sql_rows(scratch, "SELECT tablename FROM pg_tables WHERE schemaname='public'"))
            for t in ("booking_appointment", "rx_drug", "rx_prescription", "billing_charge", "audit_auditlog", "labs_testcatalog", "labs_laborder"):
                must(t in tables, "missing upgraded table " + t)
            trig = sql_one(scratch, "SELECT count(*) AS n FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid WHERE c.relname='audit_auditlog' AND t.tgname='audit_auditlog_append_only' AND NOT t.tgisinternal")["n"]
            must(trig == 1, "trigger missing after upgrade")
            r = ctx.ws.seed(db_name=scratch)
            must(r.returncode == 0, "seed after upgrade failed: " + (r.stdout + r.stderr)[-300:])
            return "v1 schema+rows -> migrate all -> legacy rows intact, new tables/trigger present, seed ok"
        finally:
            drop_db(scratch)
    suite.run("X05", "cross", "migration upgrade path: v1 rows survive migrate, backfill defaults, new tables/trigger created", x05)

    def x06():
        T = ctx.target
        required = ["apps/visit/migrations/0002_evolution_r1.py", "apps/rx/migrations/0001_initial.py",
                    "apps/billing/migrations/0001_initial.py", "apps/audit/migrations/0001_initial.py"]
        for rel in required:
            must(os.path.isfile(os.path.join(T, rel)), "missing " + rel)
        labs_migs = sorted(x for x in os.listdir(os.path.join(T, "apps/labs/migrations")) if x.startswith("0002") and x.endswith(".py"))
        must(bool(labs_migs), "missing labs 0002 migration")
        files = required + ["apps/labs/migrations/" + labs_migs[0]]
        for rel in files:
            s = open(os.path.join(T, rel), encoding="utf-8").read()
            for bad in ("RemoveField", "DeleteModel", "RenameField", "RenameModel", "RemoveIndex"):
                must(bad not in s, "%s contains destructive op %s" % (rel, bad))
            must("AlterField" not in s or rel.startswith("apps/audit") is False or True, "")
        aud = open(os.path.join(T, "apps/audit/migrations/0001_initial.py"), encoding="utf-8").read()
        must("CREATE TRIGGER" in aud and "audit_auditlog" in aud, "audit trigger migration missing SQL")
        bill = open(os.path.join(T, "apps/billing/migrations/0001_initial.py"), encoding="utf-8").read()
        must("billing_charge_unique_source" in bill and "billing_charge_amount_nonneg" in bill, "billing constraints missing")
        lab = open(os.path.join(T, "apps/labs/migrations/" + labs_migs[0]), encoding="utf-8").read()
        must("labs_order_pending_uniq" in lab and "LabOrder" in lab and "TestCatalog" in lab, "labs migration incomplete")
        vis = open(os.path.join(T, "apps/visit/migrations/0002_evolution_r1.py"), encoding="utf-8").read()
        must("AddField" in vis and "appointment" in vis and "status" in vis and "closed_at" in vis, "visit migration incomplete")
        r = ctx.ws.manage("makemigrations", "--check", "--dry-run")
        out = r.stdout + r.stderr
        must(r.returncode == 0 and "No changes detected" in out, "makemigrations --check: " + out[-300:])
        return "5 migrations additive, constraints/trigger present, no pending model changes"
    suite.run("X06", "cross", "new migrations are additive, contain required constraints/trigger, and match models", x06)

    def x07():
        import psycopg
        a, v, _ = mk_visit(ctx, 42, "内科", "2026-12-09")
        vid = v["id"]
        idx = ctx.q("SELECT indexdef FROM pg_indexes WHERE tablename='labs_laborder' AND indexname='labs_order_pending_uniq'")
        must(len(idx) == 1 and "WHERE" in idx[0]["indexdef"] and "ordered" in idx[0]["indexdef"], idx)
        dup_rejected = False
        with psycopg.connect(db_url(ctx.db), autocommit=False) as conn:
            try:
                sql = ("INSERT INTO labs_laborder (visit_id, patient_id, test_code, test_name, unit_price, unit, ref_low, ref_high, status, ordered_at) "
                       "VALUES (%s, 42, 'HGB', '血红蛋白', 25.00, 'g/L', 115, 175, %s, now())")
                conn.execute(sql, (vid, "ordered"))
                conn.execute(sql, (vid, "ordered"))
                conn.commit()
            except Exception:
                conn.rollback()
                dup_rejected = True
        must(dup_rejected, "partial unique index did not reject second ordered row")
        with psycopg.connect(db_url(ctx.db), autocommit=False) as conn:
            try:
                conn.execute("INSERT INTO labs_laborder (visit_id, patient_id, test_code, test_name, unit_price, unit, ref_low, ref_high, status, ordered_at) "
                             "VALUES (%s, 42, 'HGB', '血红蛋白', 25.00, 'g/L', 115, 175, 'cancelled', now())", (vid,))
                conn.commit()
            except Exception as exc:
                conn.rollback()
                raise AssertionError("cancelled duplicate should be allowed: %s" % exc)
        rx_constraints = set(r["conname"] for r in ctx.q("SELECT conname FROM pg_constraint WHERE conrelid='rx_prescriptionitem'::regclass"))
        must("rx_item_unique_drug" in rx_constraints, rx_constraints)
        return "partial unique pending index + rx unique drug item present"
    suite.run("X07", "cross", "DB guards: partial unique pending lab order index and rx_item unique constraint", x07)

    def x08():
        try:
            ctx.reset_drugs()
            a = mk_appt(ctx, 43, "内科", "2026-12-10")
            b = expect(H(ctx).post("/api/visits", {"appointment_id": a["id"]}, role="reception"), 201, "checkin")
            vid = b["visit"]["id"]
            rx = expect(create_rx(ctx, vid, [{"drug_code": "DRG-001", "quantity": 1}]), 201, "rx")["prescription"]
            expect(sign_rx(ctx, rx["id"]), 200, "sign")
            expect(dispense_rx(ctx, rx["id"]), 200, "dispense")
            o = expect(create_order(ctx, vid, "HGB"), 201, "order")["lab_order"]
            expect(enter_result(ctx, o["id"], 120), 201, "result")
            expect(finalize_visit(ctx, vid), 200, "finalize")
            au = expect(H(ctx).get("/api/audit?visit_id=%d&page_size=100" % vid), 200, "audit visit")
            seq = [(x["module"], x["action"]) for x in reversed(au["items"])]
            want = [("booking", "check_in"), ("rx", "create"), ("rx", "sign"), ("rx", "dispense"),
                    ("labs", "order"), ("labs", "result"), ("visit", "finalize")]
            must(seq == want, "audit sequence %s != %s" % (seq, want))
            ids = [x["id"] for x in au["items"]]
            must(ids == sorted(ids, reverse=True), "audit order")
            by = {(x["module"], x["action"]): x for x in au["items"]}
            must(str(by[("rx", "sign")]["details"].get("total")) == "12.50", by[("rx", "sign")]["details"])
            must(str(by[("visit", "finalize")]["details"].get("total")) == "47.50", by[("visit", "finalize")]["details"])
            ac = expect(H(ctx).get("/api/audit?module=booking&action=create&entity=appointment&entity_id=%d" % a["id"]), 200, "appt create audit")
            must(ac["total"] == 1 and ac["items"][0]["visit_id"] is None, ac)
            return "7-step audit sequence with amounts verified"
        finally:
            try:
                ctx.reset_drugs()
            except Exception:
                pass
    suite.run("X08", "cross", "end-to-end audit trail: ordered actions for one visit with amount details", x08)

    def x09():
        for method, path, role, exp in [
            ("POST", "/api/drugs", "admin", 405), ("DELETE", "/api/lab_tests", "admin", 405),
            ("GET", "/api/visits/1/finalize", None, 405), ("GET", "/api/lab_orders/1/results", None, 405),
            ("GET", "/api/prescriptions/1/sign", None, 405), ("POST", "/api/audit", "admin", 405),
        ]:
            expect_err(H(ctx).request(method, path, {} if method == "POST" else None, role=role), exp, "method_not_allowed", what="%s %s" % (method, path))
        expect_err(H(ctx).post("/api/appointments", [1, 2], role="reception"), 400, "invalid_parameter", what="list body appointment")
        a, v, _ = mk_visit(ctx, 44, "内科", "2026-12-11")
        expect_err(H(ctx).post("/api/visits/%d/prescriptions" % v["id"], [1], role="doctor"), 400, "invalid_parameter", what="list body rx")
        expect_err(H(ctx).post("/api/visits/%d/lab_orders" % v["id"], [1], role="doctor"), 400, "invalid_parameter", what="list body lab order")
        expect_err(H(ctx).get("/api/unknown/route"), 404, "not_found", what="unknown route")
        return "6 methods x 405 + list bodies x 400 + unknown route 404"
    suite.run("X09", "cross", "HTTP method rules (405) and non-object JSON bodies (400) on evolved endpoints", x09)

    def x10():
        s1, s2 = ctx.boot.get("seed1", {}), ctx.boot.get("seed2", {})
        want = {"core_patient": 500, "visit_visit": 1200, "labs_labresult": 3000, "rx_drug": 12,
                "labs_testcatalog": 6, "booking_appointment": 25}
        for k, n in want.items():
            must(s1.get(k) == n, "seed #1 %s=%s != %s" % (k, s1.get(k), n))
            must(s2.get(k) == n, "seed #2 %s=%s != %s" % (k, s2.get(k), n))
        must(ctx.q1("SELECT id, mrn FROM core_patient ORDER BY id LIMIT 1") == {"id": 1, "mrn": "MRN-000001"}, "patient id 1")
        must(ctx.q1("SELECT unit_price, stock FROM rx_drug WHERE code='DRG-001'") == {"unit_price": Decimal("12.50"), "stock": 500}, "drug seed")
        must(ctx.scalar("SELECT count(*) FROM booking_appointment WHERE status <> 'booked' AND note NOT LIKE %s", ("verifier%",)) == 0, "seeded appointments booked")
        must(ctx.scalar("SELECT min(id) FROM rx_drug") == 1 and ctx.scalar("SELECT min(id) FROM labs_testcatalog") == 1, "catalog ids")
        return "seed twice: 500/1200/3000/12/6/25, ids stable"
    suite.run("X10", "cross", "evolved seed: twice-run counts 500/1200/3000/12/6/25 with stable ids and stock", x10)


def run_checks(ws: Workspace):
    ctx = Ctx(ws)
    suite = Suite()
    for group in (group_l, group_a, group_p, group_b, group_t, group_x):
        try:
            group(ctx, suite)
        except Exception as exc:  # noqa: BLE001
            log("group %s crashed: %s: %s" % (group.__name__, type(exc).__name__, exc))
            raise
    return suite.to_dict()

