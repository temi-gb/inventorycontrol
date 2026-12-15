from django.core.management.base import BaseCommand
from django.db.models import Sum

from reporting.models import StockLevel, StockMovement


class Command(BaseCommand):
    help = "Check that every stock level equals the sum of its logged movements."

    def handle(self, *args, **options):
        bad = []
        levels = StockLevel.objects.select_related("item", "warehouse")
        for l in levels:
            logged = StockMovement.objects.filter(item=l.item, warehouse=l.warehouse).aggregate(s=Sum("quantity"))["s"] or 0
            if logged != l.quantity:
                bad.append((l.item.code, l.warehouse.code, l.quantity, logged))
        self.stdout.write(f"{levels.count()} levels checked; mismatches: {bad}")
