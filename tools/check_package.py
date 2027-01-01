#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Benchmark package self-check for #17615 (EMR cross-module evolution, Harbor).

Usage:
    python tools/check_package.py            # check + write package-report.json
    python tools/check_package.py --no-write # check only (also verifies MANIFEST.sha256 if present)

Four parts (53 checks):
  1. task          TASK.md + docs/{BASELINE,changes,repro}.md + task/initial (v1 baseline, 15 legacy tests)
  2. solution      solution/reference (booking/rx/billing/audit + visit/labs migrations) + patch + DESIGN/BENCHMARKS
  3. verification  rubric (>=25 items) + independent black-box verifier (55 checks) + 9 variants (ALT + S1-S8)
                   + 12 killed mutants + logs (reference 55/55, initial 9/55, ALL OK, killed=12)
  4. provenance    README/LICENSE/SOURCES/THIRD-PARTY/UNIQUENESS + tools + milestones + trial + audit + records + logs
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT_NAME = "package-report.json"
MANIFEST_NAME = "MANIFEST.sha256"
EXCLUDED_DIRS = {"node_modules", "__pycache__", ".pytest_cache", ".git", ".venv", "venv", ".work", ".tmp", "smoke-out", "media"}
EXCLUDED_FILES = {MANIFEST_NAME, ".DS_Store", "Thumbs.db"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".db"}

CHECK_IDS = ([f"L{i:02d}" for i in range(1, 10)] + [f"A{i:02d}" for i in range(1, 9)] +
             [f"P{i:02d}" for i in range(1, 11)] + [f"B{i:02d}" for i in range(1, 9)] +
             [f"T{i:02d}" for i in range(1, 11)] + [f"X{i:02d}" for i in range(1, 11)])
STARTER_PASS = set([f"L{i:02d}" for i in range(1, 10)])
VARIANT_IDS = ["ALT", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8"]
LOGS_REQUIRED = ["verifier-reference.log", "verifier-starter.log", "discrimination.log", "mutation.log",
                 "trial.log", "milestones.log", "legacy-tests.log", "clean-repro.log", "patch-apply.log",
                 "check_package.log"]

INITIAL_FILES = [
    "manage.py", "requirements.txt", "emr_site/settings.py", "emr_site/urls.py", "emr_site/wsgi.py",
    "apps/core/models.py", "apps/core/views.py", "apps/core/migrations/0001_initial.py",
    "apps/visit/models.py", "apps/visit/views.py", "apps/visit/migrations/0001_initial.py",
    "apps/labs/models.py", "apps/labs/views.py", "apps/labs/migrations/0001_initial.py",
    "scripts/gen_data.py", "scripts/seed.py", "scripts/ensure_db.py", "tests/legacy/test_contracts.py",
    "README.md", "Dockerfile", "docker-compose.yml", "Makefile",
]
REFERENCE_EXTRA = [
    "apps/core/access.py",
    "apps/booking/__init__.py", "apps/booking/apps.py", "apps/booking/models.py", "apps/booking/views.py",
    "apps/booking/migrations/__init__.py", "apps/booking/migrations/0001_initial.py",
    "apps/rx/__init__.py", "apps/rx/apps.py", "apps/rx/models.py", "apps/rx/views.py",
    "apps/rx/migrations/__init__.py", "apps/rx/migrations/0001_initial.py",
    "apps/billing/__init__.py", "apps/billing/apps.py", "apps/billing/models.py", "apps/billing/services.py",
    "apps/billing/migrations/__init__.py", "apps/billing/migrations/0001_initial.py",
    "apps/audit/__init__.py", "apps/audit/apps.py", "apps/audit/models.py", "apps/audit/audit_service.py",
    "apps/audit/views.py", "apps/audit/migrations/__init__.py", "apps/audit/migrations/0001_initial.py",
    "apps/visit/migrations/0002_evolution_r1.py", "apps/labs/migrations/0002_evolution_r3.py",
]


class Check:
    def __init__(self, item, ok, detail=""):
        self.item, self.ok, self.detail = item, bool(ok), str(detail)[:240]

    def as_dict(self):
        return {"item": self.item, "ok": self.ok, "detail": self.detail}


def is_excluded(rel: Path) -> bool:
    if any(part in EXCLUDED_DIRS for part in rel.parts[:-1]):
        return True
    if rel.name in EXCLUDED_FILES or rel.suffix in EXCLUDED_SUFFIXES:
        return True
    return False


def package_files():
    out = []
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT)
        if is_excluded(rel):
            continue
        out.append(rel)
    out.sort(key=lambda r: r.as_posix())
    return out


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text(rel):
    p = ROOT / rel
    return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""


def exists(rel):
    return (ROOT / rel).exists()


def load_json(rel):
    try:
        return json.loads((ROOT / rel).read_text(encoding="utf-8"))
    except Exception:
        return None


def check_task():
    c = []
    t = read_text("task/TASK.md")
    c.append(Check("task/TASK.md: R1-R3 rounds + roles + allowed/forbidden + finalize contract",
                   len(t) > 4000 and all(k in t for k in ("第一轮", "第二轮", "第三轮", "R1", "R2", "R3", "允许", "禁止", "X-EMR-Role", "finalize", "labs_order_pending_uniq"))))
    docs = read_text("task/docs/BASELINE.md") + read_text("task/docs/changes.md") + read_text("task/docs/repro.md")
    c.append(Check("task/docs BASELINE/changes/repro present with real measured numbers",
                   all(exists("task/docs/" + f) for f in ("BASELINE.md", "changes.md", "repro.md"))
                   and all(k in docs for k in ("15/15", "55/55", "9/55", "500", "1200", "3000"))))
    init = "task/initial/"
    missing = [f for f in INITIAL_FILES if not exists(init + f)]
    c.append(Check("initial workspace files present (Django project + scripts + legacy tests)", not missing, "missing: " + ", ".join(missing)))
    c.append(Check("initial really lacks the evolved apps/migrations/routes & keeps 15 legacy tests",
                   not exists(init + "apps/booking") and not exists(init + "apps/rx") and not exists(init + "apps/billing")
                   and not exists(init + "apps/audit") and not exists(init + "apps/core/access.py")
                   and not exists(init + "apps/visit/migrations/0002_evolution_r1.py")
                   and not exists(init + "apps/labs/migrations/0002_evolution_r3.py")
                   and "apps.booking" not in read_text(init + "emr_site/settings.py")
                   and "/api/appointments" not in read_text(init + "emr_site/urls.py")
                   and read_text(init + "tests/legacy/test_contracts.py").count("    def test_") == 15))
    same = True
    for rel in ("tests/legacy/test_contracts.py", "scripts/gen_data.py", "scripts/seed.py"):
        if sha256_file(ROOT / "task/initial" / rel) != sha256_file(ROOT / "solution/reference" / rel):
            same = False
    c.append(Check("legacy tests, gen_data.py and seed.py byte-identical between initial and reference", same))
    return c


def check_solution():
    c = []
    ref = "solution/reference/"
    missing = [f for f in INITIAL_FILES + REFERENCE_EXTRA if not exists(ref + f)]
    c.append(Check("reference workspace files present (baseline + booking/rx/billing/audit + migrations)", not missing, "missing: " + ", ".join(missing)))
    acc = read_text(ref + "apps/core/access.py")
    rxv = read_text(ref + "apps/rx/views.py")
    llv = read_text(ref + "apps/labs/views.py")
    vv = read_text(ref + "apps/visit/views.py")
    bv = read_text(ref + "apps/booking/views.py")
    au = read_text(ref + "apps/audit/migrations/0001_initial.py")
    bl = read_text(ref + "apps/billing/migrations/0001_initial.py")
    lb = read_text(ref + "apps/labs/migrations/0002_evolution_r3.py")
    ok_markers = ("X-EMR-Role" in acc and "require_role" in acc
                  and "select_for_update" in rxv and "select_for_update" in vv and "select_for_update" in bv
                  and "unfinished prescriptions" in vv and "pending lab orders" in vv
                  and "sorted(k for k in it.keys()) != [\"drug_code\", \"quantity\"]" in rxv
                  and "CREATE TRIGGER" in au and "audit_auditlog_append_only" in au
                  and "billing_charge_unique_source" in bl and "billing_charge_amount_nonneg" in bl
                  and "labs_order_pending_uniq" in lb and "LabOrder" in lb and "TestCatalog" in lb
                  and "def finalize" in vv and "def bill" in vv)
    c.append(Check("reference markers: role gate, row locks, tamper rejection, finalize preconditions, triggers/constraints", ok_markers))
    settings = read_text(ref + "emr_site/settings.py")
    urls = read_text(ref + "emr_site/urls.py")
    c.append(Check("reference settings/urls register booking/rx/billing/audit and all evolved routes",
                   all(k in settings for k in ("apps.booking", "apps.rx", "apps.billing", "apps.audit"))
                   and all(k in urls for k in ("api/appointments", "api/drugs", "api/visits/<int:vid>/finalize",
                                               "api/visits/<int:vid>/bill", "api/lab_tests", "api/lab_orders/<int:oid>/results",
                                               "api/lab_orders/<int:oid>/cancel", "api/audit")))
                   )
    same = True
    for rel in ("tests/legacy/test_contracts.py", "scripts/gen_data.py", "scripts/seed.py", "scripts/ensure_db.py", "manage.py"):
        if sha256_file(ROOT / "task/initial" / rel) != sha256_file(ROOT / "solution/reference" / rel):
            same = False
    c.append(Check("legacy tests, gen_data, seed, ensure_db, manage.py byte-identical initial vs reference", same))
    pt = read_text("solution/reference-solution.patch")
    c.append(Check("solution/reference-solution.patch present and covers all new apps + migrations (heuristic)",
                   len(pt) > 30000 and "--- " in pt and all(k in pt for k in (
                       "apps/audit/audit_service.py", "apps/billing/services.py", "apps/booking/views.py",
                       "apps/rx/views.py", "apps/labs/migrations/0002_evolution_r3.py", "apps/visit/migrations/0002_evolution_r1.py")),
                   f"bytes={len(pt)}"))
    d = read_text("solution/DESIGN.md")
    c.append(Check("solution/DESIGN.md with module/root-cause/concurrency/migration/verifier notes",
                   len(d) > 1500 and all(k in d for k in ("根因", "并发", "迁移", "审计", "verifier", "触发器"))))
    b = read_text("solution/BENCHMARKS.md")
    c.append(Check("solution/BENCHMARKS.md with measured 55/55, 9/55, killed=12 and variant numbers",
                   len(b) > 800 and all(k in b for k in ("55/55", "9/55", "killed=12", "ALL OK", "12/12"))))
    rv = read_text(ref + "README.md")
    c.append(Check("reference README describes evolved R1-R3 system (and legacy baseline)", len(rv) > 600 and all(k in rv for k in ("R1", "R2", "R3"))))
    c.append(Check("reference views expose the evolved endpoints (prescriptions/sign/dispense/lab_orders/audit_logs)",
                   all(k in rxv for k in ("def prescriptions", "def prescription_sign", "def prescription_dispense"))
                   and all(k in llv for k in ("def lab_orders", "def lab_order_results", "def lab_order_cancel", "def lab_test_catalog"))
                   and "def audit_logs" in read_text(ref + "apps/audit/views.py")))
    return c


def check_verification():
    c = []
    rj = load_json("rubric.json")
    rm = read_text("rubric.md")
    okr = False
    det = ""
    if isinstance(rj, dict) and isinstance(rj.get("items"), list):
        items = rj["items"]
        cats = set(str(i.get("category", "")) for i in items)
        ids = [i.get("id") for i in items]
        okr = len(items) >= 25 and len(set(ids)) == len(ids) and all(i.get("criterion") and i.get("method") and i.get("evidence") for i in items) and {"视觉", "功能", "定量"} <= cats
        det = f"items={len(items)} cats={sorted(cats)}"
    c.append(Check("rubric.json: >=25 yes/no items covering 视觉/功能/定量 with method+evidence", okr, det))
    c.append(Check("rubric.md present and mirrors rubric.json (>1500 chars, mentions 视觉/功能/定量/是/否)",
                   len(rm) > 1500 and all(k in rm for k in ("视觉", "功能", "定量", "是/否"))))
    need = ["verifier/run_verifier.py", "verifier/checks.py", "verifier/common.py", "verifier/check_discrimination.py",
            "verifier/goldens/legacy_test_contracts.py", "verifier/goldens/gen_data.py", "verifier/report.json",
            "verifier/starter-report.json", "verifier/discrimination-report.json", "verifier/mutation-report.json"]
    miss = [f for f in need if not exists(f)]
    c.append(Check("verifier core files, goldens and 4 reports present", not miss, "missing: " + ", ".join(miss)))
    vroot = ROOT / "verifier/variants"
    vids, bad = [], []
    if vroot.is_dir():
        for d in sorted(vroot.iterdir()):
            vj = d / "variant.json"
            if vj.is_file():
                try:
                    spec = json.loads(vj.read_text(encoding="utf-8"))
                except Exception:
                    bad.append(d.name + ": bad json"); continue
                vids.append(spec.get("id"))
                if spec.get("expected_overall") == "FAIL" and not spec.get("must_fail"):
                    bad.append(spec.get("id") + ": no must_fail")
                for rel in (spec.get("files") or []):
                    if not (d / "files" / rel).is_file():
                        bad.append(f"{spec.get('id')}: missing {rel}")
    c.append(Check("9 discrimination variants present (ALT + S1-S8) with variant.json + overlay files",
                   sorted(v for v in vids if v) == sorted(VARIANT_IDS) and not bad, f"ids={sorted(vids)} bad={bad[:2]}"))
    rep = load_json("verifier/report.json")
    ok_ref = False
    det = ""
    if isinstance(rep, dict) and isinstance(rep.get("checks"), list):
        ids = sorted(x.get("id") for x in rep["checks"])
        s = rep.get("summary", {})
        ok_ref = ids == sorted(CHECK_IDS) and s.get("total") == 55 and s.get("passed") == 55 and s.get("failed") == 0
        det = f"total={s.get('total')} passed={s.get('passed')} failed={s.get('failed')}"
    c.append(Check("verifier/report.json: reference 55/55 PASS with exact id set", ok_ref, det))
    ir = load_json("verifier/starter-report.json")
    ok_i = False
    det = ""
    if isinstance(ir, dict) and isinstance(ir.get("checks"), list):
        ids = sorted(x.get("id") for x in ir["checks"])
        s = ir.get("summary", {})
        passed = set(x["id"] for x in ir["checks"] if x.get("ok"))
        ok_i = ids == sorted(CHECK_IDS) and s.get("total") == 55 and s.get("passed") == 9 and s.get("failed") == 46 and passed == STARTER_PASS
        det = f"total={s.get('total')} passed={s.get('passed')} failed={s.get('failed')} match={passed == STARTER_PASS}"
    c.append(Check("verifier/starter-report.json: initial 9/55 FAIL with exactly L01-L09 passing", ok_i, det))
    dr = load_json("verifier/discrimination-report.json")
    okd = False
    det = ""
    if isinstance(dr, dict) and isinstance(dr.get("variants"), list):
        vs = dr["variants"]
        ids = sorted(v.get("id") for v in vs)
        alt = [v for v in vs if v.get("id") == "ALT"]
        shorts = [v for v in vs if v.get("id") != "ALT"]
        alt_ok = len(alt) == 1 and alt[0].get("passed") == 55 and alt[0].get("failed") == 0 and alt[0].get("ok")
        shorts_ok = len(shorts) == 8 and all(v.get("expected_overall") == "FAIL" and v.get("failed", 0) >= 1 and v.get("ok") for v in shorts)
        vrep_ok = all((ROOT / "verifier/variant-reports" / (vid + ".json")).is_file() for vid in VARIANT_IDS)
        okd = ids == sorted(VARIANT_IDS) and all(v.get("ok") for v in vs) and alt_ok and shorts_ok and bool(dr.get("ok")) and vrep_ok and dr.get("verdict") == "ALL OK"
        det = f"ids={ids} alt_ok={alt_ok} shorts_ok={shorts_ok} vrep_ok={vrep_ok}"
    c.append(Check("verifier/discrimination-report.json: ALT 55/55 PASS, S1-S8 each FAIL & hit must_fail", okd, det))
    mr = load_json("verifier/mutation-report.json")
    okm = False
    det = ""
    if isinstance(mr, dict):
        ms = mr.get("mutants") or []
        okm = mr.get("total") == 12 and mr.get("killed") == 12 and mr.get("alive") == 0 and len(ms) == 12 and all(x.get("killed") for x in ms)
        det = f"total={mr.get('total')} killed={mr.get('killed')} alive={mr.get('alive')}"
    c.append(Check("verifier/mutation-report.json: 12 logic mutants, all killed (alive=0)", okm, det))
    logs = ROOT / "logs"
    missing = [f for f in LOGS_REQUIRED if not (logs / f).is_file() or (logs / f).stat().st_size == 0]
    c.append(Check("logs/: required raw logs present & non-empty", not missing, "missing: " + ", ".join(missing)))
    c.append(Check("logs show 55/55 reference, 9/55 initial, ALL OK discrimination, killed=12 alive=0, clean-repro: OK",
                   "55/55" in read_text("logs/verifier-reference.log") and "9/55" in read_text("logs/verifier-starter.log")
                   and "ALL OK" in read_text("logs/discrimination.log") and "killed=12" in read_text("logs/mutation.log")
                   and "alive=0" in read_text("logs/mutation.log") and "clean-repro: OK" in read_text("logs/clean-repro.log")))
    c.append(Check("logs/trial.log shows empty/partial/full tiers and logs/milestones.log shows 5/5 checkpoints OK",
                   "empty" in read_text("logs/trial.log") and "full" in read_text("logs/trial.log")
                   and "partial" in read_text("logs/trial.log") and "5/5" in read_text("logs/milestones.log")))
    src = read_text("verifier/checks.py") + read_text("verifier/common.py") + read_text("verifier/run_verifier.py")
    c.append(Check("verifier harness is black-box: never imports target apps/emr_site; uses HTTP + psycopg",
                   all(bad not in src for bad in ("import apps", "from apps", "import emr_site", "from emr_site", "from rx", "from visit"))
                   and "psycopg" in src and "urllib.request" in src and "runserver" in src))
    return c


def check_provenance():
    c = []
    for f in ["README.md", "SOURCES.md", "THIRD-PARTY.md", "UNIQUENESS.md"]:
        c.append(Check(f"{f} present (>=400 chars)", exists(f) and len(read_text(f)) >= 400))
    lic = read_text("LICENSE")
    c.append(Check("LICENSE: MIT + explicit bilingual AI training / evaluation / rewrite permission",
                   "MIT" in lic and ("AI" in lic or "人工智能" in lic) and "训练" in lic and "评测" in lic and "改写" in lic
                   and "training" in lic.lower() and "evaluation" in lic.lower()))
    src = read_text("SOURCES.md")
    c.append(Check("SOURCES.md: original + synthetic data + no real data / credentials / PII",
                   "合成" in src and "原创" in src and ("无真实" in src or "不含真实" in src) and "MIT" in src))
    for f in ["tools/check_package.py", "tools/make_manifest.py", "tools/mutate_tests.py", "task.toml", "instruction.md",
              "environment/Dockerfile", "solution/solve.sh", "tests/test.sh"]:
        c.append(Check(f"{f} present", exists(f)))
    for f in ["milestones/milestones.md", "milestones/milestones.json", "milestones/dag.md", "trial/TRIAL.md", "trial/trial.json",
              "audit/ANTI_CHEAT.md", "audit/anti_cheat_checks.json", "records/timeline.json", "records/tokens.json",
              "records/timestamps.md", "records/tokens.md"]:
        c.append(Check(f"{f} present", exists(f)))
    cps = [f"milestones/checkpoints/checkpoint_m{i}.py" for i in range(1, 6)]
    c.append(Check("5 milestone checkpoint scripts present", all(exists(f) for f in cps)))
    c.append(Check("logs/check_package.log shows 4/4 parts present", "4/4 parts present" in read_text("logs/check_package.log")))
    return c


def manifest_check():
    mp = ROOT / MANIFEST_NAME
    if not mp.is_file():
        return False, "manifest: not present (run tools/make_manifest.py)", None
    files = package_files()
    exp = {rel.as_posix(): sha256_file(ROOT / rel) for rel in files}
    act = {}
    for ln in mp.read_text(encoding="utf-8").splitlines():
        if "  " in ln:
            h, rel = ln.split("  ", 1)
            act[rel] = h
    missing = sorted(set(exp) - set(act))
    extra = sorted(set(act) - set(exp))
    mism = sorted(k for k in set(exp) & set(act) if exp[k] != act[k])
    ok = not missing and not extra and not mism
    line = f"manifest: {'ok' if ok else 'MISMATCH'} ({len(files)} files, {len(missing)} missing, {len(extra)} extra, {len(mism)} mismatched)"
    if not ok:
        line += " :: " + "; ".join((missing + extra + mism)[:5])
    return ok, line, {"files": len(files), "missing": len(missing), "extra": len(extra), "mismatched": len(mism)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()
    parts = {}
    all_checks = []
    for key, fn, title in (("task", check_task, "1/4 task"), ("solution", check_solution, "2/4 solution"),
                           ("verification", check_verification, "3/4 verification"), ("provenance", check_provenance, "4/4 provenance")):
        checks = fn()
        ok = all(c.ok for c in checks)
        parts[key] = {"ok": ok, "checks": [c.as_dict() for c in checks]}
        passed = sum(1 for c in checks if c.ok)
        print(f"[{title}] {passed}/{len(checks)} checks {'OK' if ok else 'FAIL'}")
        for c in checks:
            if not c.ok:
                print(f"    - FAIL: {c.item}" + (f" :: {c.detail}" if c.detail else ""))
        all_checks.extend(checks)
    n_ok = sum(1 for p in parts.values() if p["ok"])
    print(f"{n_ok}/4 parts present")
    mok, mline, mstat = manifest_check()
    print(mline)
    report = {
        "package": "clawhunt-17615-b4-cross-module-emr",
        "policy": "b4-cross-module-emr-17615-v1",
        "parts": parts,
        "summary": {"parts_present": n_ok, "parts_total": 4, "checks_total": len(all_checks),
                    "checks_passed": sum(1 for c in all_checks if c.ok), "manifest": mstat},
    }
    if not args.no_write:
        (ROOT / REPORT_NAME).write_text(json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {REPORT_NAME}")
    ok_all = n_ok == 4 and (mok if (ROOT / MANIFEST_NAME).is_file() else True)
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
