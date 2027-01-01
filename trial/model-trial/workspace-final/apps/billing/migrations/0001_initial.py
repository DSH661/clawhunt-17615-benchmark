# Generated for EMR benchmark #17615 (R2 charges).
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("visit", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Charge",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("patient_id", models.BigIntegerField()),
                ("module", models.CharField(max_length=16)),
                ("source_id", models.BigIntegerField()),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("visit", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="charges", to="visit.visit")),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("module", "source_id"), name="uniq_charge_module_source"),
                    models.CheckConstraint(condition=models.Q(("amount__gte", 0)), name="charge_amount_non_negative"),
                ],
            },
        ),
    ]
