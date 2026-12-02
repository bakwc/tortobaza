from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("menu", "0028_alter_techcard_name"),
    ]

    operations = [
        migrations.AddField(
            model_name="ingredient",
            name="in_inventory_blank",
            field=models.BooleanField(default=True, verbose_name="In inventory blank"),
        ),
    ]
