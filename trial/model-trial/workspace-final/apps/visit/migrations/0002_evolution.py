# R1: link Visit to Appointment and add status/closed_at (legacy rows become closed).
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("visit", "0001_initial"),
        ("booking", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="visit",
            name="appointment",
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="visit", to="booking.appointment"),
        ),
        migrations.AddField(
            model_name="visit",
            name="closed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="visit",
            name="status",
            field=models.CharField(default="closed", max_length=16),
        ),
    ]
