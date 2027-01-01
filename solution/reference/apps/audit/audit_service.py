# -*- coding: utf-8 -*-
"""Single write path for the append-only audit trail (#17615)."""
import json

from .models import AuditLog


def record(module, action, entity, entity_id, details=None, visit_id=None):
    """Append one audit row inside the caller's transaction (never mutates old rows)."""
    safe = json.loads(json.dumps(details or {}, ensure_ascii=False, default=str))
    return AuditLog.objects.create(
        module=module,
        action=action,
        entity=entity,
        entity_id=int(entity_id),
        visit_id=int(visit_id) if visit_id is not None else None,
        details=safe,
    )
