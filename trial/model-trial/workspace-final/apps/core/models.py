# -*- coding: utf-8 -*-
from django.db import models


class Patient(models.Model):
    mrn = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=64)
    gender = models.CharField(max_length=1)
    birth_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
