# -*- coding: utf-8 -*-
"""AuditLog + append-only DB trigger (#17615).

The trigger makes UPDATE/DELETE on audit_auditlog fail at the database level:
the trail can only grow.  TRUNCATE is not blocked so maintenance seeding works."""
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="AuditLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("module", models.CharField(max_length=32)),
                ("action", models.CharField(max_length=32)),
                ("entity", models.CharField(max_length=32)),
                ("entity_id", models.BigIntegerField()),
                ("visit_id", models.BigIntegerField(blank=True, db_index=True, null=True)),
                ("details", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "ordering": ["-id"],
                "indexes": [
                    models.Index(fields=["module", "created_at"], name="audit_module_ts_idx"),
                    models.Index(fields=["entity", "entity_id"], name="audit_entity_idx"),
                ],
            },
        ),
        migrations.RunSQL(
            sql=[
                "CREATE OR REPLACE FUNCTION audit_auditlog_forbid_mutation() RETURNS trigger AS $$ "
                "BEGIN RAISE EXCEPTION 'audit_auditlog is append-only (% refused)', TG_OP; END; "
                "$$ LANGUAGE plpgsql;",
                "CREATE TRIGGER audit_auditlog_append_only BEFORE UPDATE OR DELETE ON audit_auditlog "
                "FOR EACH ROW EXECUTE FUNCTION audit_auditlog_forbid_mutation();",
            ],
            reverse_sql=[
                "DROP TRIGGER IF EXISTS audit_auditlog_append_only ON audit_auditlog;",
                "DROP FUNCTION IF EXISTS audit_auditlog_forbid_mutation();",
            ],
        ),
    ]
