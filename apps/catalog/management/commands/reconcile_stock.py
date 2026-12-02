from django.core.management.base import BaseCommand
from django.db.models import Sum, F, Q
from apps.catalog.models import Item, StockMovement

class Command(BaseCommand):
    help = 'Reconciles item current_stock with the sum of stock movements.'

    def add_arguments(self, parser):
        parser.add_argument('--fix', action='store_true', help='Actually update the database values.')

    def handle(self, *args, **options):
        fix = options['fix']
        items = Item.objects.filter(is_active=True, is_stock_tracked=True)
        discrepancies = 0

        for item in items:
            # Calculate actual stock from movements
            in_qty = StockMovement.objects.filter(item=item, direction='IN').aggregate(total=Sum('quantity'))['total'] or 0
            out_qty = StockMovement.objects.filter(item=item, direction='OUT').aggregate(total=Sum('quantity'))['total'] or 0
            calculated_stock = in_qty - out_qty

            # Compare with stored value
            if abs(float(item.current_stock or 0) - float(calculated_stock)) > 0.01:
                discrepancies += 1
                self.stdout.write(self.style.WARNING(
                    f"Mismatch: {item.name} | Stored: {item.current_stock} | Calculated: {calculated_stock}"
                ))
                
                if fix:
                    item.current_stock = calculated_stock
                    # Optional: recalculate value if needed
                    item.save(update_fields=['current_stock'])
                    self.stdout.write(self.style.SUCCESS(f"  -> Fixed {item.name}"))

        if discrepancies == 0:
            self.stdout.write(self.style.SUCCESS("All stock records are perfectly reconciled."))
        else:
            self.stdout.write(f"\nFound {discrepancies} discrepancies.")
            if not fix:
                self.stdout.write("Run with --fix to update the database.")