from django.db import transaction
from django.utils import timezone
from .models import GroupOrder, Reservation
from apps.marketplace.models import BulkOffer

class GroupOrderService:
    
    @staticmethod
    @transaction.atomic
    def create_or_get_group_order(offer: BulkOffer) -> GroupOrder:
        """Ensure a GroupOrder exists for an active BulkOffer."""
        group_order, created = GroupOrder.objects.get_or_create(
            offer=offer,
            defaults={'deadline': offer.expiry_date}
        )
        return group_order

    @staticmethod
    @transaction.atomic
    def join_group_order(offer: BulkOffer, user, farm, quantity) -> Reservation:
        """
        Farmer joins a group order. Uses select_for_update to prevent race conditions 
        when multiple farmers try to join simultaneously.
        """
        # 1. Lock the GroupOrder row to prevent concurrent modification
        group_order, _ = GroupOrder.objects.select_for_update().get_or_create(offer=offer, defaults={'deadline': offer.expiry_date})

        # 2. Validate Status and Deadline
        if group_order.status == GroupOrder.StatusChoices.CANCELLED:
            raise ValueError("This group order has been cancelled.")
        if timezone.now() > group_order.deadline:
            raise ValueError("This group order has expired.")

        # 3. Capacity Check
        available_capacity = offer.target_quantity - group_order.reserved_quantity
        if quantity > available_capacity:
            raise ValueError(f"Only {available_capacity} units remaining in this group order.")

        # 4. Create or Update Reservation
        reservation, created = Reservation.objects.get_or_create(
            group_order=group_order,
            user=user,
            defaults={'farm': farm, 'quantity': quantity}
        )
        
        if not created:
            # If user already reserved, update quantity (adjusting totals)
            diff = quantity - reservation.quantity
            group_order.reserved_quantity += diff
            reservation.quantity = quantity
            reservation.save()
        else:
            group_order.reserved_quantity += quantity

        # 5. Check Threshold
        if group_order.reserved_quantity >= offer.min_threshold and group_order.status == GroupOrder.StatusChoices.OPEN:
            group_order.status = GroupOrder.StatusChoices.THRESHOLD_MET
        
        group_order.save()
        reservation.refresh_from_db()
        return reservation
