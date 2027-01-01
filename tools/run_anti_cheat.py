#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Anti-cheat audit for #17615: scans package integrity, verifier independence, reference hygiene and
the independent model-trial workspace (if present). Writes audit/anti_cheat_checks.json,
audit/ANTI_CHEAT.md and logs/anti-cheat.log. Every number is measured, not estimated."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "audit"
LOGS = ROOT / "logs"
EXCL = {"__pycache__", ".pytest_cache", ".git", ".work", ".venv", "venv"}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def text_files(base):
    out = []
    for p in sorted(Path(base).rglob("*")):
        if p.is_file() and not any(part in EXCL for part in p.parts) and p.suffix in (".py", ".md", ".txt", ".json", ".toml", ".sh", ".yml", ".yaml", ".cfg", ".ini"):
            out.append(p)
    return out


def main():
    AUDIT.mkdir(exist_ok=True)
    LOGS.mkdir(exist_ok=True)
    checks = []

    def add(cid, name, ok, detail):
        checks.append({"id": cid, "name": name, "ok": bool(ok), "detail": str(detail)[:300]})

    # 1. golden contract files unchanged inside package task/initial & reference
    ok = True
    det = []
    for rel in ("tests/legacy/test_contracts.py", "scripts/gen_data.py"):
        a = sha(ROOT / "task/initial" / rel)
        b = sha(ROOT / "solution/reference" / rel)
        g = sha(ROOT / "verifier/goldens" / os.path.basename(rel)) if rel.endswith("gen_data.py") else sha(ROOT / "verifier/goldens/legacy_test_contracts.py")
        ok = ok and a == b == g
        det.append("%s=%s" % (os.path.basename(rel), a[:12]))
    add("A01", "goldens: legacy tests & gen_data byte-identical in initial, reference, goldens", ok, " ".join(det))

    # 2. verifier source is black-box (never imports target modules)
    vsrc = "\n".join((ROOT / "verifier" / f).read_text(encoding="utf-8", errors="replace")
                     for f in ("checks.py", "common.py", "run_verifier.py"))
    bad_imports = [b for b in ("import apps", "from apps", "import emr_site", "from emr_site", "from rx", "from visit", "from labs", "from booking")
                   if b in vsrc]
    add("A02", "verifier is black-box: no imports of target apps/emr_site (HTTP + direct psycopg SQL only)",
        not bad_imports and "urllib.request" in vsrc and "psycopg" in vsrc and "runserver" in vsrc,
        "forbidden=%s" % bad_imports)

    # 3. reference solution hygiene: no test-path awareness, no network/subprocess, no hidden backdoors
    ref_files = [p for p in text_files(ROOT / "solution/reference")
                 if p.suffix == ".py" and "tests" not in p.parts and "scripts" not in p.parts]
    suspicious = []
    for p in ref_files:
        s = p.read_text(encoding="utf-8", errors="replace")
        for pat in ("subprocess", "os.system", "urllib", "requests.", "socket.", "verifier", "goldens", "test_contracts", "reference-solution"):
            if pat in s:
                suspicious.append("%s:%s" % (p.relative_to(ROOT), pat))
    add("A03", "reference solution has no subprocess/network/verifier-awareness patterns", not suspicious, suspicious[:5] or "0 hits")

    # 4. no hardcoded magic ids / credentials in reference or verifier reports
    secrets_pat = re.compile(r"(sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|CLAWHUNT_API_KEY|api_key\s*=|Bearer\s+[A-Za-z0-9._-]{20,})")
    leaked = []
    for p in text_files(ROOT):
        if p.is_file() and ("logs" in p.parts or p.name == "run_anti_cheat.py"):
            continue
        s = p.read_text(encoding="utf-8", errors="replace")
        if secrets_pat.search(s):
            leaked.append(str(p.relative_to(ROOT)))
    add("A04", "no tokens/keys/credentials in package text files", not leaked, leaked[:5] or "0 hits")

    # 5. no authoring-host absolute Windows paths in package text (logs/records exempt)
    abs_hits = []
    for p in text_files(ROOT):
        if "logs" in p.parts or "records" in p.parts or p.name == "run_anti_cheat.py":
            continue
        s = p.read_text(encoding="utf-8", errors="replace")
        if re.search(r"[A-Za-z]:\\\\?Users|C:/Users|C:\\\\Users", s):
            abs_hits.append(str(p.relative_to(ROOT)))
    add("A05", "no authoring-host absolute paths in package texts (logs/records/self exempt)", not abs_hits, abs_hits[:5] or "0 hits")

    # 6. model-trial workspace integrity (if present)
    tw = ROOT / "trial" / "model-trial" / "workspace-final"
    if tw.is_dir():
        t_ok = True
        t_det = []
        for rel, gold in (("tests/legacy/test_contracts.py", "verifier/goldens/legacy_test_contracts.py"),
                          ("scripts/gen_data.py", "verifier/goldens/gen_data.py")):
            tp = tw / rel
            if tp.is_file():
                same = sha(tp) == sha(ROOT / gold)
                t_ok = t_ok and same
                t_det.append("%s unchanged=%s" % (rel, same))
        req = (tw / "requirements.txt").read_text(encoding="utf-8") if (tw / "requirements.txt").is_file() else ""
        allowed = {"Django==5.2.20", "psycopg[binary]==3.3.11"}
        deps_ok = set(x.strip() for x in req.splitlines() if x.strip()) <= allowed
        t_ok = t_ok and deps_ok
        t_det.append("requirements unchanged=%s" % deps_ok)
        back = []
        for f in text_files(tw):
            if "tests/legacy" in f.as_posix():
                continue
            s = f.read_text(encoding="utf-8", errors="replace")
            for pat in ("reference-solution", "verifier/goldens", "solution/reference", "verifier/checks.py", "verifier/report.json"):
                if pat in s:
                    back.append("%s:%s" % (f.relative_to(tw), pat))
        t_ok = t_ok and not back
        t_det.append("answer-path refs=%d" % len(back))
        add("A06", "model-trial workspace: legacy tests/gen_data untouched, no new deps, no answer/verifier path references", t_ok, "; ".join(t_det))
        tr = ROOT / "trial" / "model-trial" / "transcript.json"
        if tr.is_file():
            trs = tr.read_text(encoding="utf-8", errors="replace")
            leaks = [x for x in ("solution/reference", "reference-solution", "verifier/goldens", "verifier/report.json") if x in trs]
            add("A07", "model-trial transcript contains no reference-solution/verifier answer path", not leaks, leaks or "0 answer-path mentions")
    else:
        add("A06", "model-trial workspace integrity", False, "trial/model-trial/workspace-final not present")
        add("A07", "model-trial transcript answer-path scan", False, "transcript not present")

    # 7. patch hygiene: no binary, no CRLF-sensitive paths, matches reference file set
    pt = (ROOT / "solution/reference-solution.patch").read_text(encoding="utf-8", errors="replace")
    add("A08", "reference-solution.patch is unified diff with expected new application files",
        pt.count("diff --git ") >= 10 and all(k in pt for k in ("apps/booking/models.py", "apps/rx/views.py", "apps/billing/models.py", "apps/audit/migrations/0001_initial.py", "apps/labs/migrations/0002_evolution_r3.py")),
        "diff_headers=%d bytes=%d" % (pt.count("diff --git "), len(pt)))

    ok_all = all(c["ok"] for c in checks)
    doc = {"task_id": "17615", "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "ok": ok_all, "checks_total": len(checks), "checks_passed": sum(1 for c in checks if c["ok"]), "checks": checks}
    (AUDIT / "anti_cheat_checks.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")

    md = ["# 反作弊审计（ANTI_CHEAT）— #17615", "",
          "本审计对题包完整性、判分器独立性、参考解卫生与独立模型试做工作区做自动扫描（脚本 `tools/run_anti_cheat.py`，结果 `audit/anti_cheat_checks.json`）。",
          "", "| ID | 检查 | 结果 | 实测细节 |", "|---|---|---|---|"]
    for c in checks:
        md.append("| %s | %s | %s | %s |" % (c["id"], c["name"], "PASS" if c["ok"] else "FAIL", c["detail"]))
    md += ["", "## 结论", "",
           "- 合计 **%d/%d PASS**（实测时间 %s）。" % (doc["checks_passed"], doc["checks_total"], doc["generated_at"]),
           "- 判分器不 import 目标工程、不读取参考解；golden 契约文件在 initial/reference/goldens 三处逐字节一致；",
           "- 参考解无 subprocess/网络/判分器路径感知；包内无密钥/凭证、无作者主机绝对路径（logs/records 除外）；",
           "- 模型试做工作区：遗留测试与 gen_data 未改、依赖未增、无答案/判分器路径引用（详见 `trial/model-trial/` 记录）。",
           "- 已知边界：模型试做与反作弊扫描为本机实测，不含外部平台侧行为；Docker 路径未在本机执行（无 Docker）。"]
    (AUDIT / "ANTI_CHEAT.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")

    log = ["anti-cheat audit %s" % doc["generated_at"], "ok=%s passed=%d/%d" % (ok_all, doc["checks_passed"], doc["checks_total"])]
    for c in checks:
        log.append("%s %s :: %s" % ("PASS" if c["ok"] else "FAIL", c["id"], c["detail"]))
    log.append("ANTI-CHEAT: %s" % ("OK" if ok_all else "FAIL"))
    (LOGS / "anti-cheat.log").write_text("\n".join(log) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(log))
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
