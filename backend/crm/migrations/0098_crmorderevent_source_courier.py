from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0097_crmorder_review_token_crmorderreview"),
    ]

    operations = [
        migrations.AlterField(
            model_name="crmorderevent",
            name="source",
            field=models.CharField(
                choices=[
                    ("crm", "CRM"),
                    ("admin", "Admin"),
                    ("website", "Website"),
                    ("flowwow", "Flowwow"),
                    ("courier", "Courier"),
                ],
                max_length=20,
            ),
        ),
    ]
