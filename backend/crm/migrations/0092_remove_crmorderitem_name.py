from django.db import migrations


def rewrite_telegram_posted_item_names(apps, schema_editor):
    CrmOrder = apps.get_model("crm", "CrmOrder")
    orders = CrmOrder.objects.filter(telegram_message_id__isnull=False).prefetch_related("items__tech_card")
    for order in orders:
        posted = list(order.telegram_posted_items)
        if not posted:
            continue
        items = list(order.items.all().order_by("position", "id"))
        changed = False
        for index, row in enumerate(posted):
            if index >= len(items):
                break
            item = items[index]
            name = item.tech_card.name if item.tech_card_id is not None else ""
            if row["name"] != name:
                row["name"] = name
                changed = True
        if changed:
            order.telegram_posted_items = posted
            order.save(update_fields=["telegram_posted_items"])


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0091_flowwow_subcategory"),
    ]

    operations = [
        migrations.RunPython(rewrite_telegram_posted_item_names, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="crmorderitem",
            name="name",
        ),
    ]
