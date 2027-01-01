# R3: test catalogue, lab orders (snapshot + partial unique index) and LabResult.order link.
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_initial"),
        ("visit", "0001_initial"),
        ("labs", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="TestCatalog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=16, unique=True)),
                ("name", models.CharField(max_length=64)),
                ("unit_price", models.DecimalField(decimal_places=2, max_digits=10)),
                ("ref_low", models.DecimalField(blank=True, decimal_places=2, max_digits=9, null=True)),
                ("ref_high", models.DecimalField(blank=True, decimal_places=2, max_digits=9, null=True)),
                ("unit", models.CharField(blank=True, default="", max_length=16)),
            ],
        ),
        migrations.CreateModel(
            name="LabOrder",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("test_code", models.CharField(max_length=16)),
                ("test_name", models.CharField(max_length=64)),
                ("unit_price", models.DecimalField(decimal_places=2, max_digits=10)),
                ("unit", models.CharField(blank=True, default="", max_length=16)),
                ("ref_low", models.DecimalField(blank=True, decimal_places=2, max_digits=9, null=True)),
                ("ref_high", models.DecimalField(blank=True, decimal_places=2, max_digits=9, null=True)),
                ("status", models.CharField(default="ordered", max_length=16)),
                ("ordered_at", models.DateTimeField()),
                ("resulted_at", models.DateTimeField(blank=True, null=True)),
                ("cancelled_at", models.DateTimeField(blank=True, null=True)),
                ("patient", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lab_orders", to="core.patient")),
                ("visit", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lab_orders", to="visit.visit")),
            ],
        ),
        migrations.AddField(
            model_name="labresult",
            name="order",
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="result", to="labs.laborder"),
        ),
        migrations.AddIndex(
            model_name="laborder",
            index=models.Index(fields=["visit", "status"], name="labs_order_visit_idx"),
        ),
        migrations.AddConstraint(
            model_name="laborder",
            constraint=models.UniqueConstraint(condition=models.Q(("status", "ordered")), fields=("visit", "test_code"), name="uniq_ordered_lab_order"),
        ),
    ]
