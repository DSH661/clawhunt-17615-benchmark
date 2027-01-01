# -*- coding: utf-8 -*-
"""R1 pharmacy catalog + prescriptions (#17615)."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("visit", "0002_evolution_r1"),
    ]

    operations = [
        migrations.CreateModel(
            name="Drug",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=16, unique=True)),
                ("name", models.CharField(max_length=64)),
                ("unit_price", models.DecimalField(decimal_places=2, max_digits=10)),
                ("stock", models.IntegerField()),
            ],
        ),
        migrations.CreateModel(
            name="Prescription",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(default="draft", max_length=12)),
                ("signed_at", models.DateTimeField(blank=True, null=True)),
                ("dispensed_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("visit", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="prescriptions", to="visit.visit")),
            ],
        ),
        migrations.CreateModel(
            name="PrescriptionItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("quantity", models.IntegerField()),
                ("unit_price", models.DecimalField(decimal_places=2, default=0, max_digits=10)),
                ("drug", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="rx_items", to="rx.drug")),
                ("prescription", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="items", to="rx.prescription")),
            ],
            options={
                "constraints": [models.UniqueConstraint(fields=("prescription", "drug"), name="rx_item_unique_drug")],
            },
        ),
    ]
