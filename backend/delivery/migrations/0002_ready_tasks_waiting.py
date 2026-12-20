from django.db import migrations


def remap_ready_tasks_to_waiting(apps, schema_editor):
    DeliveryTask = apps.get_model("delivery", "DeliveryTask")
    DeliveryTask.objects.filter(
        order__status="ready",
        status="to_deliver",
    ).update(status="waiting", synced_hash="")


class Migration(migrations.Migration):

    dependencies = [
        ("delivery", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            remap_ready_tasks_to_waiting,
            migrations.RunPython.noop,
        ),
    ]
