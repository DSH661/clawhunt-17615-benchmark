# -*- coding: utf-8 -*-
from django.db import models


class Charge(models.Model):
    visit = models.ForeignKey("visit.Visit", on_delete=models.CASCADE, related_name="charges")
    patient_id = models.BigIntegerField()
    module = models.CharField(max_length=16)
    source_id = models.BigIntegerField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["module", "source_id"], name="uniq_charge_module_source"),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="charge_amount_non_negative"),
        ]
