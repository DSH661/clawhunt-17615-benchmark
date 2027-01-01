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
