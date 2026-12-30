from django.db import migrations

SMS_NAMES_BY_IBAN = {
    "GE94BG0000000612361573GEL": "SWEET CHILL",
    "GE14BG0000000537815409GEL": "Sweet Chill",
}


def fill_sms_names(apps, schema_editor):
    FinancialAccount = apps.get_model("crm", "FinancialAccount")
    db = schema_editor.connection.alias
    for iban, sms_names in SMS_NAMES_BY_IBAN.items():
        FinancialAccount.objects.using(db).filter(iban=iban).update(sms_names=sms_names)


def clear_sms_names(apps, schema_editor):
    FinancialAccount = apps.get_model("crm", "FinancialAccount")
    db = schema_editor.connection.alias
    FinancialAccount.objects.using(db).filter(iban__in=SMS_NAMES_BY_IBAN).update(sms_names="")


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0106_financialaccount_sms_names"),
    ]

    operations = [
        migrations.RunPython(fill_sms_names, clear_sms_names),
    ]
