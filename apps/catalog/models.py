from decimal import Decimal

from django.db import models
from django.db.models import Case, DecimalField, F, Sum, When
from django.utils import timezone

from apps.farms.models import Farm
from core.models import BaseModel

TWO_PLACES = Decimal('0.01')
FOUR_PLACES = Decimal('0.0001')


class Unit(models.Model):
    """
    Standard units of measurement (e.g., kg, bag, crate, egg, litre).
    """
    name = models.CharField(max_length=50, unique=True)
    abbreviation = models.CharField(max_length=10, blank=True, null=True)

    class Meta:
        db_table = 'catalog_units'
        ordering = ['name']

    def __str__(self):
        return self.name


class Item(models.Model):
    """
    Tracked material/product (Feed, Medicine, Eggs, Supplies, Livestock).
    """
    class CategoryChoices(models.TextChoices):
        FEED = 'FEED', 'Feed'
        MEDICINE = 'MEDICINE', 'Medicine/Vaccine'
        EGG = 'EGG', 'Egg Product'
        LIVESTOCK = 'LIVESTOCK', 'Livestock/Birds'
        SUPPLY = 'SUPPLY', 'General Supply'
        EQUIPMENT = 'EQUIPMENT', 'Equipment'

    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name='items')
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=20, choices=CategoryChoices.choices)
    base_unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name='base_items')
    is_stock_tracked = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    # Financial tracking fields for weighted average cost
    current_average_cost = models.DecimalField(max_digits=10, decimal_places=4, default=0, help_text="Current weighted average cost per base unit")
    total_stock_value = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Total value of current stock (quantity × avg cost)")
    last_cost_update = models.DateTimeField(null=True, blank=True, help_text="When average cost was last recalculated")

    class Meta:
        db_table = 'catalog_items'
        unique_together = ('farm', 'name')

    def __str__(self):
        return f"{self.name} ({self.base_unit})"

    @property
    def current_stock(self):
        """
        Net stock from the Stock Ledger: sum of IN minus sum of OUT (US-601).
        """
        net = self.stock_movements.aggregate(
            net=Sum(
                Case(
                    When(direction='IN', then=F('quantity')),
                    When(direction='OUT', then=-F('quantity')),
                    output_field=DecimalField(max_digits=14, decimal_places=4),
                )
            )
        )['net']
        return net or Decimal('0')

    def update_average_cost(self, new_quantity, new_total_cost):
        """
        Weighted average cost when new stock is added.
        Formula: (old_value + new_cost) / (old_qty + new_qty)

        Call this BEFORE creating the IN movement, because current_stock is
        read from the ledger.
        """
        new_quantity = Decimal(str(new_quantity))
        new_total_cost = Decimal(str(new_total_cost))

        current_qty = self.current_stock
        # If stock is zero or negative, any old value is meaningless.
        old_total_value = self.total_stock_value if current_qty > 0 else Decimal('0')
        base_qty = current_qty if current_qty > 0 else Decimal('0')

        combined_qty = base_qty + new_quantity
        if combined_qty > 0:
            new_total_value = old_total_value + new_total_cost
            self.current_average_cost = (new_total_value / combined_qty).quantize(FOUR_PLACES)
            self.total_stock_value = new_total_value.quantize(TWO_PLACES)
        else:
            self.current_average_cost = Decimal('0')
            self.total_stock_value = Decimal('0')

        self.last_cost_update = timezone.now()
        self.save(update_fields=['current_average_cost', 'total_stock_value', 'last_cost_update'])

    def remove_stock_value(self, quantity):
        """
        Reduce inventory value for an OUT movement at the current average cost.
        Returns the unit cost used, so the caller can store it on the movement.

        Call this BEFORE creating the OUT movement, because current_stock is
        read from the ledger.
        """
        quantity = Decimal(str(quantity))
        unit_cost = self.current_average_cost
        remaining = self.current_stock - quantity

        if remaining <= 0:
            # Nothing left, so no value left. The average cost is kept as the last known cost.
            self.total_stock_value = Decimal('0')
        else:
            reduced = self.total_stock_value - (quantity * unit_cost)
            self.total_stock_value = max(reduced, Decimal('0')).quantize(TWO_PLACES)

        self.last_cost_update = timezone.now()
        self.save(update_fields=['total_stock_value', 'last_cost_update'])
        return unit_cost


class UnitConversion(models.Model):
    """
    Defines how a specific Item converts between units.
    Example: Item='Eggs', Unit='Crate', Factor=30.0 (1 Crate = 30 Eggs).
    """
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name='conversions')
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT)
    factor = models.DecimalField(max_digits=10, decimal_places=4, help_text="How many base units equal 1 of this unit?")
    is_base = models.BooleanField(default=False, help_text="Check if this is the item's base unit (factor should be 1).")

    class Meta:
        db_table = 'catalog_unit_conversions'
        unique_together = ('item', 'unit')

    def __str__(self):
        return f"1 {self.unit} = {self.factor} {self.item.base_unit}"


class Party(models.Model):
    """
    Customers and Suppliers.
    """
    class TypeChoices(models.TextChoices):
        CUSTOMER = 'CUSTOMER', 'Customer'
        SUPPLIER = 'SUPPLIER', 'Supplier'
        BOTH = 'BOTH', 'Both'

    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name='parties')
    name = models.CharField(max_length=255)
    party_type = models.CharField(max_length=10, choices=TypeChoices.choices)
    phone = models.CharField(max_length=20, blank=True, null=True)
    email = models.EmailField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'catalog_parties'

    def __str__(self):
        return self.name


class StockMovement(BaseModel):
    """
    The Stock Ledger. Every change to stock is recorded here.
    We never edit a 'current stock' number; we only add movements.
    """
    DIRECTION_IN = 'IN'
    DIRECTION_OUT = 'OUT'
    DIRECTION_CHOICES = [
        (DIRECTION_IN, 'In'),
        (DIRECTION_OUT, 'Out'),
    ]

    SOURCE_PURCHASE = 'PURCHASE'
    SOURCE_SALE = 'SALE'
    SOURCE_PRODUCTION = 'PRODUCTION'
    SOURCE_ACTIVITY = 'ACTIVITY'
    SOURCE_ADJUSTMENT = 'ADJUSTMENT'
    SOURCE_OPENING = 'OPENING'
    SOURCE_CHOICES = [
        (SOURCE_PURCHASE, 'Purchase'),
        (SOURCE_SALE, 'Sale'),
        (SOURCE_PRODUCTION, 'Production'),
        (SOURCE_ACTIVITY, 'Activity'),
        (SOURCE_ADJUSTMENT, 'Adjustment'),
        (SOURCE_OPENING, 'Opening'),
    ]

    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name='stock_movements')
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='stock_movements')
    direction = models.CharField(max_length=3, choices=DIRECTION_CHOICES)
    quantity = models.DecimalField(max_digits=10, decimal_places=4)

    # Financial tracking for each movement
    unit_cost = models.DecimalField(max_digits=10, decimal_places=4, default=0, help_text="Cost per unit at time of movement")
    total_value = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="quantity × unit_cost")

    source_type = models.CharField(max_length=20, choices=SOURCE_CHOICES)
    source_id = models.PositiveIntegerField(null=True, blank=True, help_text="ID of the Purchase, Sale, etc.")
    event_date = models.DateField(db_index=True)  # INDEXED FOR REPORTS
    notes = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'catalog_stock_movements'
        indexes = [
            models.Index(fields=['farm', 'event_date'], name='stockmove_farm_date_idx'),
            models.Index(fields=['item', 'direction'], name='stockmove_item_dir_idx'),
        ]
        ordering = ['-event_date', '-entry_timestamp']

    def __str__(self):
        return f"{self.direction} {self.quantity} {self.item.name} ({self.source_type})"

    def save(self, *args, **kwargs):
        """Always recompute total_value so it can never go stale."""
        quantity = Decimal(str(self.quantity or 0))
        unit_cost = Decimal(str(self.unit_cost or 0))
        self.total_value = (quantity * unit_cost).quantize(TWO_PLACES)
        super().save(*args, **kwargs)