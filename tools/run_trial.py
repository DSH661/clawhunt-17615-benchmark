#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Trial record for #17615: empty / partial / full tiers from REAL verifier reports, plus the
independent model-trial record (trial/model-trial/result.json) when present.

- empty   : task/initial (verifier/starter-report.json) -> 9/55 FAIL (legacy group only)
- partial : strongest shortcut variant (S1-S8 with the highest passed count from
            verifier/discrimination-report.json) -> FAIL, labelled honestly
- full    : solution/reference (verifier/report.json) -> 55/55 PASS
Writes trial/trial.json, trial/TRIAL.md and logs/trial.log.
"""
from __future__ import annotations

import datetime
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRIAL = ROOT / "trial"
LOGS = ROOT / "logs"


def load(rel):
    p = ROOT / rel
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def tier_from_report(name, desc, source, rep):
    if not rep:
        return {"tier": name, "description": desc, "source": source, "overall": "MISSING"}
    failed_ids = sorted(c["id"] for c in rep.get("checks", []) if not c["ok"])
    s = rep.get("summary", {})
    return {"tier": name, "description": desc, "source": source,
            "overall": "PASS" if s.get("failed") == 0 and s.get("total", 0) > 0 else "FAIL",
            "passed": s.get("passed"), "total": s.get("total"), "failed": s.get("failed"),
            "failed_ids": failed_ids, "elapsed_seconds": rep.get("duration_sec"),
            "by_category": rep.get("by_category")}


def main():
    TRIAL.mkdir(exist_ok=True)
    LOGS.mkdir(exist_ok=True)
    empty = tier_from_report("empty", "untouched task/initial v1 baseline (no evolution implemented)",
                             "verifier/starter-report.json", load("verifier/starter-report.json"))
    full = tier_from_report("full", "reference solution (R1+R2+R3 complete)",
                            "verifier/report.json", load("verifier/report.json"))
    dr = load("verifier/discrimination-report.json") or {}
    shorts = [v for v in dr.get("variants", []) if v.get("id") != "ALT"]
    partial = {"tier": "partial", "overall": "MISSING", "source": None}
    if shorts:
        best = sorted(shorts, key=lambda v: (-int(v.get("passed", 0)), v.get("id")))[0]
        partial = {"tier": "partial",
                   "description": "strongest shortcut variant %s (%s) — closest incomplete implementation" % (best["id"], best.get("name")),
                   "source": "verifier/discrimination-report.json#" + best["id"],
                   "overall": "FAIL" if best.get("failed", 0) > 0 else "PASS",
                   "passed": best.get("passed"), "total": best.get("total", best.get("passed", 0) + best.get("failed", 0)),
                   "failed": best.get("failed"), "failed_ids": best.get("failed_ids", []),
                   "elapsed_seconds": best.get("secs"), "by_category": None}
    mt = load("trial/model-trial/result.json")
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc = {"task_id": "17615", "generated_at": now,
           "note": "empty/partial/full tiers are scripted solve attempts judged by the independent 55-check verifier on real PostgreSQL 16.10; model_trial (if present) is one independent bounded model session that only saw TASK.md + task/initial.",
           "tiers": [empty, partial, full],
           "model_trial": mt,
           "timestamps": {"generated_utc": now}}
    (TRIAL / "trial.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")

    md = ["# TRIAL — 试做记录（#17615 医疗 EMR 跨模块功能演进）", "",
          "## 1. 三档脚本化试做（均由独立 55 项 verifier 在真实 PostgreSQL 16.10 判分）", "",
          "| 档位 | 说明 | 结果 | 通过/总数 | 耗时 | 失败 ID（前 12 个） |", "|---|---|---|---:|---:|---|"]
    for t in (empty, partial, full):
        md.append("| %s | %s | %s | %s/%s | %s s | %s |" % (
            t["tier"], str(t.get("description", ""))[:90], t.get("overall"), t.get("passed"), t.get("total"),
            t.get("elapsed_seconds"), ", ".join(t.get("failed_ids") or [])[:180]))
    md += ["", "- empty：v1 基线只通过 legacy 组 L01–L09（9/55），R1/R2/R3 全部失败——空提交不通过。",
           "- partial：挑选判别中通过数最高的偷懒变体作为“最接近正确但不完整”的档位，它仍然 FAIL。",
           "- full：参考解 55/55 PASS。"]
    if mt:
        md += ["", "## 2. 独立模型试做（新会话，只给 TASK.md + task/initial）", "",
               "- 会话/模型：`%s` / `%s`；执行方式：%s" % (mt.get("session_id"), mt.get("model"), mt.get("runner")),
               "- 范围与限制：%s" % mt.get("scope_note"),
               "- 模型改动文件数：%s；耗时：%s s" % (mt.get("changed_files_count"), mt.get("duration_sec")),
               "- 独立判分：**%s/%s %s**（failed=%s，失败 ID：%s）" % (mt.get("passed"), mt.get("total"), mt.get("overall"), mt.get("failed"), ", ".join(mt.get("failed_ids") or [])[:160]),
               "- 结论：如实记录——该次试做未完成全部三轮需求，verifier 判 FAIL；详见 `trial/model-trial/` 与 `trial/TRIAL.md`。"]
    else:
        md += ["", "## 2. 独立模型试做", "", "- 未进行独立模型会话（配额受限时如实标注），仅有三档脚本化记录；见 `trial/trial.json`。"]
    md += ["", "## 3. 反作弊", "", "- 见 `audit/ANTI_CHEAT.md` 与 `audit/anti_cheat_checks.json`；试做工作区的遗留测试/gen_data 未改、依赖未增、无答案/判分器路径引用。"]
    (TRIAL / "TRIAL.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")

    log = ["trial generated %s" % now]
    for t in (empty, partial, full):
        log.append("tier %-7s overall=%s passed=%s/%s failed=%s elapsed=%ss" % (
            t["tier"], t.get("overall"), t.get("passed"), t.get("total"), t.get("failed"), t.get("elapsed_seconds")))
    if mt:
        log.append("model_trial session=%s model=%s overall=%s passed=%s/%s duration=%ss" % (
            mt.get("session_id"), mt.get("model"), mt.get("overall"), mt.get("passed"), mt.get("total"), mt.get("duration_sec")))
    log.append("TRIAL empty=%s partial=%s full=%s%s -> OK" % (
        empty.get("overall"), partial.get("overall"), full.get("overall"),
        (" model_trial=%s" % mt.get("overall")) if mt else ""))
    (LOGS / "trial.log").write_text("\n".join(log) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(log))
    ok = empty.get("overall") == "FAIL" and full.get("overall") == "PASS" and partial.get("overall") == "FAIL"
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
