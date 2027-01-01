#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verifier/run_verifier.py — boot a workspace black-box and run the 55-check battery.

Usage:
    python verifier/run_verifier.py --target solution/reference --label reference --out verifier/report.json
    python verifier/run_verifier.py --target task/initial --label initial --out verifier/starter-report.json
    python verifier/run_verifier.py --tree <copy> --label S1 --out tmp/s1.json
Exit code 0 = all checks passed, 1 = at least one failed, 2 = boot error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import (HERE, PKG, Workspace, log, sql_rows)  # noqa: E402
from checks import run_checks  # noqa: E402


def display_tree(target: str) -> str:
    """Relative POSIX path under the package when possible (never leak host absolute paths)."""
    ap = os.path.abspath(target)
    try:
        rel = os.path.relpath(ap, PKG)
        if not rel.startswith(".."):
            return rel.replace("\\", "/")
    except Exception:
        pass
    return os.path.basename(ap.rstrip("\\/"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", "--tree", dest="target", required=True, help="workspace under test")
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--db", default=None)
    args = ap.parse_args()

    db = args.db or ("emr_17615_v_" + "".join(c if c.isalnum() else "_" for c in args.label)[:28])
    out = args.out or os.path.join(HERE, "report-%s.json" % args.label)
    ws = Workspace(args.target, db, python=args.python)
    t0 = time.time()
    report = {"label": args.label, "tree": display_tree(args.target), "db": db}
    try:
        boot = ws.boot()
        report["boot"] = boot
        meta = run_checks(ws)
        report.update(meta)
    except Exception as exc:  # noqa: BLE001
        log("boot/run failed: %s: %s" % (type(exc).__name__, exc))
        report.update({"boot_error": "%s: %s" % (type(exc).__name__, exc),
                       "checks": [], "summary": {"total": 0, "passed": 0, "failed": 0}, "by_category": {}})
    finally:
        ws.stop()
        try:
            report["duration_sec"] = round(time.time() - t0, 1)
            os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
            with open(out, "w", encoding="utf-8", newline="\n") as f:
                json.dump(report, f, ensure_ascii=False, indent=1, default=str)
        except Exception as exc:  # noqa: BLE001
            log("failed to write report: %s" % exc)

    s = report.get("summary", {})
    cats = " ".join("%s:%d/%d" % (k, v["passed"], v["total"]) for k, v in sorted(report.get("by_category", {}).items()))
    log("done %s: %s/%s passed, %s failed [%s] in %ss -> %s" % (
        args.label, s.get("passed"), s.get("total"), s.get("failed"), cats, report.get("duration_sec"), out))
    if report.get("boot_error"):
        return 2
    return 0 if s.get("failed", 1) == 0 and s.get("total", 0) > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
