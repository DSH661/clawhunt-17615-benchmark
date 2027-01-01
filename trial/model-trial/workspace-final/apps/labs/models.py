# -*- coding: utf-8 -*-
from django.db import models


class TestCatalog(models.Model):
    code = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=64)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    ref_low = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True)
    ref_high = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True)
    unit = models.CharField(max_length=16, blank=True, default="")


class LabOrder(models.Model):
    visit = models.ForeignKey("visit.Visit", on_delete=models.CASCADE, related_name="lab_orders")
    patient = models.ForeignKey("core.Patient", on_delete=models.CASCADE, related_name="lab_orders")
    test_code = models.CharField(max_length=16)
    test_name = models.CharField(max_length=64)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    unit = models.CharField(max_length=16, blank=True, default="")
    ref_low = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True)
    ref_high = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=16, default="ordered")
    ordered_at = models.DateTimeField()
    resulted_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["visit", "status"], name="labs_order_visit_idx")]
        constraints = [
            models.UniqueConstraint(fields=["visit", "test_code"], condition=models.Q(status="ordered"),
                                    name="uniq_ordered_lab_order"),
        ]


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
    order = models.OneToOneField("labs.LabOrder", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="result")
