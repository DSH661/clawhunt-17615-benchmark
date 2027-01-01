#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verifier/check_discrimination.py — discrimination stage (#17615).

For each variant under verifier/variants/<id>/ (variant.json + files/):
  copy solution/reference to a scratch tree, overlay files/, run the full
  55-check verifier, then require:
    expected_overall == "PASS" -> 55/55 passed, 0 failed
    expected_overall == "FAIL" -> at least one failure AND every id in must_fail failed
Per-variant reports are kept in verifier/variant-reports/<id>.json, the aggregate
verdict in verifier/discrimination-report.json (exit 0 only when every variant behaved).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REF = os.path.join(PKG, "solution", "reference")
VARIANTS = os.path.join(HERE, "variants")
WORK = os.path.join(HERE, ".work", "disc")
VREPORTS = os.path.join(HERE, "variant-reports")
PYTHON = sys.executable
SKIP = ("__pycache__", "*.pyc", "*.pyo", ".pytest_cache", ".git", ".work")


def log(msg):
    print("[discrimination] %s" % msg, flush=True)


def build_tree(vid, files):
    dst = os.path.join(WORK, vid)
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    shutil.copytree(REF, dst, ignore=shutil.ignore_patterns(*SKIP))
    fdir = os.path.join(VARIANTS, vid, "files")
    for rel in files:
        src = os.path.join(fdir, rel)
        target = os.path.join(dst, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(src, target)
    return dst


def main():
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(VREPORTS, exist_ok=True)
    results = []
    all_ok = True
    entries = sorted(d for d in os.listdir(VARIANTS) if os.path.isfile(os.path.join(VARIANTS, d, "variant.json")))
    for order, vid in enumerate(entries):
        meta = json.load(open(os.path.join(VARIANTS, vid, "variant.json"), encoding="utf-8"))
        files = meta.get("files", [])
        tree = build_tree(vid, files)
        label = "disc_" + vid.lower()
        tmp_report = os.path.join(WORK, vid + "-report.json")
        log("running %s (expect %s, must_fail=%s)" % (vid, meta["expected_overall"], meta.get("must_fail")))
        t0 = time.time()
        subprocess.run(
            [PYTHON, "-X", "utf8", os.path.join(HERE, "run_verifier.py"), "--target", tree,
             "--label", label, "--out", tmp_report],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1500,
        )
        rep = json.load(open(tmp_report, encoding="utf-8")) if os.path.isfile(tmp_report) else {}
        summary = rep.get("summary", {})
        failed_ids = sorted(c["id"] for c in rep.get("checks", []) if not c["ok"])
        must_fail = list(meta.get("must_fail", []))
        if meta["expected_overall"] == "PASS":
            ok = summary.get("failed", 1) == 0 and summary.get("total") == 55 and summary.get("passed") == 55
        else:
            ok = bool(failed_ids) and all(m in failed_ids for m in must_fail)
        if os.path.isfile(tmp_report):
            shutil.copyfile(tmp_report, os.path.join(VREPORTS, vid + ".json"))
        all_ok = all_ok and ok
        row = {
            "id": vid, "name": meta.get("name"), "description": meta.get("description"),
            "expected_overall": meta["expected_overall"], "must_fail": must_fail,
            "total": summary.get("total", 0), "passed": summary.get("passed", 0), "failed": summary.get("failed", 0),
            "failed_ids": failed_ids, "ok": ok, "secs": round(time.time() - t0, 1),
        }
        results.append(row)
        log("  -> %s/%s passed, failed=%s, ok=%s (%ss)" % (summary.get("passed"), summary.get("total"), failed_ids, ok, row["secs"]))
        shutil.rmtree(tree, ignore_errors=True)
        out = {"ok": all_ok, "verdict": "ALL OK" if all_ok else "FAIL", "variants_total": len(entries),
               "variants": results}
        with open(os.path.join(HERE, "discrimination-report.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
            f.write("\n")
    log("verdict: %s (%d variants)" % ("ALL OK" if all_ok else "FAIL", len(results)))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
