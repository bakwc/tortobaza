from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0104_wolt_menu"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmorderreview",
            name="telegram_message_id",
            field=models.BigIntegerField(
                blank=True,
                null=True,
                verbose_name="Telegram message id",
            ),
        ),
    ]
