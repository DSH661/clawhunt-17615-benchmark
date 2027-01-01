# -*- coding: utf-8 -*-
from django.db import models


class AuditLog(models.Model):
    module = models.CharField(max_length=32)
    action = models.CharField(max_length=32)
    entity = models.CharField(max_length=32)
    entity_id = models.BigIntegerField()
    visit_id = models.BigIntegerField(null=True, blank=True)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["module", "action"], name="audit_module_action_idx"),
            models.Index(fields=["entity", "entity_id"], name="audit_entity_idx"),
            models.Index(fields=["visit_id"], name="audit_visit_idx"),
        ]
