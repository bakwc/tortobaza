import django.db.models.deletion
from django.db import migrations, models

from crm.clients import backfill_clients


def backfill(apps, schema_editor):
    backfill_clients()


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0094_restore_matched_transfer_kinds"),
    ]

    operations = [
        migrations.CreateModel(
            name="Client",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(blank=True, default="", max_length=200, verbose_name="Name")),
                ("nickname", models.CharField(blank=True, default="", max_length=100, verbose_name="Nickname")),
                ("names", models.JSONField(default=list, verbose_name="Names")),
                ("nicknames", models.JSONField(default=list, verbose_name="Nicknames")),
                ("phones", models.JSONField(default=list, verbose_name="Phones")),
                ("notes", models.TextField(blank=True, default="", verbose_name="Notes")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Created at")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Updated at")),
            ],
            options={
                "verbose_name": "Client",
                "verbose_name_plural": "Clients",
                "ordering": ["id"],
            },
        ),
        migrations.AddField(
            model_name="crmorder",
            name="client",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="orders",
                to="crm.client",
                verbose_name="Client",
            ),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
