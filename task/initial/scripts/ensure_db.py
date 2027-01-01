# -*- coding: utf-8 -*-
"""Create the EMR database if it does not exist (native PostgreSQL path; used by repro scripts)."""
import os

import psycopg

HOST = os.environ.get("EMR_DB_HOST", "127.0.0.1")
PORT = os.environ.get("EMR_DB_PORT", "5432")
USER = os.environ.get("EMR_DB_USER", "postgres")
PASSWORD = os.environ.get("EMR_DB_PASSWORD", "")
NAME = os.environ.get("EMR_DB_NAME", "emr")


def main():
    dsn = "host=%s port=%s user=%s dbname=postgres" % (HOST, PORT, USER)
    if PASSWORD:
        dsn += " password=" + PASSWORD
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", [NAME])
        if cur.fetchone():
            print("database %s already exists" % NAME)
        else:
            cur.execute('CREATE DATABASE "%s"' % NAME)
            print("created database %s" % NAME)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
