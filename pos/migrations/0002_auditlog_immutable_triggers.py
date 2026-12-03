from django.db import migrations

CREATE = [
    "CREATE TRIGGER IF NOT EXISTS auditlog_no_update BEFORE UPDATE ON pos_auditlog "
    "BEGIN SELECT RAISE(ABORT, 'AuditLog is immutable'); END;",
    "CREATE TRIGGER IF NOT EXISTS auditlog_no_delete BEFORE DELETE ON pos_auditlog "
    "BEGIN SELECT RAISE(ABORT, 'AuditLog is immutable'); END;",
]
DROP = ["DROP TRIGGER IF EXISTS auditlog_no_update;", "DROP TRIGGER IF EXISTS auditlog_no_delete;"]


def forwards(apps, schema_editor):
    if schema_editor.connection.vendor == "sqlite":
        for sql in CREATE:
            schema_editor.execute(sql)


def backwards(apps, schema_editor):
    if schema_editor.connection.vendor == "sqlite":
        for sql in DROP:
            schema_editor.execute(sql)


class Migration(migrations.Migration):
    dependencies = [("pos", "0001_initial")]
    operations = [migrations.RunPython(forwards, backwards)]
