from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0029_view_assigned_orders"),
    ]

    operations = [
        migrations.AddField(
            model_name="userprofile",
            name="car_number",
            field=models.CharField(blank=True, default="", max_length=32, verbose_name="Car number"),
        ),
    ]
