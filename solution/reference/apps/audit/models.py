# -*- coding: utf-8 -*-
from django.db import models


class AuditLog(models.Model):
    """Append-only audit trail (UPDATE/DELETE are refused by a DB trigger)."""

    module = models.CharField(max_length=32)
    action = models.CharField(max_length=32)
    entity = models.CharField(max_length=32)
    entity_id = models.BigIntegerField()
    visit_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["module", "created_at"], name="audit_module_ts_idx"),
            models.Index(fields=["entity", "entity_id"], name="audit_entity_idx"),
        ]
