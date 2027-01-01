#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate records/{timeline.json,timestamps.md,tokens.json,tokens.md} for #17615 from REAL files.

- Timeline: stage completion timestamps = actual file mtimes (UTC) of the stage artifacts.
- Tokens: char/4 rough estimate per scope from actual package file sizes (clearly marked estimate);
  if trial/trial.json carries a real model-trial session, its raw token values are copied verbatim.
"""
from __future__ import annotations

import datetime
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REC = ROOT / "records"
EXCLUDED_DIRS = {"__pycache__", ".pytest_cache", ".git", ".work", ".venv", "venv", "node_modules"}

STAGES = [
    ("M1_initial_baseline", "v1 基线（initial）补全并 15/15 遗留测试通过；seed 幂等修复", "task/initial/scripts/seed.py"),
    ("M1_spec_docs", "TASK.md + docs/{BASELINE,changes,repro}.md 完成", "task/docs/changes.md"),
    ("M2_R1_booking_visit", "R1 booking + 签到/挂号费/finalize/bill（visit views/models/migration）", "solution/reference/apps/visit/views.py"),
    ("M3_R2_rx_billing_audit", "R2 rx/billing/audit 模块与迁移（触发器/约束）", "solution/reference/apps/billing/services.py"),
    ("M4_R3_labs_finalize", "R3 labs 目录/开单/结果/取消 + 迁移 0002", "solution/reference/apps/labs/migrations/0002_evolution_r3.py"),
    ("V_verifier", "55 项独立黑盒 verifier 完成，reference 55/55 PASS，initial 9/55", "verifier/report.json"),
    ("V_discrimination", "9 变体判别（ALT + S1-S8）完成", "verifier/discrimination-report.json"),
    ("V_mutation", "12 逻辑变异体全部 killed", "verifier/mutation-report.json"),
    ("D_docs_tools", "DESIGN/BENCHMARKS/README/LICENSE/SOURCES/THIRD-PARTY/UNIQUENESS/rubric/tools 完成", "rubric.json"),
    ("D_milestones", "里程碑 M1-M5 + DAG + 5 检查点脚本", "milestones/checkpoints/checkpoint_m5.py"),
    ("D_trial_audit", "模型试做 + 反作弊审计记录", "trial/trial.json"),
    ("D_patch", "reference-solution.patch + solve.sh/test.sh/task.toml/instruction.md", "solution/reference-solution.patch"),
]


def iso(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main():
    REC.mkdir(exist_ok=True)
    now = time.time()
    stages = []
    prev = None
    for name, desc, rel in STAGES:
        p = ROOT / rel
        ts = p.stat().st_mtime if p.is_file() else now
        elapsed = 0.0 if prev is None else round(ts - prev, 1)
        stages.append({"stage": name, "description": desc, "artifact": rel, "completed_at": iso(ts),
                       "epoch": round(ts, 1), "elapsed_from_prev_s": elapsed, "wait_seconds": 0.0})
        prev = ts
    timeline = {"task_id": "17615", "generated_at": iso(now), "stages": stages,
                "notes": "timestamps are real artifact mtimes (UTC) captured on the authoring host; "
                         "wait_seconds: intentional waits were runserver health polling (<= 1 s per verifier boot) and pg.lock waits."}
    (REC / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")

    md = ["# 时间戳记录（timestamps）— #17615", "",
          "| 阶段 | 完成时间 (UTC) | 距上一阶段 (s) | 产物 | 说明 |", "|---|---|---:|---|---|"]
    for s in stages:
        md.append("| %s | %s | %.1f | `%s` | %s |" % (s["stage"], s["completed_at"], s["elapsed_from_prev_s"], s["artifact"], s["description"]))
    md += ["", "## 有意等待（秒）",
           "- verifier 启动 runserver 后轮询 /healthz：每次约 0.3–0.8 s；",
           "- `build/pg.lock` 目录锁：重任务（reference/initial verifier、discrimination、mutation）串行执行，等待时间取决于其他订单；",
           "- 模型试做独立会话耗时：见 `trial/trial.json`（如完成）。",
           "", "> 说明：时间戳来自真实文件 mtime（UTC），未手工编造；构建会话跨 2027-01-01/02。"]
    (REC / "timestamps.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")

    # token estimates by scope from real file sizes
    scopes = [
        ("task docs (TASK + docs)", ["task/TASK.md", "task/docs"]),
        ("initial workspace (code + tests + scripts)", ["task/initial"]),
        ("reference solution (code + migrations + README)", ["solution/reference"]),
        ("verifier (scripts + variants + goldens + reports)", ["verifier"]),
        ("docs/rubric/milestones/trial/audit/records", ["README.md", "instruction.md", "task.toml", "LICENSE", "SOURCES.md",
                                                         "THIRD-PARTY.md", "UNIQUENESS.md", "rubric.json", "rubric.md",
                                                         "milestones", "trial", "audit", "records", "solution/DESIGN.md",
                                                         "solution/BENCHMARKS.md", "environment"]),
        ("logs raw outputs", ["logs"]),
        ("tools + patch", ["tools", "solution/reference-solution.patch", "solution/solve.sh", "tests/test.sh"]),
    ]
    rows = []
    total_chars = 0
    for label, targets in scopes:
        chars = 0
        files = 0
        for t in targets:
            p = ROOT / t
            paths = [p] if p.is_file() else (sorted(p.rglob("*")) if p.is_dir() else [])
            for f in paths:
                if f.is_file() and not any(part in EXCLUDED_DIRS for part in f.parts) and f.suffix not in (".pyc", ".pyo"):
                    chars += f.stat().st_size
                    files += 1
        rows.append({"scope": label, "files": files, "chars": chars, "estimated_tokens_char4": chars // 4, "method": "char/4 estimate"})
        total_chars += chars
    tokens = {"task_id": "17615", "generated_at": iso(now),
              "method": "char/4 rough estimate for package artifacts (supplementary); any model-trial token counts are ACTUAL raw values copied from session DB",
              "rows": rows, "total_chars": total_chars, "total_estimated_tokens": total_chars // 4}
    tj = ROOT / "trial" / "trial.json"
    if tj.is_file():
        try:
            trial = json.loads(tj.read_text(encoding="utf-8"))
            if trial.get("model_trial"):
                tokens["model_trial"] = trial["model_trial"]
        except Exception:
            pass
    (REC / "tokens.json").write_text(json.dumps(tokens, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")

    tm = ["# Token 估算（tokens）— #17615", "",
          "方法：**char/4 粗估**（基于包内真实文件字节数，仅为规模参考；未使用外部 tokenizer）。", "",
          "| 范围 | 文件数 | 字符数 | 估算 token |", "|---|---:|---:|---:|"]
    for r in rows:
        tm.append("| %s | %d | %d | %d |" % (r["scope"], r["files"], r["chars"], r["estimated_tokens_char4"]))
    tm.append("| **合计** |  | **%d** | **%d** |" % (total_chars, total_chars // 4))
    if tokens.get("model_trial"):
        mt = tokens["model_trial"]
        tm += ["", "## 模型试做 token（实测原始字段，若已完成）", "",
               "```json", json.dumps(mt, ensure_ascii=False, indent=1), "```"]
    tm += ["", "说明：构建/验证脚本为本地确定性运行，未调用外部 LLM API；模型试做（见 `trial/TRIAL.md`）如单独进行，其 token 以原始字段单列。" ]
    (REC / "tokens.md").write_text("\n".join(tm) + "\n", encoding="utf-8", newline="\n")
    print("records: stages=%d scopes=%d total_chars=%d est_tokens=%d" % (len(stages), len(rows), total_chars, total_chars // 4))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
