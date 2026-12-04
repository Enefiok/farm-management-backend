from rest_framework import serializers
from .models import Flock, ProductionRecord, FarmActivity


class FlockSerializer(serializers.ModelSerializer):
    current_count = serializers.IntegerField(read_only=True)
    mortality_rate = serializers.FloatField(read_only=True)
    created_by_name = serializers.CharField(source='created_by.full_name', read_only=True, default='')

    class Meta:
        model = Flock
        fields = [
            'id', 'identifier', 'breed', 'arrival_date', 'age_at_arrival',
            'initial_count', 'acquisition_cost', 'current_count', 'mortality_rate',
            'stage', 'status', 'created_at', 'created_by_name'
        ]
        read_only_fields = ['created_at', 'current_count', 'mortality_rate', 'created_by_name']

    def _get_farm_pk(self):
        view = self.context.get('view')
        return view.kwargs.get('farm_pk') if view else None

    def validate_identifier(self, value):
        farm_pk = self._get_farm_pk()
        if farm_pk and Flock.objects.filter(
            farm_id=farm_pk, identifier__iexact=value
        ).exclude(pk=self.instance.pk if self.instance else None).exists():
            raise serializers.ValidationError("A flock with this identifier already exists on this farm.")
        return value


class ProductionRecordSerializer(serializers.ModelSerializer):
    entry_timestamp = serializers.DateTimeField(read_only=True)
    created_by_name = serializers.CharField(source='created_by.full_name', read_only=True, default='')
    unit_collected = serializers.CharField(write_only=True, required=False, default='Egg')
    unit_damaged = serializers.CharField(write_only=True, required=False, default='Egg')

    # Financial fields for production cost
    production_cost = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    cost_per_unit = serializers.DecimalField(max_digits=10, decimal_places=4, read_only=True)

    class Meta:
        model = ProductionRecord
        fields = [
            'id', 'flock', 'item', 'quantity_collected', 'quantity_damaged',
            'quantity_saleable', 'unit', 'notes', 'event_date', 'classification',
            'entry_timestamp', 'created_by_name', 'unit_collected', 'unit_damaged',
            'production_cost', 'cost_per_unit'
        ]
        read_only_fields = ['quantity_saleable', 'entry_timestamp', 'created_by_name',
                            'production_cost', 'cost_per_unit']

    def _get_farm_pk(self):
        view = self.context.get('view')
        return view.kwargs.get('farm_pk') if view else None

    def validate_flock(self, value):
        farm_pk = self._get_farm_pk()
        if value and farm_pk and value.farm_id != farm_pk:
            raise serializers.ValidationError("This flock does not belong to the specified farm.")
        return value

    def validate_item(self, value):
        farm_pk = self._get_farm_pk()
        if value and farm_pk and value.farm_id != farm_pk:
            raise serializers.ValidationError("This item does not belong to the specified farm.")
        return value

    def validate(self, data):
        item = data.get('item', self.instance.item if self.instance else None)
        if not item:
            return data

        unit_collected_str = data.get('unit_collected', 'Egg')
        unit_damaged_str = data.get('unit_damaged', 'Egg')
        collected_raw = data.get('quantity_collected', 0)
        damaged_raw = data.get('quantity_damaged', 0)

        def to_base(qty, unit_name):
            if not unit_name or unit_name == item.base_unit.name:
                return qty
            try:
                from apps.catalog.models import Unit, UnitConversion
                unit_obj = Unit.objects.filter(name__iexact=unit_name).first()
                if unit_obj:
                    conv = UnitConversion.objects.get(item=item, unit=unit_obj)
                    return qty * conv.factor
            except Exception:
                pass
            return qty

        base_collected = to_base(collected_raw, unit_collected_str)
        base_damaged = to_base(damaged_raw, unit_damaged_str)

        if base_damaged > base_collected:
            raise serializers.ValidationError({"quantity_damaged": "Damaged amount cannot exceed collected amount."})

        data['quantity_collected'] = base_collected
        data['quantity_damaged'] = base_damaged
        data['quantity_saleable'] = base_collected - base_damaged
        data['unit'] = item.base_unit.name

        data.pop('unit_collected', None)
        data.pop('unit_damaged', None)

        return data

    def create(self, validated_data):
        if not validated_data.get('item'):
            from apps.catalog.models import Item
            egg_item = Item.objects.filter(
                farm_id=validated_data.get('farm_id'),
                category='EGG',
                is_active=True
            ).first()
            if egg_item:
                validated_data['item'] = egg_item

        record = ProductionRecord.objects.create(**validated_data)

        if record.item and record.item.is_stock_tracked:
            from apps.catalog.models import StockMovement
            unit_cost = record.item.current_average_cost
            total_value = record.quantity_saleable * unit_cost

            StockMovement.objects.create(
                farm_id=record.farm_id,
                item=record.item,
                direction='IN',
                quantity=record.quantity_saleable,
                unit_cost=unit_cost,
                total_value=total_value,
                source_type='PRODUCTION',
                source_id=record.id,
                event_date=record.event_date,
                created_by=record.created_by,
                notes=f"Egg production recorded: {record.quantity_saleable} {record.unit}"
            )

            record.production_cost = total_value
            record.cost_per_unit = unit_cost if record.quantity_saleable > 0 else 0
            record.save()

        return record

    def update(self, instance, validated_data):
        from apps.catalog.models import StockMovement, Unit, UnitConversion

        # 1. Reverse the old stock movement (subtract stock)
        if instance.item and instance.item.is_stock_tracked:
            StockMovement.objects.create(
                farm_id=instance.farm_id,
                item=instance.item,
                direction='OUT',
                quantity=instance.quantity_saleable,
                unit_cost=instance.item.current_average_cost,
                total_value=instance.quantity_saleable * instance.item.current_average_cost,
                source_type='PRODUCTION',
                source_id=instance.id,
                event_date=instance.event_date,
                created_by=instance.created_by,
                notes=f"Reversed from production #{instance.id} adjustment"
            )

        # 2. Update basic production fields
        instance.event_date = validated_data.get('event_date', instance.event_date)
        instance.flock = validated_data.get('flock', instance.flock)
        instance.notes = validated_data.get('notes', instance.notes)

        item = validated_data.get('item', instance.item)
        unit_collected_str = validated_data.pop('unit_collected', 'Egg')
        unit_damaged_str = validated_data.pop('unit_damaged', 'Egg')
        collected_raw = validated_data.get('quantity_collected', instance.quantity_collected)
        damaged_raw = validated_data.get('quantity_damaged', instance.quantity_damaged)

        def to_base(qty, unit_name):
            if not unit_name or unit_name == item.base_unit.name:
                return qty
            try:
                unit_obj = Unit.objects.filter(name__iexact=unit_name).first()
                if unit_obj:
                    conv = UnitConversion.objects.get(item=item, unit=unit_obj)
                    return qty * conv.factor
            except Exception:
                pass
            return qty

        base_collected = to_base(collected_raw, unit_collected_str)
        base_damaged = to_base(damaged_raw, unit_damaged_str)

        instance.quantity_collected = base_collected
        instance.quantity_damaged = base_damaged
        instance.quantity_saleable = max(0, base_collected - base_damaged)
        instance.unit = item.base_unit.name

        instance.save()

        # 3. Create new stock movement (add stock)
        if instance.item and instance.item.is_stock_tracked:
            unit_cost = instance.item.current_average_cost
            total_value = instance.quantity_saleable * unit_cost

            StockMovement.objects.create(
                farm_id=instance.farm_id,
                item=instance.item,
                direction='IN',
                quantity=instance.quantity_saleable,
                unit_cost=unit_cost,
                total_value=total_value,
                source_type='PRODUCTION',
                source_id=instance.id,
                event_date=instance.event_date,
                created_by=instance.created_by,
                notes=f"Updated production #{instance.id}"
            )

            instance.production_cost = total_value
            instance.cost_per_unit = unit_cost if instance.quantity_saleable > 0 else 0
            instance.save()

        return instance


class FarmActivitySerializer(serializers.ModelSerializer):
    entry_timestamp = serializers.DateTimeField(read_only=True)
    created_by_name = serializers.CharField(source='created_by.full_name', read_only=True, default='')

    # Financial fields for activity cost
    unit_cost_at_consumption = serializers.DecimalField(max_digits=10, decimal_places=4, read_only=True)
    total_cost = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    # Human-readable item name and the item's base unit, so the frontend
    # table can show "25 Kilogram" instead of "25 Bag" when the stored quantity
    # is already in the base unit.
    item_name = serializers.SerializerMethodField()
    unit_name = serializers.SerializerMethodField()

    class Meta:
        model = FarmActivity
        fields = [
            'id', 'flock', 'activity_type', 'item', 'quantity', 'notes',
            'event_date', 'classification', 'entry_timestamp', 'created_by_name',
            'unit_cost_at_consumption', 'total_cost',
            'item_name', 'unit_name',
        ]
        read_only_fields = [
            'entry_timestamp', 'created_by_name',
            'unit_cost_at_consumption', 'total_cost',
            'item_name', 'unit_name',
        ]

    def get_item_name(self, obj):
        return obj.item.name if obj.item else ""

    def get_unit_name(self, obj):
        return obj.item.base_unit.name if obj.item else ""

    def _get_farm_pk(self):
        view = self.context.get('view')
        return view.kwargs.get('farm_pk') if view else None

    def validate_flock(self, value):
        farm_pk = self._get_farm_pk()
        if value and farm_pk and value.farm_id != farm_pk:
            raise serializers.ValidationError("This flock does not belong to the specified farm.")
        return value

    def validate_item(self, value):
        farm_pk = self._get_farm_pk()
        if value and farm_pk and hasattr(value, 'farm_id') and value.farm_id != farm_pk:
            raise serializers.ValidationError("This item does not belong to the specified farm.")
        return value

    def validate(self, data):
        if data.get('activity_type') == 'MORTALITY' and data.get('flock') and data.get('quantity'):
            current = data['flock'].current_count
            if data['quantity'] > current:
                raise serializers.ValidationError({
                    "quantity": f"Mortality quantity ({data['quantity']}) cannot exceed current flock count ({current})."
                })
        return data

    def create(self, validated_data):
        record = FarmActivity.objects.create(**validated_data)

        # UPDATED: Added 'VACCINATION' to the list so vaccines also deduct stock and record cost.
        if record.item and record.item.is_stock_tracked and record.activity_type in ['FEED_CONSUMPTION', 'MEDICATION', 'VACCINATION']:
            from apps.catalog.models import StockMovement

            unit_cost = record.item.current_average_cost
            total_cost = record.quantity * unit_cost

            StockMovement.objects.create(
                farm_id=record.farm_id,
                item=record.item,
                direction='OUT',
                quantity=record.quantity,
                unit_cost=unit_cost,
                total_value=total_cost,
                source_type='ACTIVITY',
                source_id=record.id,
                event_date=record.event_date,
                created_by=record.created_by,
                notes=f"Farm activity: {record.get_activity_type_display()}"
            )

            record.unit_cost_at_consumption = unit_cost
            record.total_cost = total_cost
            record.save()

        return record