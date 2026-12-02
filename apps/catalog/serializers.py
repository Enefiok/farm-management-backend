from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from .models import Unit, Item, UnitConversion, Party, StockMovement


def _farm_pk_from_context(context):
    """Farm id from the URL (view.kwargs['farm_pk']). Fails closed if missing."""
    view = context.get('view')
    farm_pk = view.kwargs.get('farm_pk') if view is not None else None
    if farm_pk is None:
        raise serializers.ValidationError("Farm could not be determined for this request.")
    return farm_pk


class UnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = Unit
        fields = ['id', 'name', 'abbreviation']


class UnitConversionSerializer(serializers.ModelSerializer):
    unit_name = serializers.CharField(source='unit.name', read_only=True)

    class Meta:
        model = UnitConversion
        fields = ['id', 'unit', 'unit_name', 'factor', 'is_base']

    def _get_item(self):
        """The item this conversion belongs to, scoped to the farm in the URL."""
        if self.instance is not None and not isinstance(self.instance, (list, tuple)):
            return self.instance.item

        item = self.context.get('item')
        if item is not None:
            return item

        view = self.context.get('view')
        kwargs = view.kwargs if view is not None else {}
        item = Item.objects.filter(
            pk=kwargs.get('item_pk'),
            farm_id=kwargs.get('farm_pk'),
        ).select_related('base_unit').first()
        if item is None:
            raise serializers.ValidationError("Item not found in this farm.")
        return item

    def validate_factor(self, value):
        # Item 32: factor must be greater than 0.
        if value <= 0:
            raise serializers.ValidationError("Factor must be greater than 0.")
        return value

    def validate(self, attrs):
        item = self._get_item()

        # Support partial updates (PATCH): fall back to the stored values.
        unit = attrs.get('unit', getattr(self.instance, 'unit', None))
        factor = attrs.get('factor', getattr(self.instance, 'factor', None))
        is_base = attrs.get('is_base', getattr(self.instance, 'is_base', False))
        current_pk = self.instance.pk if self.instance is not None else None

        # Item 31: duplicate (item, unit) would otherwise be a 500 from the database.
        # Compared by name, case-insensitive, so "Bag" and "bag" count as the same unit.
        duplicate = UnitConversion.objects.filter(
            item=item, unit__name__iexact=unit.name
        ).exclude(pk=current_pk)
        if duplicate.exists():
            raise serializers.ValidationError(
                {"unit": "This item already has a conversion for that unit."}
            )

        # Item 32: the base unit always converts at exactly 1.
        if unit.pk == item.base_unit_id and factor != Decimal('1'):
            raise serializers.ValidationError(
                {"factor": "The factor for the item's base unit must be 1."}
            )

        if is_base:
            if unit.pk != item.base_unit_id:
                raise serializers.ValidationError(
                    {"is_base": "Only the item's base unit can be marked as base."}
                )
            if factor != Decimal('1'):
                raise serializers.ValidationError(
                    {"factor": "A base conversion must have a factor of 1."}
                )
            # Item 32: only one is_base=True row per item.
            other_base = UnitConversion.objects.filter(item=item, is_base=True).exclude(pk=current_pk)
            if other_base.exists():
                raise serializers.ValidationError(
                    {"is_base": "This item already has a base conversion."}
                )

        return attrs


class ItemSerializer(serializers.ModelSerializer):
    base_unit_name = serializers.CharField(source='base_unit.name', read_only=True)
    conversions = UnitConversionSerializer(many=True, read_only=True)
    current_stock = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    # Financial tracking fields
    current_average_cost = serializers.DecimalField(max_digits=10, decimal_places=4, read_only=True)
    total_stock_value = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    last_cost_update = serializers.DateTimeField(read_only=True)

    initial_stock = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, write_only=True,
        default=Decimal('0'), min_value=Decimal('0')
    )
    # Item 34: cost per base unit of the opening stock.
    initial_unit_cost = serializers.DecimalField(
        max_digits=10, decimal_places=4, required=False, write_only=True,
        default=Decimal('0'), min_value=Decimal('0')
    )

    class Meta:
        model = Item
        fields = [
            'id', 'name', 'category', 'base_unit', 'base_unit_name',
            'is_stock_tracked', 'is_active', 'current_stock', 'conversions',
            'initial_stock', 'initial_unit_cost', 'created_at',
            'current_average_cost', 'total_stock_value', 'last_cost_update'
        ]
        read_only_fields = [
            'created_at', 'current_stock', 'current_average_cost',
            'total_stock_value', 'last_cost_update'
        ]

    def validate_name(self, value):
        # Item 31: farm is not a serializer field, so DRF skips the unique_together
        # check and the database raises IntegrityError (500). Check it here instead,
        # case-insensitive and scoped to the farm in the URL.
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Name cannot be blank.")

        farm_pk = _farm_pk_from_context(self.context)
        duplicate = Item.objects.filter(farm_id=farm_pk, name__iexact=value)
        if self.instance is not None:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if duplicate.exists():
            raise serializers.ValidationError("An item with this name already exists in this farm.")
        return value

    def validate_base_unit(self, value):
        instance = self.instance
        if instance is not None and instance.base_unit_id != value.pk:
            from apps.transactions.models import PurchaseLine, SaleLine
            from apps.operations.models import ProductionRecord, FarmActivity

            # Item 30: StockMovement counts too (opening stock and adjustments are use).
            is_used = (
                StockMovement.objects.filter(item=instance).exists() or
                PurchaseLine.objects.filter(item=instance).exists() or
                SaleLine.objects.filter(item=instance).exists() or
                ProductionRecord.objects.filter(item=instance).exists() or
                FarmActivity.objects.filter(item=instance).exists()
            )
            if is_used:
                raise serializers.ValidationError(
                    "Cannot change the Base Unit of an item that has already been used in transactions "
                    "or has stock movements. Create a new item instead."
                )

            # Item 30: conversion factors depend on the base unit.
            if UnitConversion.objects.filter(item=instance).exists():
                raise serializers.ValidationError(
                    "Cannot change the Base Unit of an item that has unit conversions. "
                    "Remove the conversions first."
                )
        return value

    @transaction.atomic
    def create(self, validated_data):
        initial_stock = validated_data.pop('initial_stock', Decimal('0'))
        initial_unit_cost = validated_data.pop('initial_unit_cost', Decimal('0'))

        item = Item.objects.create(**validated_data)

        if initial_stock > 0:
            request = self.context.get('request')

            # Item 34: the opening stock carries a cost, and the item's average cost
            # and stock value start from it. Without this, later purchases dilute
            # the average because the opening quantity counted at zero value.
            if initial_unit_cost > 0:
                item.current_average_cost = initial_unit_cost.quantize(Decimal('0.0001'))
                item.total_stock_value = (initial_stock * initial_unit_cost).quantize(Decimal('0.01'))
                item.last_cost_update = timezone.now()
                item.save(update_fields=['current_average_cost', 'total_stock_value', 'last_cost_update'])

            StockMovement.objects.create(
                farm_id=item.farm_id,
                item=item,
                direction='IN',
                quantity=initial_stock,
                unit_cost=initial_unit_cost,
                total_value=(initial_stock * initial_unit_cost).quantize(Decimal('0.01')),
                source_type='OPENING',
                source_id=item.id,
                event_date=timezone.now().date(),
                created_by=request.user if request else None,
                notes="Initial stock when item was created"
            )

        return item

    def update(self, instance, validated_data):
        validated_data.pop('initial_stock', None)
        validated_data.pop('initial_unit_cost', None)
        return super().update(instance, validated_data)


class PartySerializer(serializers.ModelSerializer):
    class Meta:
        model = Party
        fields = ['id', 'name', 'party_type', 'phone', 'email', 'created_at']
        read_only_fields = ['created_at']


class StockMovementSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source='item.name', read_only=True)
    created_by_name = serializers.CharField(source='created_by.full_name', read_only=True, default='')

    unit_cost = serializers.DecimalField(max_digits=10, decimal_places=4, read_only=True)
    total_value = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = StockMovement
        fields = [
            'id', 'item', 'item_name', 'direction', 'quantity', 'source_type',
            'source_id', 'event_date', 'notes', 'entry_timestamp', 'created_by_name',
            'unit_cost', 'total_value'
        ]
        read_only_fields = ['entry_timestamp', 'created_by_name', 'unit_cost', 'total_value']