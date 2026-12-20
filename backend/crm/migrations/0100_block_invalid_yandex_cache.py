from django.db import migrations


def block_invalid_yandex_cache(apps, schema_editor):
    ResolvedYandexAddress = apps.get_model("crm", "ResolvedYandexAddress")
    YandexAddressResolveFailure = apps.get_model("crm", "YandexAddressResolveFailure")
    invalid_rows = ResolvedYandexAddress.objects.exclude(yandex_url__startswith="http")
    for row in invalid_rows:
        YandexAddressResolveFailure.objects.update_or_create(
            address=row.address,
            defaults={"failure_count": 3},
        )
    invalid_rows.delete()


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0099_crmorder_status_eaten_by_opossums"),
    ]

    operations = [
        migrations.RunPython(
            block_invalid_yandex_cache,
            migrations.RunPython.noop,
        ),
    ]
