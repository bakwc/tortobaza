import secrets
import string

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


ALPHABET = string.ascii_letters + string.digits


def generate_crm_review_token():
    return "".join(secrets.choice(ALPHABET) for _ in range(8))


def fill_review_tokens(apps, schema_editor):
    CrmOrder = apps.get_model("crm", "CrmOrder")
    used = set(
        CrmOrder.objects.exclude(review_token="").values_list("review_token", flat=True)
    )
    for order in CrmOrder.objects.filter(review_token="").iterator():
        token = generate_crm_review_token()
        while token in used:
            token = generate_crm_review_token()
        used.add(token)
        order.review_token = token
        order.save(update_fields=["review_token"])


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0096_morning_arrival_notice"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmorder",
            name="review_token",
            field=models.CharField(default="", max_length=8),
        ),
        migrations.RunPython(fill_review_tokens, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="crmorder",
            name="review_token",
            field=models.CharField(
                db_index=True,
                default=generate_crm_review_token,
                editable=False,
                max_length=8,
                unique=True,
                verbose_name="Review token",
            ),
        ),
        migrations.CreateModel(
            name="CrmOrderReview",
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
                (
                    "rating",
                    models.PositiveSmallIntegerField(
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(5),
                        ],
                        verbose_name="Rating",
                    ),
                ),
                ("text", models.TextField(blank=True, max_length=500, verbose_name="Text")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "order",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="review",
                        to="crm.crmorder",
                    ),
                ),
            ],
            options={
                "verbose_name": "Order review",
                "verbose_name_plural": "Order reviews",
            },
        ),
    ]
