# -*- coding: utf-8 -*-
"""ALT audit writer: INSERT ... RETURNING through a raw cursor on the caller's connection."""
import json

from django.db import connection


class _AuditRow:
    def __init__(self, pk):
        self.id = pk


def record(module, action, entity, entity_id, details=None, visit_id=None):
    payload = json.dumps(details if details is not None else {}, ensure_ascii=False, default=str)
    with connection.cursor() as cur:
        cur.execute(
            "INSERT INTO audit_auditlog (module, action, entity, entity_id, visit_id, details, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s::jsonb, now()) RETURNING id",
            [module, action, entity, int(entity_id), int(visit_id) if visit_id is not None else None, payload],
        )
        pk = cur.fetchone()[0]
    return _AuditRow(pk)
