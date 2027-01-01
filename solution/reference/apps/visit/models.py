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
    # R1: check-in linkage to the booking module (one appointment may be checked in once).
    appointment = models.OneToOneField(
        "booking.Appointment", null=True, blank=True, on_delete=models.SET_NULL, related_name="visit"
    )
    # R3: lifecycle. Legacy v1 visits (and new direct entries) are closed by default;
    # check-in visits start open and must be finalized.
    status = models.CharField(max_length=8, default="closed")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["visit_date", "id"], name="visit_visit_date_idx"),
        ]
