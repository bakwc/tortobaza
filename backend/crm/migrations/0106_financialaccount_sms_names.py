from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0105_crmorderreview_telegram_message_id"),
    ]

    operations = [
        migrations.AddField(
            model_name="financialaccount",
            name="sms_names",
            field=models.CharField(blank=True, default="", max_length=255, verbose_name="SMS names"),
        ),
    ]
