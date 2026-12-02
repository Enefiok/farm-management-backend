from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from rest_framework import serializers

from .models import Purchase, PurchaseLine, Sale, SaleLine, Expense, Payment

PAYABLE = {
    'SALE': (Sale, 'total_amount'),
    'PURCHASE': (Purchase, 'total_amount'),
    'EXPENSE': (Expense, 'amount'),
}


def _farm_pk(serializer):
    """Farm id from the URL. Fails closed if the serializer has no view."""
    view = serializer.context.get('view')
    farm_pk = view.kwargs.get('farm_pk') if view else None
    if farm_pk is None:
        raise serializers.ValidationError("Farm context is missing.")
    return int(farm_pk)


def _require_same_farm(obj, farm_pk, key, noun):
    if obj is not None and obj.farm_id != farm_pk:
        raise serializers.ValidationError({key: f"This {noun} does not belong to this farm."})


def _line_total(line):
    if line.get('total') is not None:
        return line['total']
    return line['quantity'] * line['unit_price']


def _check_paid_within_total(amount_paid, total):
    if amount_paid < 0:
        raise serializers.ValidationError({'amount_paid': 'Amount paid cannot be negative.'})
    if amount_paid > total:
        raise serializers.ValidationError(
            {'amount_paid': f'Amount paid ({amount_paid}) cannot exceed the total ({total}).'})


def _paid_from_payments(farm_pk, t_type, t_id):
    """Source of truth for what has been paid: the Payment rows."""
    return (Payment.objects
            .filter(farm_id=farm_pk, transaction_type=t_type, transaction_id=t_id)
            .aggregate(s=Sum('amount'))['s'] or Decimal('0'))


class PurchaseLineSerializer(serializers.ModelSerializer):
    quantity_in_base_units = serializers.DecimalField(max_digits=10, decimal_places=4, read_only=True)
    cost_per_base_unit = serializers.DecimalField(max_digits=10, decimal_places=4, read_only=True)

    class Meta:
        model = PurchaseLine
        fields = ['item', 'quantity', 'unit', 'unit_price', 'total', 'quantity_in_base_units', 'cost_per_base_unit']


class PurchaseSerializer(serializers.ModelSerializer):
    lines = PurchaseLineSerializer(many=True)
    payments = serializers.SerializerMethodField()
    payment_method = serializers.CharField(required=False, default='CASH', write_only=True)
    reference = serializers.CharField(required=False, default='', write_only=True)
    total_cost_value = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = Purchase
        fields = [
            'id', 'farm', 'party', 'event_date', 'classification',
            'total_amount', 'amount_paid', 'outstanding_balance',
            'receipt_status', 'payment_method', 'reference',
            'notes', 'lines', 'payments', 'entry_timestamp', 'created_by', 'total_cost_value'
        ]
        read_only_fields = ['id', 'farm', 'entry_timestamp', 'created_by', 'total_amount', 'outstanding_balance', 'total_cost_value']
        extra_kwargs = {'classification': {'read_only': True, 'default': 'LIVE'}}

    def get_payments(self, obj):
        payments = Payment.objects.filter(
            farm_id=obj.farm_id, transaction_type='PURCHASE', transaction_id=obj.id)
        return PaymentSerializer(payments, many=True).data

    def validate(self, attrs):
        farm_pk = _farm_pk(self)
        _require_same_farm(attrs.get('party'), farm_pk, 'party', 'party')
        lines = attrs.get('lines')
        for line in lines or []:
            _require_same_farm(line.get('item'), farm_pk, 'lines', 'item')

        if lines is None:
            total = self.instance.total_amount if self.instance else Decimal('0')
        else:
            total = sum((_line_total(l) for l in lines), Decimal('0'))
        amount_paid = attrs.get('amount_paid', getattr(self.instance, 'amount_paid', 0)) or 0
        _check_paid_within_total(amount_paid, total)
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        from apps.catalog.models import Unit, UnitConversion, StockMovement
        from core.models import AuditEvent

        request = self.context.get('request')
        lines_data = validated_data.pop('lines', [])
        amount_paid = validated_data.get('amount_paid', 0) or 0
        payment_method = validated_data.pop('payment_method', 'CASH')
        reference = validated_data.pop('reference', '')

        purchase = Purchase.objects.create(**validated_data)

        total_sum = Decimal('0')
        total_cost_value = Decimal('0')

        for line in lines_data:
            if 'total' not in line or line['total'] is None:
                line['total'] = line['quantity'] * line['unit_price']

            base_quantity = line['quantity']
            if line.get('unit'):
                try:
                    unit_obj = Unit.objects.filter(name__iexact=line['unit']).first()
                    if unit_obj:
                        conversion = UnitConversion.objects.get(item=line['item'], unit=unit_obj)
                        base_quantity = line['quantity'] * conversion.factor
                except (UnitConversion.DoesNotExist):
                    pass

            cost_per_base = line['total'] / base_quantity if base_quantity > 0 else Decimal('0')

            PurchaseLine.objects.create(
                purchase=purchase,
                quantity_in_base_units=base_quantity,
                cost_per_base_unit=cost_per_base,
                **line
            )

            total_sum += line['total']
            total_cost_value += line['total']

            if purchase.receipt_status == 'RECEIVED' and line['item'].is_stock_tracked:
                line['item'].update_average_cost(base_quantity, line['total'])

        purchase.total_amount = total_sum
        purchase.total_cost_value = total_cost_value
        purchase.amount_paid = amount_paid
        purchase.outstanding_balance = total_sum - amount_paid
        purchase.save()

        if amount_paid > 0:
            Payment.objects.create(
                farm_id=purchase.farm_id,
                transaction_type='PURCHASE',
                transaction_id=purchase.id,
                amount=amount_paid,
                payment_method=payment_method,
                reference=reference,
                event_date=purchase.event_date,
                created_by=request.user if request else purchase.created_by,
                notes='Initial payment at purchase creation'
            )

        if purchase.receipt_status == 'RECEIVED':
            for line in purchase.lines.all():
                StockMovement.objects.create(
                    farm_id=purchase.farm_id,
                    item=line.item,
                    direction='IN',
                    quantity=line.quantity_in_base_units,
                    unit_cost=line.cost_per_base_unit,
                    total_value=line.total,
                    source_type='PURCHASE',
                    source_id=purchase.id,
                    event_date=purchase.event_date,
                    created_by=request.user if request else purchase.created_by,
                    notes=f"Received from purchase #{purchase.id}"
                )

        if request and request.user:
            AuditEvent.objects.create(
                actor=request.user,
                farm=purchase.farm,
                action="purchase_created",
                details={"purchase_id": purchase.id, "total_amount": str(total_sum)}
            )

        return purchase

    @transaction.atomic
    def update(self, instance, validated_data):
        from apps.catalog.models import StockMovement, Unit, UnitConversion
        from core.models import AuditEvent

        request = self.context.get('request')
        old_receipt_status = instance.receipt_status

        # Item 19: If no lines are sent, don't reverse anything
        lines_data = validated_data.pop('lines', None)

        # Item 20: Only reverse stock if the old purchase was RECEIVED
        if lines_data and old_receipt_status == 'RECEIVED':
            old_lines = list(instance.lines.all())
            for old_line in old_lines:
                # Item 21: Properly undo the weighted average cost
                if old_line.item.is_stock_tracked:
                    old_line.item.remove_stock_value(old_line.quantity_in_base_units)

                StockMovement.objects.create(
                    farm_id=instance.farm_id,
                    item=old_line.item,
                    direction='OUT',
                    quantity=old_line.quantity_in_base_units,
                    unit_cost=old_line.cost_per_base_unit,
                    total_value=old_line.total,
                    source_type='PURCHASE',
                    source_id=instance.id,
                    event_date=instance.event_date,
                    created_by=request.user if request else instance.created_by,
                    notes=f"Reversed from purchase #{instance.id} adjustment"
                )
                old_line.delete()

        # Update basic purchase fields
        instance.event_date = validated_data.get('event_date', instance.event_date)
        instance.party = validated_data.get('party', instance.party)
        instance.notes = validated_data.get('notes', instance.notes)
        instance.receipt_status = validated_data.get('receipt_status', instance.receipt_status)

        total_sum = Decimal('0')
        total_cost_value = Decimal('0')

        # Item 19: Only process lines if they were sent
        if lines_data:
            for line in lines_data:
                if 'total' not in line or line['total'] is None:
                    line['total'] = line['quantity'] * line['unit_price']

                base_quantity = line['quantity']
                if line.get('unit'):
                    try:
                        unit_obj = Unit.objects.filter(name__iexact=line['unit']).first()
                        if unit_obj:
                            conversion = UnitConversion.objects.get(item=line['item'], unit=unit_obj)
                            base_quantity = line['quantity'] * conversion.factor
                    except (UnitConversion.DoesNotExist):
                        pass

                cost_per_base = line['total'] / base_quantity if base_quantity > 0 else Decimal('0')

                PurchaseLine.objects.create(
                    purchase=instance,
                    quantity_in_base_units=base_quantity,
                    cost_per_base_unit=cost_per_base,
                    **line
                )

                total_sum += line['total']
                total_cost_value += line['total']

                # Item 20: Only add stock if the new status is RECEIVED
                if instance.receipt_status == 'RECEIVED' and line['item'].is_stock_tracked:
                    line['item'].update_average_cost(base_quantity, line['total'])

                    StockMovement.objects.create(
                        farm_id=instance.farm_id,
                        item=line['item'],
                        direction='IN',
                        quantity=base_quantity,
                        unit_cost=cost_per_base,
                        total_value=line['total'],
                        source_type='PURCHASE',
                        source_id=instance.id,
                        event_date=instance.event_date,
                        created_by=request.user if request else instance.created_by,
                        notes=f"Updated purchase #{instance.id}"
                    )

        instance.total_amount = total_sum
        instance.total_cost_value = total_cost_value
        # Item 22: Recalculate amount_paid from Payment rows
        instance.amount_paid = _paid_from_payments(instance.farm_id, 'PURCHASE', instance.id)
        instance.outstanding_balance = total_sum - instance.amount_paid
        instance.save()

        if request and request.user:
            AuditEvent.objects.create(
                actor=request.user,
                farm=instance.farm,
                action="purchase_updated",
                details={"purchase_id": instance.id, "new_total": str(total_sum)}
            )

        return instance


class SaleLineSerializer(serializers.ModelSerializer):
    unit_cost_at_sale = serializers.DecimalField(max_digits=10, decimal_places=4, read_only=True)
    total_cost = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    quantity_in_base_units = serializers.DecimalField(max_digits=10, decimal_places=4, read_only=True)

    class Meta:
        model = SaleLine
        fields = ['item', 'quantity', 'unit', 'unit_price', 'total', 'flock', 'unit_cost_at_sale', 'total_cost', 'quantity_in_base_units']


class SaleSerializer(serializers.ModelSerializer):
    lines = SaleLineSerializer(many=True)
    payments = serializers.SerializerMethodField()
    payment_method = serializers.CharField(required=False, default='CASH', write_only=True)
    reference = serializers.CharField(required=False, default='', write_only=True)
    party_name = serializers.CharField(source='party.name', read_only=True)
    total_cost_of_goods = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    gross_profit = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = Sale
        fields = [
            'id', 'farm', 'party', 'party_name', 'event_date', 'classification',
            'discount_type', 'discount_value', 'total_amount',
            'amount_paid', 'outstanding_balance', 'payment_method', 'reference',
            'notes', 'lines', 'payments', 'entry_timestamp', 'created_by',
            'total_cost_of_goods', 'gross_profit'
        ]
        read_only_fields = ['id', 'farm', 'entry_timestamp', 'created_by', 'total_amount', 'outstanding_balance', 'total_cost_of_goods', 'gross_profit']
        extra_kwargs = {'classification': {'read_only': True, 'default': 'LIVE'}}

    def get_payments(self, obj):
        payments = Payment.objects.filter(
            farm_id=obj.farm_id, transaction_type='SALE', transaction_id=obj.id)
        return PaymentSerializer(payments, many=True).data

    def validate(self, attrs):
        farm_pk = _farm_pk(self)
        _require_same_farm(attrs.get('party'), farm_pk, 'party', 'party')
        lines = attrs.get('lines')
        for line in lines or []:
            _require_same_farm(line.get('item'), farm_pk, 'lines', 'item')
            _require_same_farm(line.get('flock'), farm_pk, 'lines', 'flock')

        d_type = attrs.get('discount_type', getattr(self.instance, 'discount_type', 'FIXED'))
        d_value = Decimal(attrs.get('discount_value', getattr(self.instance, 'discount_value', 0)) or 0)
        if d_value < 0:
            raise serializers.ValidationError({'discount_value': 'Discount cannot be negative.'})
        if d_type == 'PERCENT' and d_value > 100:
            raise serializers.ValidationError({'discount_value': 'A percentage discount cannot exceed 100.'})

        if lines is None:
            total = self.instance.total_amount if self.instance else Decimal('0')
        else:
            subtotal = sum((_line_total(l) for l in lines), Decimal('0'))
            discount = subtotal * (d_value / 100) if d_type == 'PERCENT' else d_value
            total = max(Decimal('0'), subtotal - discount)

        amount_paid = attrs.get('amount_paid', getattr(self.instance, 'amount_paid', 0)) or 0
        _check_paid_within_total(amount_paid, total)
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        from apps.catalog.models import StockMovement, Unit, UnitConversion
        from apps.operations.models import Flock
        from core.models import AuditEvent

        request = self.context.get('request')
        lines_data = validated_data.pop('lines', [])
        discount_type = validated_data.get('discount_type', 'FIXED')
        discount_value = validated_data.get('discount_value', 0) or 0
        amount_paid = validated_data.get('amount_paid', 0) or 0
        payment_method = validated_data.pop('payment_method', 'CASH')
        reference = validated_data.pop('reference', '')

        subtotal = Decimal('0')
        for line in lines_data:
            if 'total' not in line or line['total'] is None:
                line['total'] = line['quantity'] * line['unit_price']
            subtotal += line['total']

        if discount_type == 'PERCENT':
            discount_amount = subtotal * (discount_value / 100)
        else:
            discount_amount = discount_value

        final_total = max(Decimal('0'), subtotal - discount_amount)

        sale = Sale.objects.create(**validated_data)
        sale.total_amount = final_total
        sale.amount_paid = amount_paid
        sale.outstanding_balance = final_total - amount_paid
        sale.save()

        if amount_paid > 0:
            Payment.objects.create(
                farm_id=sale.farm_id,
                transaction_type='SALE',
                transaction_id=sale.id,
                amount=amount_paid,
                payment_method=payment_method,
                reference=reference,
                event_date=sale.event_date,
                created_by=request.user if request else sale.created_by,
                notes='Initial payment at sale creation'
            )

        total_cogs = Decimal('0')

        for line in lines_data:
            base_quantity = line['quantity']
            line_unit = line.get('unit', '')
            line_item = line.get('item')

            if line_unit and line_item:
                try:
                    unit_obj = Unit.objects.filter(name__iexact=line_unit).first()
                    if unit_obj:
                        conversion = UnitConversion.objects.get(item=line_item, unit=unit_obj)
                        base_quantity = line['quantity'] * conversion.factor
                except (UnitConversion.DoesNotExist):
                    pass

            unit_cost_at_sale = line_item.current_average_cost if line_item else Decimal('0')
            line_total_cost = base_quantity * unit_cost_at_sale
            total_cogs += line_total_cost

            sale_line = SaleLine.objects.create(
                sale=sale,
                unit_cost_at_sale=unit_cost_at_sale,
                total_cost=line_total_cost,
                quantity_in_base_units=base_quantity,
                **line
            )

            if line_item and line_item.is_stock_tracked:
                line_item.remove_stock_value(base_quantity)

                StockMovement.objects.create(
                    farm_id=sale.farm_id,
                    item=line_item,
                    direction='OUT',
                    quantity=base_quantity,
                    unit_cost=unit_cost_at_sale,
                    total_value=line_total_cost,
                    source_type='SALE',
                    source_id=sale.id,
                    event_date=sale.event_date,
                    created_by=request.user if request else sale.created_by,
                    notes=f"Sold in sale #{sale.id}"
                )

            # Item 24: flock is already a Flock object from the serializer
            flock = line.get('flock')
            if flock and isinstance(flock, Flock):
                if flock.current_count == 0:
                    flock.status = 'Sold out'
                    flock.save(update_fields=['status'])

        sale.total_cost_of_goods = total_cogs
        sale.gross_profit = sale.total_amount - total_cogs
        sale.save()

        if request and request.user:
            AuditEvent.objects.create(
                actor=request.user,
                farm=sale.farm,
                action="sale_created",
                details={"sale_id": sale.id, "total_amount": str(final_total)}
            )

        return sale

    @transaction.atomic
    def update(self, instance, validated_data):
        from apps.catalog.models import StockMovement, Unit, UnitConversion
        from apps.operations.models import Flock
        from core.models import AuditEvent

        request = self.context.get('request')

        # Item 19: If no lines are sent, don't reverse anything
        lines_data = validated_data.pop('lines', None)

        if lines_data:
            old_lines = list(instance.lines.all())
            for old_line in old_lines:
                # Restore stock and inventory value
                if old_line.item and old_line.item.is_stock_tracked:
                    old_line.item.update_average_cost(
                        old_line.quantity_in_base_units,
                        old_line.total_cost
                    )

                    StockMovement.objects.create(
                        farm_id=instance.farm_id,
                        item=old_line.item,
                        direction='IN',
                        quantity=old_line.quantity_in_base_units,
                        unit_cost=old_line.unit_cost_at_sale,
                        total_value=old_line.total_cost,
                        source_type='SALE',
                        source_id=instance.id,
                        event_date=instance.event_date,
                        created_by=request.user if request else instance.created_by,
                        notes=f"Reversed from sale #{instance.id} adjustment"
                    )

                # Item 23: Reactivate flock if it was marked "Sold out"
                if old_line.flock and old_line.flock.status == 'Sold out':
                    old_line.flock.status = 'Active'
                    old_line.flock.save(update_fields=['status'])

                old_line.delete()

        # Update basic sale fields
        instance.event_date = validated_data.get('event_date', instance.event_date)
        instance.party = validated_data.get('party', instance.party)
        instance.discount_type = validated_data.get('discount_type', instance.discount_type)
        instance.discount_value = validated_data.get('discount_value', instance.discount_value)
        instance.notes = validated_data.get('notes', instance.notes)

        total_cogs = Decimal('0')

        if lines_data:
            subtotal = Decimal('0')
            for line in lines_data:
                if 'total' not in line or line['total'] is None:
                    line['total'] = line['quantity'] * line['unit_price']
                subtotal += line['total']

            discount_type = instance.discount_type
            discount_value = instance.discount_value
            if discount_type == 'PERCENT':
                discount_amount = subtotal * (discount_value / 100)
            else:
                discount_amount = discount_value

            final_total = max(Decimal('0'), subtotal - discount_amount)
            instance.total_amount = final_total

            for line in lines_data:
                base_quantity = line['quantity']
                line_unit = line.get('unit', '')
                line_item = line.get('item')

                if line_unit and line_item:
                    try:
                        unit_obj = Unit.objects.filter(name__iexact=line_unit).first()
                        if unit_obj:
                            conversion = UnitConversion.objects.get(item=line_item, unit=unit_obj)
                            base_quantity = line['quantity'] * conversion.factor
                    except (UnitConversion.DoesNotExist):
                        pass

                unit_cost_at_sale = line_item.current_average_cost if line_item else Decimal('0')
                line_total_cost = base_quantity * unit_cost_at_sale
                total_cogs += line_total_cost

                SaleLine.objects.create(
                    sale=instance,
                    unit_cost_at_sale=unit_cost_at_sale,
                    total_cost=line_total_cost,
                    quantity_in_base_units=base_quantity,
                    **line
                )

                if line_item and line_item.is_stock_tracked:
                    line_item.remove_stock_value(base_quantity)

                    StockMovement.objects.create(
                        farm_id=instance.farm_id,
                        item=line_item,
                        direction='OUT',
                        quantity=base_quantity,
                        unit_cost=unit_cost_at_sale,
                        total_value=line_total_cost,
                        source_type='SALE',
                        source_id=instance.id,
                        event_date=instance.event_date,
                        created_by=request.user if request else instance.created_by,
                        notes=f"Updated sale #{instance.id}"
                    )

                # Item 24: flock is already a Flock object
                flock = line.get('flock')
                if flock and isinstance(flock, Flock):
                    if flock.current_count == 0:
                        flock.status = 'Sold out'
                        flock.save(update_fields=['status'])

        instance.total_cost_of_goods = total_cogs
        instance.gross_profit = instance.total_amount - total_cogs
        # Item 22: Recalculate amount_paid from Payment rows
        instance.amount_paid = _paid_from_payments(instance.farm_id, 'SALE', instance.id)
        instance.outstanding_balance = instance.total_amount - instance.amount_paid
        instance.save()

        if request and request.user:
            AuditEvent.objects.create(
                actor=request.user,
                farm=instance.farm,
                action="sale_updated",
                details={"sale_id": instance.id, "new_total": str(instance.total_amount)}
            )

        return instance


class ExpenseSerializer(serializers.ModelSerializer):
    category = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    payments = serializers.SerializerMethodField()
    payment_method = serializers.CharField(required=False, default='CASH', write_only=True)
    reference = serializers.CharField(required=False, default='', write_only=True)

    class Meta:
        model = Expense
        fields = [
            'id', 'farm', 'party', 'category', 'amount', 'event_date', 'classification',
            'amount_paid', 'outstanding_balance', 'payment_method', 'reference',
            'notes', 'payments', 'entry_timestamp', 'created_by'
        ]
        read_only_fields = ['id', 'farm', 'entry_timestamp', 'created_by', 'outstanding_balance']
        extra_kwargs = {'classification': {'read_only': True, 'default': 'LIVE'}}

    def get_payments(self, obj):
        payments = Payment.objects.filter(
            farm_id=obj.farm_id, transaction_type='EXPENSE', transaction_id=obj.id)
        return PaymentSerializer(payments, many=True).data

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("Amount must be greater than zero.")
        return value

    def validate(self, attrs):
        farm_pk = _farm_pk(self)
        _require_same_farm(attrs.get('party'), farm_pk, 'party', 'party')
        amount = attrs.get('amount', getattr(self.instance, 'amount', None))
        amount_paid = attrs.get('amount_paid', getattr(self.instance, 'amount_paid', 0)) or 0
        if amount is not None:
            _check_paid_within_total(amount_paid, amount)
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        from core.models import AuditEvent

        request = self.context.get('request')
        amount_paid = validated_data.get('amount_paid', 0) or 0
        payment_method = validated_data.pop('payment_method', 'CASH')
        reference = validated_data.pop('reference', '')

        expense = Expense.objects.create(**validated_data)
        expense.amount_paid = amount_paid
        expense.outstanding_balance = expense.amount - amount_paid
        expense.save()

        if amount_paid > 0:
            Payment.objects.create(
                farm_id=expense.farm_id,
                transaction_type='EXPENSE',
                transaction_id=expense.id,
                amount=amount_paid,
                payment_method=payment_method,
                reference=reference,
                event_date=expense.event_date,
                created_by=request.user if request else expense.created_by,
                notes='Initial payment at expense creation'
            )

        if request and request.user:
            AuditEvent.objects.create(
                actor=request.user,
                farm=expense.farm,
                action="expense_created",
                details={"expense_id": expense.id, "amount": str(expense.amount)}
            )

        return expense


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = [
            'id', 'transaction_type', 'transaction_id', 'amount',
            'payment_method', 'reference', 'notes', 'event_date',
            'entry_timestamp', 'created_by'
        ]
        read_only_fields = ['entry_timestamp', 'created_by']

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("Payment amount must be greater than zero.")
        return value

    def _load_and_check(self, farm_pk, t_type, t_id, amount, lock=False):
        if t_type not in PAYABLE:
            raise serializers.ValidationError({'transaction_type': 'Unsupported transaction type.'})
        model, total_field = PAYABLE[t_type]
        qs = model.objects.filter(pk=t_id, farm_id=farm_pk)
        if lock:
            qs = qs.select_for_update()
        obj = qs.first()
        if obj is None:
            raise serializers.ValidationError({'transaction_id': 'No such record on this farm.'})

        total = getattr(obj, total_field)
        already = _paid_from_payments(farm_pk, t_type, t_id)
        remaining = total - already
        if amount > remaining:
            raise serializers.ValidationError(
                {'amount': f'Payment of {amount} exceeds the outstanding balance of {remaining}.'})
        return obj, total, already

    def validate(self, attrs):
        self._load_and_check(
            _farm_pk(self), attrs['transaction_type'], attrs['transaction_id'], attrs['amount'])
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        from core.models import AuditEvent

        request = self.context.get('request')
        farm_pk = _farm_pk(self)
        t_type = validated_data['transaction_type']
        t_id = validated_data['transaction_id']
        amount = validated_data['amount']

        obj, total, already = self._load_and_check(farm_pk, t_type, t_id, amount, lock=True)

        payment = Payment.objects.create(**validated_data)

        paid = already + amount
        obj.amount_paid = paid
        obj.outstanding_balance = total - paid
        obj.save(update_fields=['amount_paid', 'outstanding_balance'])

        if request and request.user:
            AuditEvent.objects.create(
                actor=request.user,
                farm_id=farm_pk,
                action="payment_created",
                details={"payment_id": payment.id, "amount": str(amount), "transaction_type": t_type, "transaction_id": t_id}
            )

        return payment