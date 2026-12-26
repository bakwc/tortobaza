from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import UserProfile
from accounts.permissions import grant
from attendance.models import AttendanceEvent
from crm.models import (
    CrmOrder,
    CrmOrderItem,
    CrmOrderItemLine,
    CrmSettings,
    ExchangeRateSnapshot,
    FinancialAccount,
    FinancialTransaction,
)
from menu.tests.fixtures import MenuFixture

_TB = ZoneInfo("Asia/Tbilisi")
_OPEN_NOW = timezone.make_aware(datetime(2026, 10, 29, 12, 0), _TB)


def _event(user: User, event_type: str, day: date, hour: int, minute: int) -> AttendanceEvent:
    return AttendanceEvent.objects.create(
        user=user,
        event_type=event_type,
        timestamp=timezone.make_aware(
            datetime(day.year, day.month, day.day, hour, minute),
            _TB,
        ),
    )


class CrmExpensesApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.worker = User.objects.create_user(username="worker", password="password")
        self.admin = User.objects.create_user(username="admin", password="password", is_staff=True)
        self.staff = User.objects.create_user(username="staff", password="password", is_staff=True)
        grant(self.admin, "view_finance")
        UserProfile.objects.create(user=self.worker, hourly_rate=Decimal("10.00"))
        self.day = date(2026, 6, 15)

    def test_unauthenticated_access_denied(self):
        response = self.client.get("/api/crm/expenses/")
        self.assertEqual(response.status_code, 403)

    def test_non_staff_access_denied(self):
        self.client.force_authenticate(user=self.worker)
        response = self.client.get("/api/crm/expenses/")
        self.assertEqual(response.status_code, 403)

    def test_staff_without_finance_admin_denied(self):
        self.client.force_authenticate(user=self.staff)
        response = self.client.get("/api/crm/expenses/")
        self.assertEqual(response.status_code, 403)

    def test_day_without_shifts_includes_monthly_rate(self):
        fixed = User.objects.create_user(username="fixed", password="password")
        UserProfile.objects.create(user=fixed, monthly_rate=Decimal("100.00"))
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/", {"date": "2026-06-30"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "date": "2026-06-30",
                "salary": "3.43",
                "rent": "0.00",
                "food_cost": "0.00",
                "commissions": "0.00",
                "employees": [
                    {
                        "id": fixed.id,
                        "name": "fixed",
                        "hours": "0.00",
                        "money": "3.43",
                    }
                ],
            },
        )

    def test_day_salary(self):
        _event(self.worker, AttendanceEvent.ARRIVAL, self.day, 9, 0)
        _event(self.worker, AttendanceEvent.DEPARTURE, self.day, 17, 0)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/", {"date": "2026-06-15"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "date": "2026-06-15",
                "salary": "80.00",
                "rent": "0.00",
                "food_cost": "0.00",
                "commissions": "0.00",
                "employees": [
                    {
                        "id": self.worker.id,
                        "name": "worker",
                        "hours": "8.00",
                        "money": "80.00",
                    }
                ],
            },
        )

    def test_month_salary(self):
        other = User.objects.create_user(username="other", password="password")
        UserProfile.objects.create(user=other, hourly_rate=Decimal("20.00"))
        day2 = date(2026, 6, 16)
        _event(self.worker, AttendanceEvent.ARRIVAL, self.day, 9, 0)
        _event(self.worker, AttendanceEvent.DEPARTURE, self.day, 17, 0)
        _event(other, AttendanceEvent.ARRIVAL, day2, 10, 0)
        _event(other, AttendanceEvent.DEPARTURE, day2, 14, 0)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/", {"month": "2026-06"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["month"], "2026-06")
        self.assertEqual(data["salary"], "160.00")
        self.assertEqual(data["rent"], "0.00")
        self.assertEqual(data["food_cost"], "0.00")
        self.assertEqual(data["commissions"], "0.00")
        self.assertEqual(
            data["employees"],
            [
                {"id": other.id, "name": "other", "hours": "4.00", "money": "80.00"},
                {"id": self.worker.id, "name": "worker", "hours": "8.00", "money": "80.00"},
            ],
        )
        self.assertEqual(
            data["by_date"]["2026-06-15"],
            {
                "salary": "80.00",
                "rent": "0.00",
                "food_cost": "0.00",
                "commissions": "0.00",
                "employees": [
                    {
                        "id": self.worker.id,
                        "name": "worker",
                        "hours": "8.00",
                        "money": "80.00",
                    }
                ],
            },
        )
        self.assertEqual(
            data["by_date"]["2026-06-16"],
            {
                "salary": "80.00",
                "rent": "0.00",
                "food_cost": "0.00",
                "commissions": "0.00",
                "employees": [
                    {"id": other.id, "name": "other", "hours": "4.00", "money": "80.00"}
                ],
            },
        )

    def test_default_today_tbilisi(self):
        today = timezone.now().astimezone(_TB).date()
        _event(self.worker, AttendanceEvent.ARRIVAL, today, 9, 0)
        _event(self.worker, AttendanceEvent.DEPARTURE, today, 17, 0)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["date"], today.isoformat())
        self.assertEqual(data["salary"], "80.00")
        self.assertEqual(data["rent"], "0.00")
        self.assertEqual(data["food_cost"], "0.00")
        self.assertEqual(data["commissions"], "0.00")
        self.assertEqual(
            data["employees"],
            [
                {
                    "id": self.worker.id,
                    "name": "worker",
                    "hours": "8.00",
                    "money": "80.00",
                }
            ],
        )

    def test_day_rent(self):
        settings = CrmSettings.load()
        settings.monthly_rent = Decimal("3000.00")
        settings.save()
        _event(self.worker, AttendanceEvent.ARRIVAL, self.day, 9, 0)
        _event(self.worker, AttendanceEvent.DEPARTURE, self.day, 17, 0)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/", {"date": "2026-06-15"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "date": "2026-06-15",
                "salary": "80.00",
                "rent": "100.00",
                "food_cost": "0.00",
                "commissions": "0.00",
                "employees": [
                    {
                        "id": self.worker.id,
                        "name": "worker",
                        "hours": "8.00",
                        "money": "80.00",
                    }
                ],
            },
        )

    def test_month_rent(self):
        settings = CrmSettings.load()
        settings.monthly_rent = Decimal("3000.00")
        settings.save()
        _event(self.worker, AttendanceEvent.ARRIVAL, self.day, 9, 0)
        _event(self.worker, AttendanceEvent.DEPARTURE, self.day, 17, 0)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/", {"month": "2026-06"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["month"], "2026-06")
        self.assertEqual(data["salary"], "80.00")
        self.assertEqual(data["rent"], "3000.00")
        self.assertEqual(data["food_cost"], "0.00")
        self.assertEqual(data["commissions"], "0.00")
        self.assertEqual(
            data["employees"],
            [
                {
                    "id": self.worker.id,
                    "name": "worker",
                    "hours": "8.00",
                    "money": "80.00",
                }
            ],
        )
        self.assertEqual(
            data["by_date"]["2026-06-15"],
            {
                "salary": "80.00",
                "rent": "100.00",
                "food_cost": "0.00",
                "commissions": "0.00",
                "employees": [
                    {
                        "id": self.worker.id,
                        "name": "worker",
                        "hours": "8.00",
                        "money": "80.00",
                    }
                ],
            },
        )

    @patch("crm.views.timezone.now", return_value=_OPEN_NOW)
    @patch("attendance.salary.timezone.now", return_value=_OPEN_NOW)
    def test_day_open_shift_counts_until_now(self, salary_now, views_now):
        today = _OPEN_NOW.date()
        _event(self.worker, AttendanceEvent.ARRIVAL, today, 9, 0)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/")
        self.assertEqual(response.status_code, 200)
        self.assertIs(salary_now.return_value, _OPEN_NOW)
        self.assertIs(views_now.return_value, _OPEN_NOW)
        self.assertEqual(
            response.json(),
            {
                "date": "2026-10-29",
                "salary": "30.00",
                "rent": "0.00",
                "food_cost": "0.00",
                "commissions": "0.00",
                "employees": [
                    {
                        "id": self.worker.id,
                        "name": "worker",
                        "hours": "3.00",
                        "money": "30.00",
                    }
                ],
            },
        )

    @patch("crm.views.timezone.now", return_value=_OPEN_NOW)
    @patch("attendance.salary.timezone.now", return_value=_OPEN_NOW)
    def test_month_open_shift_counts_until_now(self, salary_now, views_now):
        _event(self.worker, AttendanceEvent.ARRIVAL, date(2026, 10, 28), 9, 0)
        _event(self.worker, AttendanceEvent.ARRIVAL, _OPEN_NOW.date(), 9, 0)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/", {"month": "2026-10"})
        self.assertEqual(response.status_code, 200)
        self.assertIs(salary_now.return_value, _OPEN_NOW)
        self.assertIs(views_now.return_value, _OPEN_NOW)
        data = response.json()
        self.assertEqual(data["salary"], "30.00")
        self.assertEqual(
            data["employees"],
            [
                {
                    "id": self.worker.id,
                    "name": "worker",
                    "hours": "3.00",
                    "money": "30.00",
                }
            ],
        )
        self.assertEqual(data["by_date"]["2026-10-28"]["salary"], "0.00")
        self.assertEqual(data["by_date"]["2026-10-28"]["food_cost"], "0.00")
        self.assertEqual(data["by_date"]["2026-10-28"]["commissions"], "0.00")
        self.assertEqual(data["by_date"]["2026-10-28"]["employees"], [])
        self.assertEqual(data["food_cost"], "0.00")
        self.assertEqual(data["commissions"], "0.00")
        self.assertEqual(
            data["by_date"]["2026-10-29"],
            {
                "salary": "30.00",
                "rent": "0.00",
                "food_cost": "0.00",
                "commissions": "0.00",
                "employees": [
                    {
                        "id": self.worker.id,
                        "name": "worker",
                        "hours": "3.00",
                        "money": "30.00",
                    }
                ],
            },
        )

    def test_food_cost_from_stated_items(self):
        menu = MenuFixture()
        order = CrmOrder.objects.create(
            date=self.day,
            contact="Anna",
            weight="1 kg",
            cake_price=Decimal("100.00"),
        )
        CrmOrderItem.objects.create(
            order=order,
            tech_card=menu.cake,
            quantity=1,
            weight_kg=Decimal("1.000"),
        )
        CrmOrderItem.objects.create(order=order, quantity=1)
        CrmOrderItem.objects.create(order=order, tech_card=menu.cake, quantity=1, weight_kg=None)
        line_item = CrmOrderItem.objects.create(order=order, quantity=1)
        CrmOrderItemLine.objects.create(
            item=line_item,
            ingredient=menu.flour,
            quantity=Decimal("100"),
        )
        deleted = CrmOrder.objects.create(
            date=self.day,
            contact="Gone",
            weight="1",
            cake_price=Decimal("50.00"),
            deleted=True,
        )
        CrmOrderItem.objects.create(order=deleted, tech_card=menu.bento, quantity=1)
        bare = CrmOrder.objects.create(
            date=date(2026, 6, 16),
            contact="Bare",
            weight="1",
            cake_price=Decimal("20.00"),
        )
        CrmOrderItem.objects.create(order=bare, quantity=1)
        self.client.force_authenticate(user=self.admin)
        day = self.client.get("/api/crm/expenses/", {"date": "2026-06-15"})
        self.assertEqual(day.status_code, 200)
        self.assertEqual(day.json()["food_cost"], "11.00")
        self.assertEqual(day.json()["commissions"], "0.00")
        month = self.client.get("/api/crm/expenses/", {"month": "2026-06"})
        self.assertEqual(month.status_code, 200)
        data = month.json()
        self.assertEqual(data["food_cost"], "11.00")
        self.assertEqual(data["commissions"], "0.00")
        self.assertEqual(data["by_date"]["2026-06-15"]["food_cost"], "11.00")
        self.assertEqual(data["by_date"]["2026-06-15"]["commissions"], "0.00")
        self.assertEqual(data["by_date"]["2026-06-15"]["salary"], "0.00")
        self.assertNotIn("2026-06-16", data["by_date"])

    def _order(self, day: date, contact: str, deleted: bool) -> CrmOrder:
        return CrmOrder.objects.create(
            date=day,
            contact=contact,
            weight="1 kg",
            cake_price=Decimal("100.00"),
            deleted=deleted,
        )

    def _account(self, name: str, currency: str) -> FinancialAccount:
        return FinancialAccount.objects.create(
            name=name,
            kind=FinancialAccount.KIND_VIRTUAL,
            currency=currency,
        )

    def _tx(
        self,
        account: FinancialAccount,
        day: date,
        amount: str,
        kind: str,
        expense_type: str,
    ) -> FinancialTransaction:
        return FinancialTransaction.objects.create(
            account=account,
            date=day,
            amount=Decimal(amount),
            kind=kind,
            expense_type=expense_type,
        )

    def test_commissions_sum_linked_negative_transactions_on_order_date(self):
        account = self._account("Wolt", "GEL")
        order = self._order(self.day, "Anna", False)
        fee = self._tx(
            account,
            date(2026, 6, 20),
            "-4.50",
            FinancialTransaction.KIND_EXPENSE,
            FinancialTransaction.EXPENSE_FEES,
        )
        bonus = self._tx(
            account,
            date(2026, 6, 21),
            "-1.25",
            FinancialTransaction.KIND_EXPENSE,
            FinancialTransaction.EXPENSE_FEES,
        )
        fee.crm_orders.add(order)
        bonus.crm_orders.add(order)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/", {"date": "2026-06-15"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["commissions"], "5.75")

    def test_positive_linked_transaction_is_not_a_commission(self):
        account = self._account("Wolt", "GEL")
        order = self._order(self.day, "Anna", False)
        income = self._tx(account, self.day, "32.00", FinancialTransaction.KIND_INCOME, "")
        income.crm_orders.add(order)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/", {"date": "2026-06-15"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["commissions"], "0.00")

    def test_unlinked_commission_is_excluded(self):
        account = self._account("Wolt", "GEL")
        self._order(self.day, "Anna", False)
        self._tx(
            account,
            self.day,
            "-3.00",
            FinancialTransaction.KIND_EXPENSE,
            FinancialTransaction.EXPENSE_FEES,
        )
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/", {"date": "2026-06-15"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["commissions"], "0.00")

    def test_deleted_order_commission_is_excluded(self):
        account = self._account("Wolt", "GEL")
        order = self._order(self.day, "Anna", True)
        fee = self._tx(
            account,
            self.day,
            "-2.00",
            FinancialTransaction.KIND_EXPENSE,
            FinancialTransaction.EXPENSE_FEES,
        )
        fee.crm_orders.add(order)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/", {"date": "2026-06-15"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["commissions"], "0.00")

    def test_paypal_usd_commission_converts_to_gel(self):
        ExchangeRateSnapshot.objects.create(
            rates_date=date(2026, 6, 15),
            rates={"USD": "2.50"},
        )
        account = self._account("PayPal", "USD")
        order = self._order(self.day, "Anna", False)
        fee = self._tx(
            account,
            date(2026, 6, 18),
            "-10.00",
            FinancialTransaction.KIND_EXPENSE,
            FinancialTransaction.EXPENSE_FEES,
        )
        fee.crm_orders.add(order)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/", {"date": "2026-06-15"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["commissions"], "25.00")

    def test_month_commissions_and_by_date(self):
        account = self._account("Wolt", "GEL")
        first = self._order(self.day, "Anna", False)
        second = self._order(date(2026, 6, 16), "Boris", False)
        first_fee = self._tx(
            account,
            date(2026, 6, 20),
            "-4.00",
            FinancialTransaction.KIND_EXPENSE,
            FinancialTransaction.EXPENSE_FEES,
        )
        second_fee = self._tx(
            account,
            date(2026, 6, 21),
            "-1.50",
            FinancialTransaction.KIND_EXPENSE,
            FinancialTransaction.EXPENSE_FEES,
        )
        first_fee.crm_orders.add(first)
        second_fee.crm_orders.add(second)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/crm/expenses/", {"month": "2026-06"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["commissions"], "5.50")
        self.assertEqual(data["by_date"]["2026-06-15"]["commissions"], "4.00")
        self.assertEqual(data["by_date"]["2026-06-15"]["salary"], "0.00")
        self.assertEqual(data["by_date"]["2026-06-15"]["food_cost"], "0.00")
        self.assertEqual(data["by_date"]["2026-06-16"]["commissions"], "1.50")
        self.assertEqual(data["by_date"]["2026-06-16"]["salary"], "0.00")
        self.assertEqual(data["by_date"]["2026-06-16"]["food_cost"], "0.00")
