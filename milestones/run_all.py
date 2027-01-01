# -*- coding: utf-8 -*-
"""Run all 5 milestone checkpoints and print a summary (#17615)."""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
CPS = [os.path.join(HERE, "checkpoints", "checkpoint_m%d.py" % i) for i in range(1, 6)]
ok = 0
for p in CPS:
    r = subprocess.run([sys.executable, "-X", "utf8", p], capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout + r.stderr).strip()
    name = os.path.basename(p)
    if r.returncode == 0:
        ok += 1
        print("%s: OK" % name)
    else:
        print("%s: FAIL :: %s" % (name, out.splitlines()[-1] if out else "rc=%s" % r.returncode))
print("milestones: %d/5 checkpoints OK" % ok)
sys.exit(0 if ok == 5 else 1)
