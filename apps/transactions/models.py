from django.db import models
from apps.farms.models import Farm
from apps.catalog.models import Item, Party
from core.models import BaseModel


class Purchase(BaseModel):
    """Buying items (Feed, Chicks, Equipment) from a Supplier."""
    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name='purchases')
    party = models.ForeignKey(
        Party,
        on_delete=models.PROTECT,
        related_name='purchases',
        limit_choices_to={'party_type__in': ['SUPPLIER', 'BOTH']}
    )
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    outstanding_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    # Receipt Status
    receipt_status = models.CharField(
        max_length=20,
        choices=[('ORDERED', 'Ordered'), ('RECEIVED', 'Received')],
        default='RECEIVED'
    )

    # Track total cost for valuation
    total_cost_value = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Total cost for inventory valuation")

    notes = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'transactions_purchases'
        # Index added for Forecasting performance
        indexes = [models.Index(fields=['farm', 'event_date'], name='purchase_farm_date_idx')]
        ordering = ['-event_date']

    def __str__(self):
        return f"Purchase from {self.party.name} on {self.event_date}"


class PurchaseLine(models.Model):
    """Individual items within a Purchase."""
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name='lines')
    item = models.ForeignKey(Item, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)

    # Unit field
    unit = models.CharField(max_length=50, blank=True, null=True, help_text="e.g. Bag, Crate, Bottle")

    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    total = models.DecimalField(max_digits=12, decimal_places=2)

    # Track cost in base units for valuation
    quantity_in_base_units = models.DecimalField(max_digits=10, decimal_places=4, default=0, help_text="Quantity converted to base unit")
    cost_per_base_unit = models.DecimalField(max_digits=10, decimal_places=4, default=0, help_text="Cost per base unit for weighted average")

    class Meta:
        db_table = 'transactions_purchase_lines'


class Sale(BaseModel):
    """Selling items (Eggs, Spent Hens) to a Customer."""
    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name='sales')
    party = models.ForeignKey(
        Party,
        on_delete=models.PROTECT,
        related_name='sales',
        limit_choices_to={'party_type__in': ['CUSTOMER', 'BOTH']}
    )

    # Discount and Payment Tracking Fields
    discount_type = models.CharField(
        max_length=10,
        choices=[('PERCENT', 'Percentage'), ('FIXED', 'Fixed Amount')],
        default='FIXED'
    )
    discount_value = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    outstanding_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    # Financial tracking for profit/loss
    total_cost_of_goods = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Total COGS for this sale")
    gross_profit = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Revenue - COGS")

    notes = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'transactions_sales'
        # Index added for Forecasting performance
        indexes = [models.Index(fields=['farm', 'event_date'], name='sale_farm_date_idx')]
        ordering = ['-event_date']

    def __str__(self):
        return f"Sale to {self.party.name} on {self.event_date}"


class SaleLine(models.Model):
    """Individual items within a Sale."""
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name='lines')
    item = models.ForeignKey(Item, on_delete=models.PROTECT)

    # Link this line to a specific flock (Optional - used for selling birds)
    flock = models.ForeignKey('operations.Flock', on_delete=models.SET_NULL, null=True, blank=True, related_name='sales')

    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit = models.CharField(max_length=50, blank=True, null=True, help_text="e.g. Crate, Tray, Bag")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    total = models.DecimalField(max_digits=12, decimal_places=2)

    # Track cost at time of sale for profit calculation
    unit_cost_at_sale = models.DecimalField(max_digits=10, decimal_places=4, default=0, help_text="Weighted average cost at time of sale")
    total_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="COGS for this line")
    quantity_in_base_units = models.DecimalField(max_digits=10, decimal_places=4, default=0, help_text="Quantity in base units")

    class Meta:
        db_table = 'transactions_sale_lines'


class Expense(BaseModel):
    """Operational costs (Labor, Utilities, Transport)."""
    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name='expenses')
    party = models.ForeignKey(Party, on_delete=models.SET_NULL, null=True, blank=True, related_name='expenses')
    category = models.CharField(max_length=100, help_text="e.g., Labor, Utilities, Transport")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    outstanding_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notes = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'transactions_expenses'
        # Index added for Forecasting performance
        indexes = [models.Index(fields=['farm', 'event_date'], name='expense_farm_date_idx')]
        ordering = ['-event_date']

    def __str__(self):
        return f"Expense: {self.category} - {self.amount}"


class Payment(BaseModel):
    """
    Shared payment record linked to a Sale, Purchase, or Expense.
    Allows for partial payments and payment history tracking.
    """
    TRANSACTION_TYPES = [
        ('SALE', 'Sale'),
        ('PURCHASE', 'Purchase'),
        ('EXPENSE', 'Expense'),
    ]

    PAYMENT_METHODS = [
        ('CASH', 'Cash'),
        ('BANK_TRANSFER', 'Bank Transfer'),
        ('CARD', 'Card/POS'),
        ('MOBILE_MONEY', 'Mobile Money'),
    ]

    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name='payments')
    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPES)
    transaction_id = models.PositiveIntegerField(help_text="ID of the Sale, Purchase, or Expense")

    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHODS, default='CASH')

    reference = models.CharField(max_length=100, blank=True, null=True, help_text="Receipt number, bank ref, etc.")
    notes = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'transactions_payments'
        indexes = [models.Index(fields=['farm', 'transaction_type', 'transaction_id'], name='payment_farm_txn_idx')]
        ordering = ['-event_date']

    def __str__(self):
        return f"Payment of {self.amount} for {self.transaction_type} #{self.transaction_id}"