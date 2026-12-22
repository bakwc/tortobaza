from django.db import migrations, models

_REVIEW_KINDS = {
    "Торты": "cake",
    "Пироги NEW (разработка)": "pie",
    "Картошка": "dessert",
    "Пирожные": "dessert",
    "Корпусные": "dessert",
    "Макаронс": "dessert",
    "Чизкейки": "dessert",
    "Десерты": "dessert",
}


def set_review_kinds(apps, schema_editor):
    TechCardCategory = apps.get_model("menu", "TechCardCategory")
    for name, review_kind in _REVIEW_KINDS.items():
        TechCardCategory.objects.filter(name=name).update(review_kind=review_kind)


class Migration(migrations.Migration):

    dependencies = [
        ("menu", "0029_ingredient_in_inventory_blank"),
    ]

    operations = [
        migrations.AddField(
            model_name="techcardcategory",
            name="review_kind",
            field=models.CharField(
                blank=True,
                choices=[("cake", "Cake"), ("pie", "Pie"), ("dessert", "Dessert")],
                default="",
                max_length=10,
                verbose_name="Review kind",
            ),
        ),
        migrations.RunPython(set_review_kinds, migrations.RunPython.noop),
    ]
