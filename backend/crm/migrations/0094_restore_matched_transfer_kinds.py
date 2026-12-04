from django.db import migrations


def restore_matched_transfer_kinds(apps, schema_editor):
    FinancialTransaction = apps.get_model("crm", "FinancialTransaction")
    FinancialTransaction.objects.filter(
        matched_transaction__isnull=False,
    ).exclude(kind="transfer").update(kind="transfer", expense_type="")


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0093_financialaccount_opening_balance"),
    ]

    operations = [
        migrations.RunPython(
            restore_matched_transfer_kinds,
            migrations.RunPython.noop,
        ),
    ]
