from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.permissions import grant
from crm.models import ResolvedYandexAddress, YandexAddressResolveFailure
from crm.yandex_maps import YANDEX_MAPS_INSTRUCTIONS, YANDEX_MAPS_MODEL, YANDEX_MAPS_TOOLS

INSTAGRAM_URL = (
    "https://l.instagram.com/?u=https%3A%2F%2Fmaps.app.goo.gl%2F"
    "NUxbTdCBazTb1jvV8%3Fg_st%3Dii&e=signature"
)
GOOGLE_SHORT_URL = "https://maps.app.goo.gl/NUxbTdCBazTb1jvV8?g_st=ii"
GOOGLE_CONTINUE_URL = (
    "https://maps.google.com/maps?q=MM8M%2B5HP%2BTamar%2BMepe%2B1"
    "&ftid=place-id"
)
GOOGLE_CONSENT_URL = (
    "https://consent.google.com/ml?continue=https%3A%2F%2Fmaps.google.com%2Fmaps"
    "%3Fq%3DMM8M%252B5HP%252BTamar%252BMepe%252B1%26ftid%3Dplace-id"
    "&gl=DE&hl=de"
)


class ResolveYandexAddressApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="worker", password="password")
        grant(self.user, "view_orders")

    def test_unauthenticated_access_denied(self):
        response = self.client.post(
            "/api/crm/resolve-yandex-address/",
            {"address": "Rustaveli 12, Batumi"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    @patch("tortobaza.ai_budget.OpenAI")
    def test_cache_hit_does_not_call_openai(self, openai_cls):
        ResolvedYandexAddress.objects.create(
            address="Rustaveli 12, Batumi",
            yandex_url="https://yandex.com/maps/?text=Rustaveli",
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            "/api/crm/resolve-yandex-address/",
            {"address": "Rustaveli 12, Batumi"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"url": "https://yandex.com/maps/?text=Rustaveli"})
        openai_cls.assert_not_called()

    @patch("tortobaza.ai_budget.OpenAI")
    def test_cache_miss_calls_openai_and_stores(self, openai_cls):
        fake_response = MagicMock()
        fake_response.output_text = "https://yandex.com/maps/?text=Gorgiladze"
        openai_cls.return_value.responses.create.return_value = fake_response
        self.client.force_authenticate(user=self.user)
        response = self.client.post(
            "/api/crm/resolve-yandex-address/",
            {"address": "Gorgiladze 15, Batumi"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"url": "https://yandex.com/maps/?text=Gorgiladze"})
        openai_cls.return_value.responses.create.assert_called_once_with(
            model=YANDEX_MAPS_MODEL,
            instructions=YANDEX_MAPS_INSTRUCTIONS,
            tools=YANDEX_MAPS_TOOLS,
            input="Gorgiladze 15, Batumi",
        )
        cached = ResolvedYandexAddress.objects.get(address="Gorgiladze 15, Batumi")
        self.assertEqual(cached.yandex_url, "https://yandex.com/maps/?text=Gorgiladze")

    @patch("crm.google_maps.requests.get")
    @patch("tortobaza.ai_budget.OpenAI")
    def test_instagram_address_is_unwrapped_before_openai(self, openai_cls, get):
        response = MagicMock()
        response.url = GOOGLE_CONSENT_URL
        response.raise_for_status = MagicMock()
        get.return_value = response
        fake_response = MagicMock()
        fake_response.output_text = "https://yandex.com/maps/?text=Tamar"
        openai_cls.return_value.responses.create.return_value = fake_response
        self.client.force_authenticate(user=self.user)
        api_response = self.client.post(
            "/api/crm/resolve-yandex-address/",
            {"address": INSTAGRAM_URL},
            format="json",
        )
        self.assertEqual(api_response.status_code, 200)
        self.assertEqual(
            api_response.json(),
            {"url": "https://yandex.com/maps/?text=Tamar"},
        )
        openai_cls.return_value.responses.create.assert_called_once_with(
            model=YANDEX_MAPS_MODEL,
            instructions=YANDEX_MAPS_INSTRUCTIONS,
            tools=YANDEX_MAPS_TOOLS,
            input="MM8M+5HP+Tamar+Mepe+1\n" + GOOGLE_CONTINUE_URL,
        )
        get.assert_called_once()
        self.assertEqual(get.call_args.args[0], GOOGLE_SHORT_URL)
        cached = ResolvedYandexAddress.objects.get(address=INSTAGRAM_URL)
        self.assertEqual(cached.yandex_url, "https://yandex.com/maps/?text=Tamar")

    @patch("crm.google_maps.requests.get")
    @patch("tortobaza.ai_budget.OpenAI")
    def test_short_google_link_is_expanded_before_openai(self, openai_cls, get):
        expanded = (
            "https://www.google.com/maps/place/"
            "Sunrise+Development,+Zhiuli+Shartava+Avenue+32,+Batumi"
            "/data=!4m2!3m1!1s0x4067878247c2c517:0x7d751f78f29dabcc"
        )
        response = MagicMock()
        response.url = expanded
        response.raise_for_status = MagicMock()
        get.return_value = response
        fake_response = MagicMock()
        fake_response.output_text = "https://yandex.com/maps/?text=Sunrise"
        openai_cls.return_value.responses.create.return_value = fake_response
        short_url = "https://maps.app.goo.gl/FWGhA97D6Gdbc7Kj7"
        self.client.force_authenticate(user=self.user)
        api_response = self.client.post(
            "/api/crm/resolve-yandex-address/",
            {"address": short_url},
            format="json",
        )
        self.assertEqual(api_response.status_code, 200)
        openai_cls.return_value.responses.create.assert_called_once_with(
            model=YANDEX_MAPS_MODEL,
            instructions=YANDEX_MAPS_INSTRUCTIONS,
            tools=YANDEX_MAPS_TOOLS,
            input=(
                "Sunrise Development, Zhiuli Shartava Avenue 32, Batumi\n"
                + expanded
            ),
        )
        get.assert_called_once_with(
            short_url,
            headers={
                "User-Agent": "curl/8.7.1",
                "Accept-Language": "en-US,en;q=0.9",
            },
            timeout=20,
            allow_redirects=True,
        )

    @patch("crm.google_maps.requests.get")
    @patch("tortobaza.ai_budget.OpenAI")
    def test_short_google_link_keeps_original_text_when_expanded(self, openai_cls, get):
        expanded = (
            "https://www.google.com/maps?q=Cartel+Place,+Griboedov+St+21,+Batumi"
            "&ftid=0x406787151e6adb2f:0xd93dde69b4535b30"
        )
        response = MagicMock()
        response.url = expanded
        response.raise_for_status = MagicMock()
        get.return_value = response
        fake_response = MagicMock()
        fake_response.output_text = "https://yandex.com/maps/?text=Cartel"
        openai_cls.return_value.responses.create.return_value = fake_response
        address = "вход в кальянную https://maps.app.goo.gl/XJd3d56fKvVFeD8k8"
        self.client.force_authenticate(user=self.user)
        self.client.post(
            "/api/crm/resolve-yandex-address/",
            {"address": address},
            format="json",
        )
        openai_cls.return_value.responses.create.assert_called_once_with(
            model=YANDEX_MAPS_MODEL,
            instructions=YANDEX_MAPS_INSTRUCTIONS,
            tools=YANDEX_MAPS_TOOLS,
            input=(
                address
                + "\nCartel Place, Griboedov St 21, Batumi\n"
                + expanded
            ),
        )

    @patch("crm.google_maps.requests.get")
    @patch("tortobaza.ai_budget.OpenAI")
    def test_unexpanded_short_link_is_passed_as_is(self, openai_cls, get):
        short_url = "https://maps.app.goo.gl/FWGhA97D6Gdbc7Kj7"
        response = MagicMock()
        response.url = short_url
        response.raise_for_status = MagicMock()
        get.return_value = response
        fake_response = MagicMock()
        fake_response.output_text = "https://yandex.com/maps/?text=Sunrise"
        openai_cls.return_value.responses.create.return_value = fake_response
        self.client.force_authenticate(user=self.user)
        self.client.post(
            "/api/crm/resolve-yandex-address/",
            {"address": short_url},
            format="json",
        )
        openai_cls.return_value.responses.create.assert_called_once_with(
            model=YANDEX_MAPS_MODEL,
            instructions=YANDEX_MAPS_INSTRUCTIONS,
            tools=YANDEX_MAPS_TOOLS,
            input=short_url,
        )

    @patch("tortobaza.ai_budget.OpenAI")
    def test_blocked_address_does_not_call_openai(self, openai_cls):
        YandexAddressResolveFailure.objects.create(address="Rustaveli 12, Batumi", failure_count=3)
        self.client.force_authenticate(user=self.user)
        with self.assertRaises(ValueError):
            self.client.post(
                "/api/crm/resolve-yandex-address/",
                {"address": "Rustaveli 12, Batumi"},
                format="json",
            )
        openai_cls.assert_not_called()

    @patch("tortobaza.ai_budget.OpenAI")
    def test_non_url_output_is_not_cached_and_blocks_address(self, openai_cls):
        fake_response = MagicMock()
        fake_response.output_text = "Не удалось открыть ссылку Apple Maps."
        openai_cls.return_value.responses.create.return_value = fake_response
        self.client.force_authenticate(user=self.user)
        with self.assertRaises(ValueError):
            self.client.post(
                "/api/crm/resolve-yandex-address/",
                {"address": "Apple Maps link"},
                format="json",
            )
        self.assertFalse(ResolvedYandexAddress.objects.filter(address="Apple Maps link").exists())
        self.assertEqual(
            YandexAddressResolveFailure.objects.get(address="Apple Maps link").failure_count,
            3,
        )
        with self.assertRaises(ValueError):
            self.client.post(
                "/api/crm/resolve-yandex-address/",
                {"address": "Apple Maps link"},
                format="json",
            )
        openai_cls.return_value.responses.create.assert_called_once()
