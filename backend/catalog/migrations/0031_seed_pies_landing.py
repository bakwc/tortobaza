from django.db import migrations

SAVORY_FIELDS = {
    "page_slug_en": "savory-pies",
    "page_slug_ru": "sytnye-pirogi",
    "page_slug_ka": "nokieri-ghvezelebi",
    "page_heading_en": "Savory Pies in Batumi",
    "page_heading_ru": "Сытные пироги в Батуми",
    "page_heading_ka": "ნოყიერი ღვეზელები ბათუმში",
    "seo_title_en": "Savory Pies in Batumi with Delivery",
    "seo_title_ru": "Сытные пироги в Батуми с доставкой",
    "seo_title_ka": "ნოყიერი ღვეზელები ბათუმში მიტანით",
    "seo_description_en": (
        "Savory pies to order in Batumi: chicken and potato, beef, fish and rice, "
        "ham and cheese, cabbage and egg. Delivery and pickup."
    ),
    "seo_description_ru": (
        "Сытные пироги на заказ в Батуми: с курицей и картошкой, говядиной, рыбой и рисом, "
        "ветчиной и сыром, капустой и яйцом. Доставка и самовывоз."
    ),
    "seo_description_ka": (
        "ნოყიერი ღვეზელები შეკვეთით ბათუმში: ქათმითა და კარტოფილით, საქონლის ხორცით, "
        "თევზითა და ბრინჯით, ლორითა და ყველით, კომბოსტოთი და კვერცხით. მიტანა და ადგილზე გატანა."
    ),
}

LANDING_FIELDS = {
    "page_slug_en": "pies",
    "page_slug_ru": "pirogi",
    "page_slug_ka": "ghvezelebi",
    "page_heading_en": "Pies in Batumi",
    "page_heading_ru": "Пироги в Батуми",
    "page_heading_ka": "ღვეზელები ბათუმში",
    "page_description_en": (
        "Pies to order in Batumi from Sweet & Chill. Choose sweet pies with cherry, apple, "
        "lemon or mango and passion fruit, or savory pies with meat, fish, cheese and vegetables. "
        "Order one for tea, a family dinner or the office, with delivery across the city."
    ),
    "page_description_ru": (
        "Пироги на заказ в Батуми от кондитерской Sweet & Chill. Сладкие с вишней, яблоком, "
        "лимоном или манго и маракуйей и сытные с мясом, рыбой, сыром и овощами. "
        "Выберите пирог к чаю, семейному ужину или в офис и закажите доставку по городу."
    ),
    "page_description_ka": (
        "ღვეზელები შეკვეთით ბათუმში Sweet & Chill-ისგან. ტკბილი ღვეზელები ალუბლით, ვაშლით, "
        "ლიმონით ან მანგოთი და მარაკუიათი და ნოყიერი ღვეზელები ხორცით, თევზით, ყველითა და ბოსტნეულით. "
        "შეუკვეთეთ ჩაისთვის, ოჯახური ვახშმისთვის ან ოფისისთვის, ქალაქში მიტანით."
    ),
    "seo_title_en": "Pies in Batumi with Delivery: Sweet and Savory",
    "seo_title_ru": "Пироги в Батуми на заказ с доставкой: сладкие и сытные",
    "seo_title_ka": "ღვეზელები ბათუმში მიტანით: ტკბილი და ნოყიერი",
    "seo_description_en": (
        "Order a pie in Batumi: cherry, apple, lemon, chicken, beef, fish or cheese. "
        "Sweet and savory pies from Sweet & Chill with delivery and pickup."
    ),
    "seo_description_ru": (
        "Закажите пирог в Батуми: вишнёвый, яблочный, лимонный, с курицей, говядиной, рыбой или сыром. "
        "Сладкие и сытные пироги Sweet & Chill с доставкой и самовывозом."
    ),
    "seo_description_ka": (
        "შეუკვეთეთ ღვეზელი ბათუმში: ალუბლის, ვაშლის, ლიმონის, ქათმის, საქონლის ხორცის, თევზის ან ყველის. "
        "Sweet & Chill-ის ტკბილი და ნოყიერი ღვეზელები მიტანითა და ადგილზე გატანით."
    ),
    "is_active": True,
}


def seed_pies_landing(apps, schema_editor):
    Category = apps.get_model("catalog", "Category")
    CategoryLanding = apps.get_model("catalog", "CategoryLanding")
    CategoryLandingSource = apps.get_model("catalog", "CategoryLandingSource")

    sweet = Category.objects.filter(slug="pie_sweet").first()
    savory = Category.objects.filter(slug="notsweet_pie").first()
    if sweet is None or savory is None:
        return

    savory_updates = []
    for field, value in SAVORY_FIELDS.items():
        if not getattr(savory, field):
            setattr(savory, field, value)
            savory_updates.append(field)
    if savory_updates:
        savory.save(update_fields=savory_updates)

    landing, _created = CategoryLanding.objects.update_or_create(
        slug="pies",
        defaults=LANDING_FIELDS,
    )
    CategoryLandingSource.objects.filter(landing=landing).delete()
    CategoryLandingSource.objects.bulk_create(
        [
            CategoryLandingSource(landing=landing, category=sweet, position=0),
            CategoryLandingSource(landing=landing, category=savory, position=1),
        ]
    )


def remove_pies_landing(apps, schema_editor):
    CategoryLanding = apps.get_model("catalog", "CategoryLanding")
    CategoryLanding.objects.filter(slug="pies").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0030_remove_categorylanding_source_categorylandingsource_and_more"),
    ]

    operations = [
        migrations.RunPython(seed_pies_landing, remove_pies_landing),
    ]
