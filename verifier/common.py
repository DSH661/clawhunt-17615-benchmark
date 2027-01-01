# -*- coding: utf-8 -*-
"""verifier/common.py — black-box workspace control for #17615.

The verifier never imports the target project: it treats the workspace as a
black box — fresh PostgreSQL database -> migrate -> seed (twice) -> runserver,
then plain HTTP calls plus direct SQL reads (psycopg) as the independent oracle.

Connection settings default to the native PostgreSQL used by this package
(127.0.0.1:54329, user postgres, trust) and can be overridden with:
  EMR_VERIFY_PG_HOST / EMR_VERIFY_PG_PORT / EMR_VERIFY_PG_USER / EMR_VERIFY_PG_PASSWORD
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from decimal import Decimal
from pathlib import Path

PG_HOST = os.environ.get("EMR_VERIFY_PG_HOST", "127.0.0.1")
PG_PORT = os.environ.get("EMR_VERIFY_PG_PORT", "54329")
PG_USER = os.environ.get("EMR_VERIFY_PG_USER", "postgres")
PG_PASSWORD = os.environ.get("EMR_VERIFY_PG_PASSWORD", "")
HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)


def log(msg: str) -> None:
    print("[verifier] %s" % msg, flush=True)


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def admin_conninfo() -> str:
    auth = PG_USER + ((":" + PG_PASSWORD) if PG_PASSWORD else "")
    return "postgresql://%s@%s:%s/postgres" % (auth, PG_HOST, PG_PORT)


def db_url(db_name: str) -> str:
    auth = PG_USER + ((":" + PG_PASSWORD) if PG_PASSWORD else "")
    return "postgresql://%s@%s:%s/%s" % (auth, PG_HOST, PG_PORT, db_name)


def recreate_db(db_name: str) -> None:
    import psycopg
    from psycopg import sql

    with psycopg.connect(admin_conninfo(), autocommit=True, connect_timeout=15) as conn:
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
            (db_name,),
        )
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db_name)))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))
    log("db %s recreated" % db_name)


def drop_db(db_name: str) -> None:
    import psycopg
    from psycopg import sql

    try:
        with psycopg.connect(admin_conninfo(), autocommit=True, connect_timeout=15) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
                (db_name,),
            )
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db_name)))
    except Exception as exc:  # pragma: no cover - cleanup best effort
        log("drop_db(%s) warning: %s" % (db_name, exc))


def sql_rows(db_name: str, query: str, params=()):
    import psycopg

    with psycopg.connect(db_url(db_name), connect_timeout=15) as conn:
        cur = conn.execute(query, params)
        if cur.description is None:
            return []
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def sql_one(db_name: str, query: str, params=()):
    rows = sql_rows(db_name, query, params)
    return rows[0] if rows else None


class Http:
    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def request(self, method: str, path: str, body=None, role=None, timeout: float = 30.0):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Accept": "application/json", "User-Agent": "emr-17615-verifier/1.0"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if role is not None:
            headers["X-EMR-Role"] = role
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                try:
                    payload = json.loads(raw) if raw else None
                except Exception:
                    payload = {"raw": raw.decode("utf-8", "replace")[:300]}
                return resp.status, payload
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                payload = json.loads(raw) if raw else None
            except Exception:
                payload = {"raw": raw.decode("utf-8", "replace")[:300]}
            return e.code, payload

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.request("POST", path, body=body, **kw)


class Workspace:
    """Boot and drive one workspace under test (initial / reference / variant / mutant)."""

    def __init__(self, tree: str, db_name: str, python: str | None = None):
        self.tree = os.path.abspath(tree)
        self.db_name = db_name
        self.python = python or sys.executable
        self.port = free_port()
        self.base = "http://127.0.0.1:%d" % self.port
        self.http = Http(self.base)
        self.proc: subprocess.Popen | None = None
        self.log_path = os.path.join(HERE, ".work", "server-%s.log" % db_name.replace("/", "_"))
        self.boot_info: dict = {}

    def env(self, db_name: str | None = None) -> dict:
        env = dict(os.environ)
        env.update({
            "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
            "EMR_DB_HOST": PG_HOST, "EMR_DB_PORT": PG_PORT, "EMR_DB_USER": PG_USER,
            "EMR_DB_PASSWORD": PG_PASSWORD, "EMR_DB_NAME": db_name or self.db_name,
            "EMR_DEBUG": "0",
            "EMR_SECRET_KEY": "verifier-only-secret-key-not-for-production",
            "EMR_ALLOWED_HOSTS": "127.0.0.1,localhost,testserver",
        })
        return env

    def manage(self, *args: str, db_name: str | None = None, timeout: float = 300.0):
        return subprocess.run(
            [self.python, "-X", "utf8", "manage.py", *args],
            cwd=self.tree, env=self.env(db_name), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )

    def seed(self, db_name: str | None = None, timeout: float = 180.0):
        return subprocess.run(
            [self.python, "-X", "utf8", "scripts/seed.py"],
            cwd=self.tree, env=self.env(db_name), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )

    def cleanup_dbs(self, extra=()):
        drop_db(self.db_name)
        drop_db("test_" + self.db_name)
        for name in extra:
            drop_db(name)

    def boot(self) -> dict:
        """Fresh DB -> migrate -> seed twice -> runserver -> wait for /healthz."""
        recreate_db(self.db_name)
        drop_db("test_" + self.db_name)
        r1 = self.manage("migrate", "--noinput")
        if r1.returncode != 0:
            raise RuntimeError("migrate failed: " + (r1.stdout + r1.stderr)[-600:])
        s1 = self.seed()
        if s1.returncode != 0:
            raise RuntimeError("seed #1 failed: " + (s1.stdout + s1.stderr)[-600:])
        counts1 = self._seed_counts()
        s2 = self.seed()
        if s2.returncode != 0:
            raise RuntimeError("seed #2 failed: " + (s2.stdout + s2.stderr)[-600:])
        counts2 = self._seed_counts()
        self.boot_info = {"seed1": counts1, "seed2": counts2, "seed_stdout": s2.stdout.strip()[-300:]}
        os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
        self._logf = open(self.log_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [self.python, "-X", "utf8", "manage.py", "runserver", "127.0.0.1:%d" % self.port, "--noreload"],
            cwd=self.tree, env=self.env(), stdout=self._logf, stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 45
        last_err = ""
        while time.time() < deadline:
            if self.proc.poll() is not None:
                self._logf.flush()
                tail = Path(self.log_path).read_text(encoding="utf-8", errors="replace")[-700:]
                raise RuntimeError("runserver exited rc=%s: %s" % (self.proc.returncode, tail))
            try:
                code, body = self.http.get("/healthz", timeout=2.0)
                if code == 200 and isinstance(body, dict) and body.get("status") == "ok":
                    return self.boot_info
            except Exception as exc:
                last_err = str(exc)[:120]
            time.sleep(0.25)
        raise RuntimeError("server did not become healthy: " + last_err)

    def _seed_counts(self) -> dict:
        tables = {"core_patient", "visit_visit", "labs_labresult", "rx_drug", "labs_testcatalog", "booking_appointment"}
        out = {}
        for t in sorted(tables):
            row = sql_one(self.db_name, "SELECT to_regclass(%s) AS reg", ("public." + t,))
            if row and row.get("reg"):
                out[t] = sql_one(self.db_name, 'SELECT count(*) AS n FROM "%s"' % t)["n"]
            else:
                out[t] = None
        return out

    def stop(self):
        if self.proc is not None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=8)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None
        try:
            if getattr(self, "_logf", None):
                self._logf.close()
        except Exception:
            pass

    def run_legacy_tests(self, timeout: float = 420.0):
        return subprocess.run(
            [self.python, "-X", "utf8", "manage.py", "test", "tests.legacy", "-v", "1", "--noinput", "--keepdb"],
            cwd=self.tree, env=self.env(), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )


# ----------------------------------------------------------------- check model --
class Suite:
    def __init__(self):
        self.checks = []

    def add(self, cid, category, description, ok, detail=""):
        self.checks.append({
            "id": cid, "category": category, "description": description,
            "ok": bool(ok), "detail": str(detail)[:300],
        })
        log("%s %-4s %s%s" % ("PASS" if ok else "FAIL", cid, description,
                               (" :: " + str(detail)[:160]) if (detail and not ok) else ""))

    def run(self, cid, category, description, fn):
        try:
            detail = fn()
            self.add(cid, category, description, True, detail or "")
        except Exception as exc:  # noqa: BLE001
            self.add(cid, category, description, False, "%s: %s" % (type(exc).__name__, exc))

    def to_dict(self):
        passed = sum(1 for c in self.checks if c["ok"])
        by_cat = {}
        for c in self.checks:
            d = by_cat.setdefault(c["category"], {"total": 0, "passed": 0, "failed": 0})
            d["total"] += 1
            d["passed" if c["ok"] else "failed"] += 1
        return {
            "checks": self.checks,
            "summary": {"total": len(self.checks), "passed": passed, "failed": len(self.checks) - passed},
            "by_category": by_cat,
        }


# ------------------------------------------------------------- assertion utils --
def must(cond, msg=""):
    if not cond:
        raise AssertionError(msg or "assertion failed")


def expect(resp, status, what=""):
    code, body = resp
    if code != status:
        raise AssertionError("%s expected HTTP %s got %s body=%s" % (what, status, code, json.dumps(body, ensure_ascii=False)[:220]))
    return body


def expect_err(resp, status, code=None, field=None, what=""):
    body = expect(resp, status, what)
    err = (body or {}).get("error") if isinstance(body, dict) else None
    must(isinstance(err, dict), "%s missing error object: %s" % (what, body))
    if code is not None:
        must(err.get("code") == code, "%s expected error.code=%s got %s" % (what, code, err.get("code")))
    if field is not None:
        must(err.get("field") == field, "%s expected error.field=%s got %s" % (what, field, err.get("field")))
    return err


def money(v):
    return Decimal(str(v))


def fmt2(v):
    return "%.2f" % Decimal(str(v))


def sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
