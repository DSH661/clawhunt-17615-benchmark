# -*- coding: utf-8 -*-
"""R1/R3 evolution fields on visit:
- appointment: one-to-one check-in linkage with the booking module (NULL for legacy v1 rows)
- status / closed_at: visit lifecycle (legacy rows backfill to 'closed' via the default)"""

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("booking", "0001_initial"),
        ("visit", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="visit",
            name="appointment",
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="visit",
                to="booking.appointment",
            ),
        ),
        migrations.AddField(
            model_name="visit",
            name="status",
            field=models.CharField(default="closed", max_length=8),
        ),
        migrations.AddField(
            model_name="visit",
            name="closed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
