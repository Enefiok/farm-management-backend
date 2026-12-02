from django.db import models
from django.conf import settings
from apps.marketplace.models import BulkOffer

class GroupOrder(models.Model):
    """
    Tracks the collective progress of a Bulk Offer. 
    Multiple farmers reserve against this single order.
    """
    class StatusChoices(models.TextChoices):
        OPEN = 'OPEN', 'Open'
        THRESHOLD_MET = 'THRESHOLD_MET', 'Threshold Met'
        FULFILLED = 'FULFILLED', 'Fulfilled'
        CANCELLED = 'CANCELLED', 'Cancelled'

    offer = models.OneToOneField(BulkOffer, on_delete=models.CASCADE, related_name='group_order')
    reserved_quantity = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    paid_quantity = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    fulfilled_quantity = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    
    status = models.CharField(max_length=20, choices=StatusChoices.choices, default=StatusChoices.OPEN)
    deadline = models.DateTimeField() # When the offer expires or must be fulfilled by
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'group_orders'

    def __str__(self):
        return f"Group Order for {self.offer.listing.product.name} ({self.status})"


class Reservation(models.Model):
    """
    A farmer's commitment to buy a specific quantity from a Group Order.
    """
    class StatusChoices(models.TextChoices):
        RESERVED = 'RESERVED', 'Reserved'
        PAID = 'PAID', 'Paid'
        RECEIVED = 'RECEIVED', 'Received'
        CANCELLED = 'CANCELLED', 'Cancelled'

    group_order = models.ForeignKey(GroupOrder, on_delete=models.CASCADE, related_name='reservations')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='reservations')
    farm = models.ForeignKey('farms.Farm', on_delete=models.CASCADE, related_name='reservations') # Link to the specific farm buying
    quantity = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=20, choices=StatusChoices.choices, default=StatusChoices.RESERVED)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'group_reservations'
        # Prevent a user from reserving twice on the same order
        unique_together = ('group_order', 'user') 

    def __str__(self):
        return f"{self.user.email} reserved {self.quantity} in Order {self.group_order.id}"


class FulfilmentRecord(models.Model):
    """
    Tracks the physical delivery and receipt of goods for a Group Order.
    """
    group_order = models.ForeignKey(GroupOrder, on_delete=models.CASCADE, related_name='fulfilments')
    delivery_date = models.DateField()
    quantity_delivered = models.DecimalField(max_digits=12, decimal_places=2)
    notes = models.TextField(blank=True, null=True)
    is_disputed = models.BooleanField(default=False)
    dispute_reason = models.TextField(blank=True, null=True)
    
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'group_fulfilments'