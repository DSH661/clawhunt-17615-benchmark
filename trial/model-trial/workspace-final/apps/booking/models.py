# -*- coding: utf-8 -*-
from django.db import models


class Appointment(models.Model):
    patient = models.ForeignKey("core.Patient", on_delete=models.CASCADE, related_name="appointments")
    scheduled_date = models.DateField()
    department = models.CharField(max_length=32)
    doctor = models.CharField(max_length=32)
    status = models.CharField(max_length=16, default="booked")
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["-scheduled_date", "-id"], name="booking_sched_idx"),
            models.Index(fields=["patient", "-scheduled_date"], name="booking_patient_idx"),
        ]
