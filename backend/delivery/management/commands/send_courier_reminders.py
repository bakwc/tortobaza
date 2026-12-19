from django.core.management.base import BaseCommand
from django.utils import timezone

from delivery.reminders import send_courier_reminders


class Command(BaseCommand):
    def handle(self, *args, **options):
        send_courier_reminders(timezone.now())
