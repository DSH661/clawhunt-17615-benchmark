# Generated for EMR benchmark #17615 (R2 append-only audit log).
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
                ("visit_id", models.BigIntegerField(blank=True, null=True)),
                ("details", models.JSONField(default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "indexes": [
                    models.Index(fields=["module", "action"], name="audit_module_action_idx"),
                    models.Index(fields=["entity", "entity_id"], name="audit_entity_idx"),
                    models.Index(fields=["visit_id"], name="audit_visit_idx"),
                ],
            },
        ),
        migrations.RunSQL(
            sql="CREATE OR REPLACE FUNCTION audit_auditlog_append_only() RETURNS trigger AS $$ BEGIN RAISE EXCEPTION USING MESSAGE = 'audit_auditlog is append-only: ' || TG_OP || ' is not allowed'; END; $$ LANGUAGE plpgsql;",
            reverse_sql="DROP FUNCTION IF EXISTS audit_auditlog_append_only();",
        ),
        migrations.RunSQL(
            sql="CREATE TRIGGER audit_auditlog_no_update_delete BEFORE UPDATE OR DELETE ON audit_auditlog FOR EACH ROW EXECUTE FUNCTION audit_auditlog_append_only();",
            reverse_sql="DROP TRIGGER IF EXISTS audit_auditlog_no_update_delete ON audit_auditlog;",
        ),
    ]
