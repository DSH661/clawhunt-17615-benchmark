# -*- coding: utf-8 -*-
"""R2 billing charges (#17615): one charge per (module, source_id), non-negative amounts."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("visit", "0002_evolution_r1"),
    ]

    operations = [
        migrations.CreateModel(
            name="Charge",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("patient_id", models.BigIntegerField()),
                ("module", models.CharField(max_length=16)),
                ("source_id", models.BigIntegerField()),
                ("amount", models.DecimalField(decimal_places=2, max_digits=10)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("visit", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="charges", to="visit.visit")),
            ],
            options={
                "ordering": ["id"],
                "indexes": [models.Index(fields=["visit", "id"], name="billing_visit_idx")],
                "constraints": [
                    models.UniqueConstraint(fields=("module", "source_id"), name="billing_charge_unique_source"),
                    models.CheckConstraint(condition=models.Q(("amount__gte", 0)), name="billing_charge_amount_nonneg"),
                ],
            },
        ),
    ]
