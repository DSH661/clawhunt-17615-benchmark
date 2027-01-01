# Generated for EMR benchmark #17615 (R1 booking).
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Appointment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("scheduled_date", models.DateField()),
                ("department", models.CharField(max_length=32)),
                ("doctor", models.CharField(max_length=32)),
                ("status", models.CharField(default="booked", max_length=16)),
                ("note", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("patient", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="appointments", to="core.patient")),
            ],
            options={
                "indexes": [
                    models.Index(fields=["-scheduled_date", "-id"], name="booking_sched_idx"),
                    models.Index(fields=["patient", "-scheduled_date"], name="booking_patient_idx"),
                ],
            },
        ),
    ]
