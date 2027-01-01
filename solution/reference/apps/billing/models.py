# -*- coding: utf-8 -*-
from django.db import models


class Charge(models.Model):
    """Server-derived billing line (#17615).

    One row per billable source event; (module, source_id) is unique so signing,
    resulting or checking in twice can never double-charge."""
    visit = models.ForeignKey("visit.Visit", on_delete=models.CASCADE, related_name="charges")
    patient_id = models.BigIntegerField()
    module = models.CharField(max_length=16)
    source_id = models.BigIntegerField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["module", "source_id"], name="billing_charge_unique_source"),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="billing_charge_amount_nonneg"),
        ]
        indexes = [
            models.Index(fields=["visit", "id"], name="billing_visit_idx"),
        ]
