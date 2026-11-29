from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0024_option_tech_card_affects_production"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="weight_kg",
            field=models.DecimalField(
                blank=True,
                decimal_places=3,
                max_digits=6,
                null=True,
                verbose_name="Weight, kg",
            ),
        ),
    ]
