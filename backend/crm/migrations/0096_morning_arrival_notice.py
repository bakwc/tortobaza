from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0095_client"),
    ]

    operations = [
        migrations.CreateModel(
            name="MorningArrivalNotice",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("work_date", models.DateField(unique=True, verbose_name="Work date")),
                ("sent_at", models.DateTimeField(auto_now_add=True, verbose_name="Sent at")),
            ],
            options={
                "verbose_name": "Morning arrival notice",
                "verbose_name_plural": "Morning arrival notices",
            },
        ),
    ]
