# -*- coding: utf-8 -*-
"""Deterministic synthetic data generator for EMR benchmark #17615.

All rows are 100% synthetic (fictional patients, visits, lab values, drugs, appointments).
No real person data, no credentials, no PII.  Fixed seed => byte-identical data on every run.

Usage:
    python scripts/gen_data.py            # print data digest + per-table row counts
    python scripts/gen_data.py --check    # validate digest against the frozen constant
Seed modules call the generator functions directly (scripts/seed.py).
"""
from __future__ import annotations

import datetime
import hashlib
import random
import sys

SEED = 20260117
PATIENTS = 500
VISITS = 1200
LABS = 3000
APPOINTMENTS = 25

DEPARTMENTS = ["内科", "外科", "儿科", "妇产科", "急诊科", "骨科"]
DOCTORS = ["医生张", "医生王", "医生李", "医生赵", "医生刘", "医生陈"]
DIAGNOSES = ["", "J06.9", "E11.9", "I10", "K29.5", "M54.5", "H10.9"]
FEES = [0, 25, 50, 125.5, 200]

# (code, name, ref_low, ref_high, unit) — shared by legacy direct entry and the R3 test catalog.
TEST_DEFS = [
    ("HGB", "血红蛋白", 115.0, 175.0, "g/L"),
    ("WBC", "白细胞", 3.5, 9.5, "10^9/L"),
    ("GLU", "空腹血糖", 3.9, 6.1, "mmol/L"),
    ("ALT", "谷丙转氨酶", 9.0, 50.0, "U/L"),
    ("CREA", "肌酐", 44.0, 104.0, "umol/L"),
    ("K", "血钾", 3.5, 5.5, "mmol/L"),
]

# (code, name, unit_price, initial_stock) — R2 pharmacy catalog.
DRUG_DEFS = [
    ("DRG-001", "阿莫西林胶囊", 12.50, 500),
    ("DRG-002", "布洛芬片", 8.50, 800),
    ("DRG-003", "二甲双胍片", 15.00, 1200),
    ("DRG-004", "硝苯地平缓释片", 22.00, 300),
    ("DRG-005", "阿托伐他汀钙片", 35.50, 900),
    ("DRG-006", "奥美拉唑肠溶胶囊", 18.00, 600),
    ("DRG-007", "左氧氟沙星片", 9.00, 400),
    ("DRG-008", "氯雷他定片", 13.50, 700),
    ("DRG-009", "蒙脱石散", 16.00, 350),
    ("DRG-010", "感冒灵颗粒", 7.50, 1000),
    ("DRG-011", "复方丹参滴丸", 28.00, 250),
    ("DRG-012", "维生素C片", 3.50, 1500),
]

TEST_PRICES = {"HGB": 25.0, "WBC": 18.0, "GLU": 20.0, "ALT": 22.0, "CREA": 28.0, "K": 15.0}


def gen_patients():
    out = []
    for i in range(1, PATIENTS + 1):
        out.append({
            "mrn": "MRN-%06d" % i,
            "name": "患者%05d" % i,
            "gender": "F" if i % 2 == 0 else "M",
            "birth_date": datetime.date(1950, 1, 1) + datetime.timedelta(days=(i * 173) % 22000),
        })
    return out


def gen_visits():
    rnd = random.Random(SEED + 1)
    out = []
    d0 = datetime.date(2024, 6, 1)
    for i in range(1, VISITS + 1):
        dd = d0 + datetime.timedelta(days=(i * 13) % 730)
        pid = rnd.randint(1, PATIENTS)
        fee = rnd.choice(FEES) if rnd.random() < 0.35 else 0
        out.append({
            "id": i,
            "patient_id": pid,
            "visit_date": dd,
            "department": rnd.choice(DEPARTMENTS),
            "doctor": rnd.choice(DOCTORS),
            "diagnosis_code": rnd.choice(DIAGNOSES),
            "note": "synthetic visit %d" % i,
            "legacy_fee": fee,
        })
    return out


def gen_labs(visits):
    rnd = random.Random(SEED + 2)
    out = []
    vdate = {v["id"]: v["visit_date"] for v in visits}
    vpid = {v["id"]: v["patient_id"] for v in visits}
    for i in range(1, LABS + 1):
        vid = rnd.randint(1, VISITS)
        code, name, lo, hi, unit = TEST_DEFS[i % len(TEST_DEFS)]
        r = rnd.random()
        if r < 0.15:
            value = round(lo - rnd.uniform(0.1, 3.0), 2)
        elif r > 0.85:
            value = round(hi + rnd.uniform(0.1, 4.0), 2)
        else:
            value = round(lo + rnd.uniform(0.0, hi - lo), 2)
        dd = vdate[vid]
        result_at = datetime.datetime(dd.year, dd.month, dd.day, 8 + (i % 10), (i * 7) % 60, 0, tzinfo=datetime.timezone.utc)
        out.append({
            "id": i,
            "visit_id": vid,
            "patient_id": vpid[vid],
            "test_code": code,
            "test_name": name,
            "value_num": value,
            "unit": unit,
            "ref_low": lo,
            "ref_high": hi,
            "flag": "N",
            "result_at": result_at,
        })
    return out


def gen_drugs():
    return [
        {"code": c, "name": n, "unit_price": p, "stock": s}
        for (c, n, p, s) in DRUG_DEFS
    ]


def gen_test_catalog():
    return [
        {"code": c, "name": n, "unit_price": TEST_PRICES[c], "ref_low": lo, "ref_high": hi, "unit": u}
        for (c, n, lo, hi, u) in TEST_DEFS
    ]


def gen_appointments():
    rnd = random.Random(SEED + 3)
    out = []
    d0 = datetime.date(2026, 6, 1)
    for i in range(1, APPOINTMENTS + 1):
        out.append({
            "patient_id": rnd.randint(1, PATIENTS),
            "scheduled_date": d0 + datetime.timedelta(days=(i * 37) % 180),
            "department": rnd.choice(DEPARTMENTS),
            "doctor": rnd.choice(DOCTORS),
            "status": "booked",
            "note": "synthetic appointment %d" % i,
        })
    return out


def _digest():
    h = hashlib.sha256()
    for p in gen_patients():
        h.update(("P|%s|%s|%s|%s\n" % (p["mrn"], p["name"], p["gender"], p["birth_date"].isoformat())).encode("utf-8"))
    visits = gen_visits()
    for v in visits:
        h.update(("V|%d|%d|%s|%s|%s|%s|%s|%s\n" % (
            v["id"], v["patient_id"], v["visit_date"].isoformat(), v["department"], v["doctor"],
            v["diagnosis_code"], v["note"], "%.2f" % v["legacy_fee"])).encode("utf-8"))
    for l in gen_labs(visits):
        h.update(("L|%d|%d|%d|%s|%s|%.2f|%s|%s|%s|%s\n" % (
            l["id"], l["visit_id"], l["patient_id"], l["test_code"], l["test_name"], l["value_num"],
            l["unit"], l["ref_low"], l["ref_high"], l["result_at"].strftime("%Y-%m-%d %H:%M:%S"))).encode("utf-8"))
    for d in gen_drugs():
        h.update(("D|%s|%s|%.2f|%d\n" % (d["code"], d["name"], d["unit_price"], d["stock"])).encode("utf-8"))
    for t in gen_test_catalog():
        h.update(("T|%s|%s|%.2f|%s|%s|%s\n" % (t["code"], t["name"], t["unit_price"], t["ref_low"], t["ref_high"], t["unit"])).encode("utf-8"))
    for a in gen_appointments():
        h.update(("A|%d|%s|%s|%s|%s|%s\n" % (
            a["patient_id"], a["scheduled_date"].isoformat(), a["department"], a["doctor"], a["status"], a["note"])).encode("utf-8"))
    return h


DIGEST = "2ce8d288b81d4401d666cba90e7c4ef4308e8e6e29ee4726fc01d84bfa61f3f7"  # frozen: python scripts/gen_data.py --check


def main():
    h = _digest()
    print("data digest: %s" % h.hexdigest())
    print("rows: patients=%d visits=%d labs=%d drugs=%d tests=%d appointments=%d" % (
        PATIENTS, VISITS, LABS, len(DRUG_DEFS), len(TEST_DEFS), APPOINTMENTS))
    if "--check" in sys.argv:
        if h.hexdigest() != DIGEST:
            print("DIGEST MISMATCH (generator changed): regenerating frozen digest is required")
            return 1
        print("digest ok: deterministic")
    return 0


if __name__ == "__main__":
    sys.exit(main())
