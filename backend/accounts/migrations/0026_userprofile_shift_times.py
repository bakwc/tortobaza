from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0025_clients_section"),
    ]

    operations = [
        migrations.AddField(
            model_name="userprofile",
            name="shift_start_time",
            field=models.TimeField(blank=True, null=True, verbose_name="Shift start time"),
        ),
        migrations.AddField(
            model_name="userprofile",
            name="earliest_arrival_time",
            field=models.TimeField(blank=True, null=True, verbose_name="Earliest possible arrival"),
        ),
    ]
