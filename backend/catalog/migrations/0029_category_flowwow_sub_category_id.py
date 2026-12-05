from django.db import migrations, models


def copy_flowwow_subcategory(apps, schema_editor):
    Category = apps.get_model("catalog", "Category")
    Product = apps.get_model("catalog", "Product")
    for category in Category.objects.all():
        values = set(
            Product.objects.filter(category_id=category.pk)
            .exclude(flowwow_sub_category_id=None)
            .values_list("flowwow_sub_category_id", flat=True)
        )
        if len(values) > 1:
            raise ValueError(f"Category {category.pk} has products with different Flowwow subcategories.")
        if len(values) == 1:
            category.flowwow_sub_category_id = values.pop()
            category.save(update_fields=["flowwow_sub_category_id"])


def copy_flowwow_subcategory_back(apps, schema_editor):
    Category = apps.get_model("catalog", "Category")
    Product = apps.get_model("catalog", "Product")
    for category in Category.objects.exclude(flowwow_sub_category_id=None):
        Product.objects.filter(category_id=category.pk).update(
            flowwow_sub_category_id=category.flowwow_sub_category_id
        )


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0028_flowwowsettings_remove_product_flowwow_composition_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="category",
            name="flowwow_sub_category_id",
            field=models.IntegerField(blank=True, null=True, verbose_name="Flowwow subcategory"),
        ),
        migrations.RunPython(copy_flowwow_subcategory, copy_flowwow_subcategory_back),
        migrations.RemoveField(
            model_name="product",
            name="flowwow_sub_category_id",
        ),
    ]
