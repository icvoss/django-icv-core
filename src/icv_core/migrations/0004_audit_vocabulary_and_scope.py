# #11: extensible audit vocabulary and an optional scope key.
#
# action and event_type widen (30 -> 100, 20 -> 50) so package-namespaced
# values fit, and take their choices from the vocabulary registry callables
# (choices emit no SQL). scope_ref is a new blank-default column, so existing
# rows read as unscoped.

from django.db import migrations, models

import icv_core.audit.vocabulary


class Migration(migrations.Migration):
    dependencies = [
        ("icv_core", "0003_alter_adminactivitylog_id_alter_auditentry_id_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="auditentry",
            name="scope_ref",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Opaque reference to the tenant or site the event belongs to (for example a site's primary key). Blank for unscoped events. Set by log_event(scope_ref=...) or ICV_CORE_AUDIT_SCOPE_RESOLVER; icv-core never interprets it.",
                max_length=255,
                verbose_name="scope",
            ),
        ),
        migrations.AlterField(
            model_name="auditentry",
            name="action",
            field=models.CharField(
                choices=icv_core.audit.vocabulary.action_choices,
                db_index=True,
                max_length=100,
                verbose_name="action",
            ),
        ),
        migrations.AlterField(
            model_name="auditentry",
            name="event_type",
            field=models.CharField(
                choices=icv_core.audit.vocabulary.event_type_choices,
                db_index=True,
                max_length=50,
                verbose_name="event type",
            ),
        ),
        migrations.AddIndex(
            model_name="auditentry",
            index=models.Index(fields=["scope_ref", "created_at"], name="icv_core_audit_scope_idx"),
        ),
    ]
