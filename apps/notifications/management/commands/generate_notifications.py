from django.core.management.base import BaseCommand

from apps.farms.models import Farm
from apps.notifications.services import generate_notifications_for_farm


class Command(BaseCommand):
    help = "Create any missing notifications for every farm."

    def handle(self, *args, **options):
        total = 0
        for farm in Farm.objects.all():
            total += generate_notifications_for_farm(farm)
        self.stdout.write(self.style.SUCCESS(f"Created {total} new notifications."))