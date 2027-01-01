# Generated for EMR benchmark #17615 (R2 pharmacy).
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("visit", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Drug",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=32, unique=True)),
                ("name", models.CharField(max_length=64)),
                ("unit_price", models.DecimalField(decimal_places=2, max_digits=10)),
                ("stock", models.IntegerField()),
            ],
        ),
        migrations.CreateModel(
            name="Prescription",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(default="draft", max_length=16)),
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
                ("quantity", models.PositiveIntegerField()),
                ("unit_price", models.DecimalField(decimal_places=2, max_digits=10)),
                ("drug", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="prescription_items", to="rx.drug")),
                ("prescription", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="items", to="rx.prescription")),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("prescription", "drug"), name="uniq_rxitem_prescription_drug"),
                ],
            },
        ),
    ]
