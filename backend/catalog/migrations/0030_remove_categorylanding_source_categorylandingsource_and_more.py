import django.db.models.deletion
from django.db import migrations, models


def copy_sources_forward(apps, schema_editor):
    CategoryLanding = apps.get_model("catalog", "CategoryLanding")
    CategoryLandingSource = apps.get_model("catalog", "CategoryLandingSource")
    CategoryLandingSource.objects.bulk_create(
        [
            CategoryLandingSource(landing_id=landing.pk, category_id=landing.source_id, position=0)
            for landing in CategoryLanding.objects.all()
        ]
    )


def copy_sources_backward(apps, schema_editor):
    CategoryLanding = apps.get_model("catalog", "CategoryLanding")
    CategoryLandingSource = apps.get_model("catalog", "CategoryLandingSource")
    for landing in CategoryLanding.objects.all():
        first = (
            CategoryLandingSource.objects.filter(landing_id=landing.pk)
            .order_by("position", "id")
            .first()
        )
        landing.source_id = first.category_id
        landing.save(update_fields=["source"])


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0029_category_flowwow_sub_category_id"),
    ]

    operations = [
        migrations.CreateModel(
            name="CategoryLandingSource",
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
                    "position",
                    models.PositiveIntegerField(default=0, verbose_name="Position"),
                ),
                (
                    "category",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="landing_sources",
                        to="catalog.category",
                        verbose_name="Category",
                    ),
                ),
                (
                    "landing",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="landing_sources",
                        to="catalog.categorylanding",
                        verbose_name="Landing",
                    ),
                ),
            ],
            options={
                "verbose_name": "Category landing source",
                "verbose_name_plural": "Category landing sources",
                "ordering": ["position", "id"],
            },
        ),
        migrations.AddConstraint(
            model_name="categorylandingsource",
            constraint=models.UniqueConstraint(
                fields=("landing", "category"), name="uniq_category_landing_source"
            ),
        ),
        migrations.RunPython(copy_sources_forward, copy_sources_backward),
        migrations.AddField(
            model_name="categorylanding",
            name="sources",
            field=models.ManyToManyField(
                related_name="landings",
                through="catalog.CategoryLandingSource",
                to="catalog.category",
                verbose_name="Sources",
            ),
        ),
        migrations.RemoveField(
            model_name="categorylanding",
            name="source",
        ),
    ]
