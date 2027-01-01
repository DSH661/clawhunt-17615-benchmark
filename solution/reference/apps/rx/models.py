# -*- coding: utf-8 -*-
from django.db import models


class Drug(models.Model):
    code = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=64)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    stock = models.IntegerField()


class Prescription(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_SIGNED = "signed"
    STATUS_DISPENSED = "dispensed"
    STATUSES = (STATUS_DRAFT, STATUS_SIGNED, STATUS_DISPENSED)

    visit = models.ForeignKey("visit.Visit", on_delete=models.CASCADE, related_name="prescriptions")
    status = models.CharField(max_length=12, default=STATUS_DRAFT)
    signed_at = models.DateTimeField(null=True, blank=True)
    dispensed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class PrescriptionItem(models.Model):
    prescription = models.ForeignKey("rx.Prescription", on_delete=models.CASCADE, related_name="items")
    drug = models.ForeignKey("rx.Drug", on_delete=models.CASCADE, related_name="rx_items")
    quantity = models.IntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["prescription", "drug"], name="rx_item_unique_drug"),
        ]
