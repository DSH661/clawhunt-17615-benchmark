# -*- coding: utf-8 -*-
from django.db import models


class Visit(models.Model):
    patient = models.ForeignKey("core.Patient", on_delete=models.CASCADE, related_name="visits")
    visit_date = models.DateField()
    department = models.CharField(max_length=32)
    doctor = models.CharField(max_length=32)
    diagnosis_code = models.CharField(max_length=16, blank=True, default="")
    note = models.TextField(blank=True, default="")
    legacy_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    appointment = models.OneToOneField("booking.Appointment", null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name="visit")
    status = models.CharField(max_length=16, default="closed")
    closed_at = models.DateTimeField(null=True, blank=True)
