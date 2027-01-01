# -*- coding: utf-8 -*-
from django.db import models


class Appointment(models.Model):
    STATUS_BOOKED = "booked"
    STATUS_CHECKED_IN = "checked_in"
    STATUS_CANCELLED = "cancelled"
    STATUSES = (STATUS_BOOKED, STATUS_CHECKED_IN, STATUS_CANCELLED)

    patient = models.ForeignKey("core.Patient", on_delete=models.CASCADE, related_name="appointments")
    scheduled_date = models.DateField()
    department = models.CharField(max_length=32)
    doctor = models.CharField(max_length=32)
    status = models.CharField(max_length=10, default=STATUS_BOOKED)
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["status", "scheduled_date"], name="booking_status_dt_idx"),
        ]
