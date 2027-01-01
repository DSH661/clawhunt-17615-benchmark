# -*- coding: utf-8 -*-
"""Shared helpers for milestone checkpoint scripts (#17615)."""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(os.path.dirname(HERE))


def path(*parts):
    return os.path.join(PKG, *parts)


def read(rel):
    p = path(*rel.split("/"))
    return open(p, encoding="utf-8").read() if os.path.isfile(p) else ""


def exists(rel):
    return os.path.exists(path(*rel.split("/")))


def load_json(rel):
    return json.loads(read(rel))


def sha256(rel):
    h = hashlib.sha256()
    with open(path(*rel.split("/")), "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def require(cond, msg):
    if not cond:
        raise AssertionError(msg)


def report_ok_ids(rel):
    rep = load_json(rel)
    return set(c["id"] for c in rep.get("checks", []) if c.get("ok")), set(c["id"] for c in rep.get("checks", []) if not c.get("ok")), rep


def finish(mid):
    print("checkpoint %s: OK" % mid)
    return 0
