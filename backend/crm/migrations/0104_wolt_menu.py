from django.db import migrations

WOLT_MENU = [
    ("Bento Cake Happy Birthday", None),
    ("Bento Cake Doggy", None),
    ("Classic Potato Cake (Kartoshka)", "Картошка классическая"),
    ("Dubai potato cake (Kartoshka)", "Картошка Дубайская"),
    ("Bounty potato cake (Kartoshka)", "Картошка Баунти"),
    ("Ferrero Potato Cake (\u00a0Kartoshka)", "Картошка Ферреро"),
    ("Red velvet potato cake with cherries (Kartoshka)", "Картошка Красный бархат с вишнёвым центром"),
    ("Potato Honey Cake (Kartoshka)", "Картошка Медовик"),
    ("Strawberry Case Cake", "Корпусное пирожное Малина"),
    ('Corpus dessert "Orange"', "Корпусное пирожное Апельсин"),
    ("Mango Corpus Dessert", "Корпусное пирожное Манго"),
    ("Banana Dessert", "Корпусное пирожное Банан"),
    ("Coffee", "Корпусное пирожное Кофе"),
    ("Blueberry", "Корпусное пирожное Черника"),
    ("Peanut", "Корпусное пирожное Арахис"),
    ("Lime", "Корпусное пирожное Лайм"),
    ("Peach", "Корпусное пирожное Персик-жасмин"),
    ("Pistachio", "Корпусное пирожное Фисташка"),
    ("Пирог с вишней", "Пирог с вишней"),
    ("Пирог манго и маракуйя", "Пирог манго маракуйя"),
    ("Пирог яблоко, творог, банан", "Пирог творог банан и яблоко"),
    ("Пирог с клубникой и заварным кремом", "Пирог Клубника и заварной крем"),
    ("Пирог с вишней и шоколадным муссом", "Пирог Шоколадный мусс и вишня"),
    ("Яблочный пирог", "Пирог с яблоками"),
    ("Лимонный пирог", "Лимонный пирог"),
    ("Пирог с яблоком и красной смородиной", "Пирог красная смородина-яблоко"),
    ("Пирог груша, горгонзолла, мед и грецкий орех", "Пирог груша горгонзола мед грецкий орех"),
    ("Пирог с курицей и картошкой", "Пирог с картошкой и курицей"),
    ("Пирог с рыбой и рисом", "Пирог с рыбой и рисом"),
    ("Пирог с ветчиной и сыром", "Пирог ветчина сыр"),
    ("Пирог с яйцом и капустой", "Пирог капуста с яйцом"),
    ("Пирог сыр и вяленные томаты", "Пирог сыр и томаты вяленные"),
    ("Пирог с томленной говядиной в вине и овощами", "Пирог говядина с овощами"),
    ("Пирог Том Ям с морепродуктами и рисом", "Пирог Том Ям"),
    ("Штоллен", "Штоллен Рождественский 16 шт"),
]


def add_wolt_menu(apps, schema_editor):
    WoltProduct = apps.get_model("crm", "WoltProduct")
    TechCard = apps.get_model("menu", "TechCard")
    for name, tech_card_name in WOLT_MENU:
        tech_card = None
        if tech_card_name is not None:
            tech_card = TechCard.objects.filter(name=tech_card_name).first()
        WoltProduct.objects.update_or_create(name=name, defaults={"tech_card": tech_card})


def remove_wolt_menu(apps, schema_editor):
    WoltProduct = apps.get_model("crm", "WoltProduct")
    WoltProduct.objects.filter(name__in=[name for name, _tech_card_name in WOLT_MENU]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("crm", "0103_crmorder_wolt_order_id_alter_crmorder_payment_type_and_more"),
    ]

    operations = [
        migrations.RunPython(add_wolt_menu, remove_wolt_menu),
    ]
