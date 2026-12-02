from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import generics, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Unit, Item, UnitConversion, Party, StockMovement
from .serializers import UnitSerializer, ItemSerializer, UnitConversionSerializer, PartySerializer, StockMovementSerializer
from core.permissions import IsFarmMember

FOUR_PLACES = Decimal('0.0001')
MAX_BASE_QUANTITY = Decimal('999999.9999')   # StockMovement.quantity is max_digits=10, decimal_places=4


# --- UNITS (Global) ---
class UnitListCreateView(generics.ListCreateAPIView):
    serializer_class = UnitSerializer
    permission_classes = [permissions.IsAuthenticated]
    queryset = Unit.objects.all()


# --- ITEMS LIST & CREATE (Farm-Scoped) ---
class ItemListCreateView(generics.ListCreateAPIView):
    serializer_class = ItemSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return Item.objects.filter(farm_id=self.kwargs['farm_pk'], is_active=True)

    def perform_create(self, serializer):
        serializer.save(farm_id=self.kwargs['farm_pk'])


# --- ITEM DETAIL: UPDATE & ARCHIVE (Farm-Scoped) ---
class ItemRetrieveUpdateDestroyView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ItemSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return Item.objects.filter(farm_id=self.kwargs['farm_pk'])

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save()


# --- UNIT CONVERSIONS (Item-Scoped) ---
class _ItemScopedMixin:
    """Resolves the item from the URL, scoped to the farm. 404 if it is not in this farm."""

    def get_item(self):
        if not hasattr(self, '_item'):
            self._item = get_object_or_404(
                Item.objects.select_related('base_unit'),
                pk=self.kwargs['item_pk'],
                farm_id=self.kwargs['farm_pk'],
            )
        return self._item

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if getattr(self, 'swagger_fake_view', False):
            return context
        context['item'] = self.get_item()
        return context


class UnitConversionListCreateView(_ItemScopedMixin, generics.ListCreateAPIView):
    serializer_class = UnitConversionSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return UnitConversion.objects.filter(
            item__farm_id=self.kwargs['farm_pk'],
            item_id=self.kwargs['item_pk']
        )

    def perform_create(self, serializer):
        serializer.save(item=self.get_item())


# --- UNIT CONVERSION DETAIL (Edit/Delete a single conversion) ---
class UnitConversionRetrieveUpdateDestroyView(_ItemScopedMixin, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = UnitConversionSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return UnitConversion.objects.filter(
            item__farm_id=self.kwargs['farm_pk'],
            item_id=self.kwargs['item_pk']
        )

    def perform_destroy(self, instance):
        instance.delete()


# --- PARTIES (Farm-Scoped) ---
class PartyListCreateView(generics.ListCreateAPIView):
    serializer_class = PartySerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return Party.objects.filter(farm_id=self.kwargs['farm_pk'])

    def perform_create(self, serializer):
        serializer.save(farm_id=self.kwargs['farm_pk'])


# --- STOCK MOVEMENTS (Item-Scoped) ---
class StockMovementListView(generics.ListAPIView):
    serializer_class = StockMovementSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return StockMovement.objects.filter(
            farm_id=self.kwargs['farm_pk'],
            item_id=self.kwargs['item_pk']
        ).order_by('-event_date', '-entry_timestamp')


# --- STOCK ADJUSTMENT (Loss, Theft, Discrepancy) ---
class StockAdjustmentView(APIView):
    """
    Records a direct stock adjustment without editing the original transaction.
    OUT: valued at the current average cost, and the item's stock value goes down.
    IN:  valued at the current average cost, so the average does not move
         and the item's stock value goes up by the same amount.
    """
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    VALID_REASONS = ('LOSS', 'THEFT', 'DISCREPANCY', 'DAMAGE', 'OTHER', 'MISTAKE')

    @staticmethod
    def _bad(field, message):
        return Response({field: [message]}, status=400)

    def post(self, request, farm_pk):
        data = request.data

        # Item 17: reason may be missing or null.
        raw_reason = data.get('reason')
        reason = str(raw_reason).strip().upper() if raw_reason else 'OTHER'
        if reason not in self.VALID_REASONS:
            return self._bad('reason', 'Invalid reason.')

        # Item 12: direction must be IN or OUT.
        raw_direction = data.get('direction')
        direction = str(raw_direction).strip().upper() if raw_direction else 'OUT'
        if direction not in ('IN', 'OUT'):
            return self._bad('direction', 'Direction must be IN or OUT.')

        raw_notes = data.get('notes')
        notes = str(raw_notes).strip() if raw_notes else ''

        # Item id
        item_id = data.get('item_id')
        if item_id in (None, ''):
            return self._bad('item_id', 'Item is required.')
        try:
            item_pk = int(item_id)
        except (TypeError, ValueError):
            return self._bad('item_id', 'Item id must be a number.')

        # Item 11: quantity as Decimal, never float.
        try:
            quantity = Decimal(str(data.get('quantity')))
            if not quantity.is_finite() or quantity <= 0:
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            return self._bad('quantity', 'Quantity must be a positive number.')

        # Item 13: parse the date and reject the future.
        raw_date = data.get('event_date')
        today = timezone.localdate()
        if raw_date in (None, ''):
            event_date = today
        else:
            try:
                event_date = parse_date(raw_date) if isinstance(raw_date, str) else None
            except ValueError:
                event_date = None
            if event_date is None:
                return self._bad('event_date', 'Enter a valid date (YYYY-MM-DD).')
            if event_date > today:
                return self._bad('event_date', 'Date cannot be in the future.')

        raw_unit = data.get('unit')
        if raw_unit not in (None, '') and not isinstance(raw_unit, str):
            return self._bad('unit', 'Unit must be a name.')

        # Item 18: everything below is one transaction, with the item row locked.
        with transaction.atomic():
            item = Item.objects.select_for_update().filter(pk=item_pk, farm_id=farm_pk).first()
            if item is None:
                return Response({"item_id": ["Item not found."]}, status=404)

            # Item 11: convert to base units. No blanket except.
            base_quantity = quantity
            if raw_unit:
                unit_obj = Unit.objects.filter(name__iexact=raw_unit.strip()).first()
                if unit_obj is None:
                    return self._bad('unit', 'Unknown unit.')
                if unit_obj.id != item.base_unit_id:
                    conversion = UnitConversion.objects.filter(item=item, unit=unit_obj).first()
                    if conversion is None:
                        return self._bad('unit', 'This item has no conversion for that unit.')
                    base_quantity = quantity * conversion.factor

            base_quantity = base_quantity.quantize(FOUR_PLACES)
            if base_quantity <= 0:
                return self._bad('quantity', 'Quantity is too small once converted to the base unit.')
            if base_quantity > MAX_BASE_QUANTITY:
                return self._bad('quantity', 'Quantity is too large.')

            # Item 15: no overdraw.
            if direction == 'OUT':
                stock = item.current_stock
                if base_quantity > stock:
                    return self._bad(
                        'quantity',
                        f'Cannot remove {base_quantity} {item.base_unit.name}. Only {stock} in stock.'
                    )

            # Item 14: value the movement and update the item's stock value.
            # Both calls must happen BEFORE the movement is created.
            if direction == 'OUT':
                unit_cost = item.remove_stock_value(base_quantity)
            else:
                unit_cost = item.current_average_cost
                item.update_average_cost(base_quantity, base_quantity * unit_cost)

            # Item 16: always ADJUSTMENT. The reason stays in the notes.
            StockMovement.objects.create(
                farm_id=farm_pk,
                item=item,
                direction=direction,
                quantity=base_quantity,
                unit_cost=unit_cost,
                source_type='ADJUSTMENT',
                source_id=None,
                event_date=event_date,
                created_by=request.user,
                notes=f"{reason}: {notes}" if notes else reason,
            )

            current_stock = item.current_stock

        return Response({
            "status": "ok",
            "message": f"Stock adjusted by {base_quantity} {item.base_unit.name}.",
            "direction": direction,
            "current_stock": current_stock,
            "total_stock_value": item.total_stock_value,
        }, status=201)