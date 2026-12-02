from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0092_remove_crmorderitem_name"),
    ]

    operations = [
        migrations.AddField(
            model_name="financialaccount",
            name="opening_balance",
            field=models.DecimalField(
                decimal_places=2,
                default=0,
                max_digits=12,
                verbose_name="Balance at creation",
            ),
        ),
    ]
