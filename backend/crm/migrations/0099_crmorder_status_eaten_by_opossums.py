from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0098_crmorderevent_source_courier"),
    ]

    operations = [
        migrations.AlterField(
            model_name="crmorder",
            name="status",
            field=models.CharField(
                choices=[
                    ("unconfirmed", "Unconfirmed"),
                    ("new", "New"),
                    ("in_work", "In work"),
                    ("ready", "Ready"),
                    ("client_approved", "Client approved"),
                    ("in_delivery", "In delivery"),
                    ("delivered", "Delivered"),
                    ("eaten_by_opossums", "Eaten by opossums"),
                ],
                default="new",
                max_length=30,
                verbose_name="Status",
            ),
        ),
        migrations.AddField(
            model_name="crmorder",
            name="ready_photos_caption_key",
            field=models.CharField(
                blank=True,
                default="",
                max_length=16,
                verbose_name="Ready photos caption key",
            ),
        ),
    ]
