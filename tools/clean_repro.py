#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Clean reproduction for #17615: fresh copy of task/initial -> git apply reference-solution.patch
-> byte-compare with solution/reference -> run legacy tests -> run the 55-check verifier.

Writes logs/clean-repro.log (ends with "clean-repro: OK" on success).
Requires PostgreSQL (native 127.0.0.1:54329 by default; override with EMR_VERIFY_PG_*).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "logs"
LOGS.mkdir(exist_ok=True)
PY = sys.executable


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def file_map(root):
    out = {}
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in ("__pycache__", ".pytest_cache", ".git", ".work")]
        for f in fn:
            if f.endswith((".pyc", ".pyo")):
                continue
            p = os.path.join(dp, f)
            out[os.path.relpath(p, root).replace("\\", "/")] = sha(p)
    return out


def run(args, cwd=None, env=None, timeout=1200):
    e = dict(os.environ, PYTHONUTF8="1")
    if env:
        e.update(env)
    return subprocess.run(args, cwd=cwd, env=e, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


def main():
    lines = []
    (ROOT / "verifier" / ".work").mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="emr17615_clean_", dir=str(ROOT / "verifier" / ".work"))
    ws = os.path.join(tmp, "ws")
    shutil.copytree(str(ROOT / "task" / "initial"), ws, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".git"))
    with open(os.path.join(ws, ".gitattributes"), "w", encoding="utf-8", newline="\n") as f:
        f.write("* text=auto eol=lf\n")
    run(["git", "init", "-q"], cwd=ws)
    r = run(["git", "-c", "core.autocrlf=false", "apply", "--whitespace=nowarn", str(ROOT / "solution" / "reference-solution.patch")], cwd=ws)
    lines.append("git apply rc=%d %s" % (r.returncode, (r.stdout + r.stderr).strip()[:200]))
    if r.returncode != 0:
        (LOGS / "clean-repro.log").write_text("\n".join(lines) + "\nclean-repro: FAIL\n", encoding="utf-8", newline="\n")
        return 1
    a, b = file_map(ws), file_map(ROOT / "solution" / "reference")
    diff = sorted(k for k in set(a) & set(b) if a[k] != b[k])
    only_a, only_b = sorted(set(a) - set(b)), sorted(set(b) - set(a))
    same = not diff and not only_a and not only_b
    lines.append("apply files=%d reference files=%d mismatched=%d only_applied=%s only_reference=%s" % (len(a), len(b), len(diff), only_a, only_b))
    # legacy tests on the patched workspace (own scratch DB)
    env = {"EMR_DB_NAME": "emr_17615_clean", "EMR_DB_HOST": os.environ.get("EMR_VERIFY_PG_HOST", "127.0.0.1"),
           "EMR_DB_PORT": os.environ.get("EMR_VERIFY_PG_PORT", "54329"), "EMR_DB_USER": os.environ.get("EMR_VERIFY_PG_USER", "postgres"),
           "EMR_DB_PASSWORD": os.environ.get("EMR_VERIFY_PG_PASSWORD", ""), "EMR_DEBUG": "0"}
    lt = run([PY, "-X", "utf8", "manage.py", "test", "tests.legacy", "-v", "1", "--noinput", "--keepdb"], cwd=ws, env=env)
    lt_out = lt.stdout + lt.stderr
    lt_ok = lt.returncode == 0 and "Ran 15 tests" in lt_out and "OK" in lt_out
    lines.append("legacy tests rc=%d ran15=%s ok=%s" % (lt.returncode, "Ran 15 tests" in lt_out, lt_ok))
    (LOGS / "legacy-tests.log").write_text("\n".join(lt_out.splitlines()[-8:]) + "\n", encoding="utf-8", newline="\n")
    # verifier on the clean patched workspace
    out = os.path.join(tmp, "report.json")
    vr = run([PY, "-X", "utf8", str(ROOT / "verifier" / "run_verifier.py"), "--target", ws, "--label", "cleanrepro", "--out", out])
    rep = json.loads(Path(out).read_text(encoding="utf-8")) if os.path.isfile(out) else {}
    s = rep.get("summary", {})
    v_ok = s.get("total") == 55 and s.get("passed") == 55 and s.get("failed") == 0
    lines.append("verifier clean workspace: %s/55 passed, failed=%s (rc=%d)" % (s.get("passed"), s.get("failed"), vr.returncode))
    lines.append("clean-repro: %s" % ("OK" if (same and lt_ok and v_ok) else "FAIL"))
    (LOGS / "clean-repro.log").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    shutil.rmtree(tmp, ignore_errors=True)
    print("\n".join(lines))
    return 0 if (same and lt_ok and v_ok) else 1


if __name__ == "__main__":
    sys.exit(main())
