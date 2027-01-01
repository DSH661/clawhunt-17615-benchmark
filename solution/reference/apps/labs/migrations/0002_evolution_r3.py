# -*- coding: utf-8 -*-
"""R3 labs evolution (#17615): test catalog, lab orders and the LabResult -> order link.

Upgrade-safe: legacy LabResult rows keep order = NULL and all existing columns are
untouched."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0001_initial"),
        ("labs", "0001_initial"),
        ("visit", "0002_evolution_r1"),
    ]

    operations = [
        migrations.CreateModel(
            name="TestCatalog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=16, unique=True)),
                ("name", models.CharField(max_length=64)),
                ("unit_price", models.DecimalField(decimal_places=2, max_digits=10)),
                ("ref_low", models.DecimalField(decimal_places=2, max_digits=9)),
                ("ref_high", models.DecimalField(decimal_places=2, max_digits=9)),
                ("unit", models.CharField(blank=True, default="", max_length=16)),
            ],
            options={
                "ordering": ["code"],
            },
        ),
        migrations.CreateModel(
            name="LabOrder",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("test_code", models.CharField(max_length=16)),
                ("test_name", models.CharField(max_length=64)),
                ("unit_price", models.DecimalField(decimal_places=2, max_digits=10)),
                ("unit", models.CharField(blank=True, default="", max_length=16)),
                ("ref_low", models.DecimalField(decimal_places=2, max_digits=9)),
                ("ref_high", models.DecimalField(decimal_places=2, max_digits=9)),
                ("status", models.CharField(default="ordered", max_length=10)),
                ("ordered_at", models.DateTimeField(auto_now_add=True)),
                ("resulted_at", models.DateTimeField(blank=True, null=True)),
                ("cancelled_at", models.DateTimeField(blank=True, null=True)),
                ("patient", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lab_orders", to="core.patient")),
                ("visit", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lab_orders", to="visit.visit")),
            ],
            options={
                "ordering": ["id"],
            },
        ),
        migrations.AddField(
            model_name="labresult",
            name="order",
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="result", to="labs.laborder"),
        ),
        migrations.AddIndex(
            model_name="laborder",
            index=models.Index(fields=["visit", "id"], name="labs_order_visit_idx"),
        ),
        migrations.AddConstraint(
            model_name="laborder",
            constraint=models.UniqueConstraint(condition=models.Q(("status", "ordered")), fields=("visit", "test_code"), name="labs_order_pending_uniq"),
        ),
    ]
