from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0101_crmordersms"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmorder",
            name="is_problem",
            field=models.BooleanField(default=False, verbose_name="Problem order"),
        ),
        migrations.AddField(
            model_name="crmordersms",
            name="review_requested",
            field=models.BooleanField(default=False),
        ),
        migrations.AddConstraint(
            model_name="crmordersms",
            constraint=models.UniqueConstraint(
                condition=models.Q(("review_requested", True)),
                fields=("order",),
                name="uniq_crm_order_sms_review_requested",
            ),
        ),
    ]
