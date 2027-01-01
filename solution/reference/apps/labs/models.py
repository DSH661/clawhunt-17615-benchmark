# -*- coding: utf-8 -*-
from django.db import models


class LabResult(models.Model):
    visit = models.ForeignKey("visit.Visit", on_delete=models.CASCADE, related_name="labs")
    patient = models.ForeignKey("core.Patient", on_delete=models.CASCADE, related_name="lab_results")
    test_code = models.CharField(max_length=16)
    test_name = models.CharField(max_length=64)
    value_num = models.DecimalField(max_digits=9, decimal_places=2)
    unit = models.CharField(max_length=16, blank=True, default="")
    ref_low = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True)
    ref_high = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True)
    flag = models.CharField(max_length=1)
    result_at = models.DateTimeField()
    # R3: a result entered against a lab order is linked back to it (legacy direct results keep NULL).
    order = models.OneToOneField(
        "labs.LabOrder", null=True, blank=True, on_delete=models.SET_NULL, related_name="result"
    )

    class Meta:
        indexes = [
            models.Index(fields=["result_at", "id"], name="labs_result_at_idx"),
        ]


class TestCatalog(models.Model):
    """R3 lab test catalog: the single server-side source of price and reference range."""

    code = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=64)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    ref_low = models.DecimalField(max_digits=9, decimal_places=2)
    ref_high = models.DecimalField(max_digits=9, decimal_places=2)
    unit = models.CharField(max_length=16, blank=True, default="")

    class Meta:
        ordering = ["code"]


class LabOrder(models.Model):
    STATUS_ORDERED = "ordered"
    STATUS_RESULTED = "resulted"
    STATUS_CANCELLED = "cancelled"
    STATUSES = (STATUS_ORDERED, STATUS_RESULTED, STATUS_CANCELLED)

    visit = models.ForeignKey("visit.Visit", on_delete=models.CASCADE, related_name="lab_orders")
    patient = models.ForeignKey("core.Patient", on_delete=models.CASCADE, related_name="lab_orders")
    test_code = models.CharField(max_length=16)
    test_name = models.CharField(max_length=64)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    unit = models.CharField(max_length=16, blank=True, default="")
    ref_low = models.DecimalField(max_digits=9, decimal_places=2)
    ref_high = models.DecimalField(max_digits=9, decimal_places=2)
    status = models.CharField(max_length=10, default=STATUS_ORDERED)
    ordered_at = models.DateTimeField(auto_now_add=True)
    resulted_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["visit", "test_code"], condition=models.Q(status="ordered"),
                                    name="labs_order_pending_uniq"),
        ]
        indexes = [
            models.Index(fields=["visit", "id"], name="labs_order_visit_idx"),
        ]
