from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db.models import Sum, Count
from core.permissions import IsFarmMember
from core.reports import (
    parse_range, previous_period, trend_pct, period_meta, fill_series, breakdown,
)

from .models import Purchase, Sale, Expense
from .serializers import PurchaseSerializer, SaleSerializer, ExpenseSerializer, PaymentSerializer


class PurchaseListCreateView(generics.ListCreateAPIView):
    serializer_class = PurchaseSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return Purchase.objects.filter(farm_id=self.kwargs['farm_pk'], archived_at__isnull=True)

    def perform_create(self, serializer):
        serializer.save(farm_id=self.kwargs['farm_pk'], created_by=self.request.user)


class PurchaseRetrieveUpdateDestroyView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = PurchaseSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return Purchase.objects.filter(farm_id=self.kwargs['farm_pk'], archived_at__isnull=True)

    def perform_update(self, serializer):
        serializer.save(created_by=self.request.user)


class PurchaseArchiveView(APIView):
    """
    POST /api/farms/<farm_pk>/purchases/<pk>/archive/
    Soft-delete a purchase. If RECEIVED, reverses stock and weighted average cost.
    """
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def post(self, request, farm_pk, pk):
        from apps.catalog.models import StockMovement
        from core.models import AuditEvent

        purchase = get_object_or_404(Purchase, pk=pk, farm_id=farm_pk, archived_at__isnull=True)

        # Reverse stock if RECEIVED
        if purchase.receipt_status == 'RECEIVED':
            for line in purchase.lines.all():
                if line.item.is_stock_tracked:
                    line.item.remove_stock_value(line.quantity_in_base_units)
                
                StockMovement.objects.create(
                    farm_id=farm_pk,
                    item=line.item,
                    direction='OUT',
                    quantity=line.quantity_in_base_units,
                    unit_cost=line.cost_per_base_unit,
                    total_value=line.total,
                    source_type='PURCHASE',
                    source_id=purchase.id,
                    event_date=purchase.event_date,
                    created_by=request.user,
                    notes=f"Archived purchase #{purchase.id}"
                )

        purchase.archived_at = timezone.now()
        purchase.save()

        AuditEvent.objects.create(
            actor=request.user,
            farm_id=farm_pk,
            action="purchase_archived",
            details={"purchase_id": purchase.id, "total_amount": str(purchase.total_amount)}
        )

        return Response({"message": "Purchase archived successfully."})


class SaleListCreateView(generics.ListCreateAPIView):
    serializer_class = SaleSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return Sale.objects.filter(farm_id=self.kwargs['farm_pk'], archived_at__isnull=True)

    def perform_create(self, serializer):
        serializer.save(farm_id=self.kwargs['farm_pk'], created_by=self.request.user)


class SaleRetrieveUpdateDestroyView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = SaleSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return Sale.objects.filter(farm_id=self.kwargs['farm_pk'], archived_at__isnull=True)

    def perform_update(self, serializer):
        serializer.save(created_by=self.request.user)


class SaleArchiveView(APIView):
    """
    POST /api/farms/<farm_pk>/sales/<pk>/archive/
    Soft-delete a sale. Reverses stock (adds it back) and restores flock counts.
    """
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def post(self, request, farm_pk, pk):
        from apps.catalog.models import StockMovement
        from apps.operations.models import Flock
        from core.models import AuditEvent

        sale = get_object_or_404(Sale, pk=pk, farm_id=farm_pk, archived_at__isnull=True)

        # Reverse stock (add it back)
        for line in sale.lines.all():
            if line.item and line.item.is_stock_tracked:
                line.item.update_average_cost(line.quantity_in_base_units, line.total_cost)
            
            StockMovement.objects.create(
                farm_id=farm_pk,
                item=line.item,
                direction='IN',
                quantity=line.quantity_in_base_units,
                unit_cost=line.unit_cost_at_sale,
                total_value=line.total_cost,
                source_type='SALE',
                source_id=sale.id,
                event_date=sale.event_date,
                created_by=request.user,
                notes=f"Archived sale #{sale.id}"
            )

            # Reactivate flock if it was marked "Sold out"
            if line.flock and line.flock.status == 'Sold out':
                line.flock.status = 'Active'
                line.flock.save(update_fields=['status'])

        sale.archived_at = timezone.now()
        sale.save()

        AuditEvent.objects.create(
            actor=request.user,
            farm_id=farm_pk,
            action="sale_archived",
            details={"sale_id": sale.id, "total_amount": str(sale.total_amount)}
        )

        return Response({"message": "Sale archived successfully."})


class ExpenseListCreateView(generics.ListCreateAPIView):
    serializer_class = ExpenseSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return Expense.objects.filter(farm_id=self.kwargs['farm_pk'], archived_at__isnull=True)

    def perform_create(self, serializer):
        serializer.save(farm_id=self.kwargs['farm_pk'], created_by=self.request.user)


class ExpenseArchiveView(APIView):
    """
    POST /api/farms/<farm_pk>/expenses/<pk>/archive/
    Soft-delete an expense. No stock reversal needed.
    """
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def post(self, request, farm_pk, pk):
        from core.models import AuditEvent

        expense = get_object_or_404(Expense, pk=pk, farm_id=farm_pk, archived_at__isnull=True)
        expense.archived_at = timezone.now()
        expense.save()

        AuditEvent.objects.create(
            actor=request.user,
            farm_id=farm_pk,
            action="expense_archived",
            details={"expense_id": expense.id, "amount": str(expense.amount)}
        )

        return Response({"message": "Expense archived successfully."})


class PaymentCreateView(generics.CreateAPIView):
    serializer_class = PaymentSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def perform_create(self, serializer):
        serializer.save(
            farm_id=self.kwargs['farm_pk'],
            created_by=self.request.user,
            event_date=timezone.now().date()
        )


# --------------------------------------------------------------------------
# Report endpoints for the Records redesign
# --------------------------------------------------------------------------

class SalesStatsView(APIView):
    """Summary cards + trends for the Sales tab."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        prev_start, prev_end = previous_period(start_date, days)
        cur = Sale.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date, archived_at__isnull=True)
        prev = Sale.objects.filter(farm_id=farm_pk, event_date__gte=prev_start, event_date__lte=prev_end, archived_at__isnull=True)

        def agg(qs):
            d = qs.aggregate(
                revenue=Sum('total_amount'), paid=Sum('amount_paid'),
                outstanding=Sum('outstanding_balance'), count=Count('id'),
            )
            return {k: float(v or 0) for k, v in d.items()}

        c, p = agg(cur), agg(prev)
        avg_txn = (c['revenue'] / c['count']) if c['count'] else 0
        paid_rate = (c['paid'] / c['revenue'] * 100) if c['revenue'] else 0

        return Response({
            "summary": {
                "total_revenue": c['revenue'],
                "amount_paid": c['paid'],
                "outstanding": c['outstanding'],
                "transaction_count": int(c['count']),
                "avg_transaction": round(avg_txn, 2),
                "paid_rate": round(paid_rate, 1),
            },
            "trends": {
                "revenue": trend_pct(c['revenue'], p['revenue']),
                "paid": trend_pct(c['paid'], p['paid']),
                "outstanding": trend_pct(c['outstanding'], p['outstanding']),
                "count": trend_pct(c['count'], p['count']),
            },
            "period": period_meta(start_date, end_date, days, group_by),
        })


class SalesTrendView(APIView):
    """Daily revenue series for the Sales chart."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        qs = Sale.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date, archived_at__isnull=True)
        series = fill_series(qs, start_date, end_date, group_by, {
            "revenue": Sum('total_amount'),
            "paid": Sum('amount_paid'),
            "outstanding": Sum('outstanding_balance'),
        })
        return Response({"series": series, "period": period_meta(start_date, end_date, days, group_by)})


class SalesByCustomerView(APIView):
    """Top customers by revenue (donut chart)."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        qs = Sale.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date, archived_at__isnull=True)
        rows, total = breakdown(qs, 'party__name', 'total_amount')
        return Response({"breakdown": rows, "total": total,
                         "period": period_meta(start_date, end_date, days, group_by)})


class PurchaseStatsView(APIView):
    """Summary cards + trends for the Purchase tab."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        prev_start, prev_end = previous_period(start_date, days)
        cur = Purchase.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date, archived_at__isnull=True)
        prev = Purchase.objects.filter(farm_id=farm_pk, event_date__gte=prev_start, event_date__lte=prev_end, archived_at__isnull=True)

        def agg(qs):
            d = qs.aggregate(
                amount=Sum('total_amount'), paid=Sum('amount_paid'),
                outstanding=Sum('outstanding_balance'), count=Count('id'),
            )
            return {k: float(v or 0) for k, v in d.items()}

        c, p = agg(cur), agg(prev)
        return Response({
            "summary": {
                "total_amount": c['amount'],
                "amount_paid": c['paid'],
                "outstanding": c['outstanding'],
                "transaction_count": int(c['count']),
            },
            "trends": {
                "amount": trend_pct(c['amount'], p['amount']),
                "paid": trend_pct(c['paid'], p['paid']),
                "outstanding": trend_pct(c['outstanding'], p['outstanding']),
                "count": trend_pct(c['count'], p['count']),
            },
            "period": period_meta(start_date, end_date, days, group_by),
        })


class PurchaseTrendView(APIView):
    """Daily purchase spend series for the chart."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        qs = Purchase.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date, archived_at__isnull=True)
        series = fill_series(qs, start_date, end_date, group_by, {
            "amount": Sum('total_amount'),
            "paid": Sum('amount_paid'),
        })
        return Response({"series": series, "period": period_meta(start_date, end_date, days, group_by)})


class ExpenseStatsView(APIView):
    """Summary cards + trends for the Expense tab."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        prev_start, prev_end = previous_period(start_date, days)
        cur = Expense.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date, archived_at__isnull=True)
        prev = Expense.objects.filter(farm_id=farm_pk, event_date__gte=prev_start, event_date__lte=prev_end, archived_at__isnull=True)

        def agg(qs):
            d = qs.aggregate(
                amount=Sum('amount'), paid=Sum('amount_paid'),
                outstanding=Sum('outstanding_balance'), count=Count('id'),
            )
            return {k: float(v or 0) for k, v in d.items()}

        c, p = agg(cur), agg(prev)
        return Response({
            "summary": {
                "total_amount": c['amount'],
                "amount_paid": c['paid'],
                "outstanding": c['outstanding'],
                "transaction_count": int(c['count']),
            },
            "trends": {
                "amount": trend_pct(c['amount'], p['amount']),
                "paid": trend_pct(c['paid'], p['paid']),
                "outstanding": trend_pct(c['outstanding'], p['outstanding']),
                "count": trend_pct(c['count'], p['count']),
            },
            "period": period_meta(start_date, end_date, days, group_by),
        })


class ExpenseTrendView(APIView):
    """Daily expense series for the chart."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        qs = Expense.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date, archived_at__isnull=True)
        series = fill_series(qs, start_date, end_date, group_by, {
            "amount": Sum('amount'),
            "paid": Sum('amount_paid'),
        })
        return Response({"series": series, "period": period_meta(start_date, end_date, days, group_by)})


class ExpenseByCategoryView(APIView):
    """Expense split by category (donut chart)."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        qs = Expense.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date, archived_at__isnull=True)
        rows, total = breakdown(qs, 'category', 'amount')
        return Response({"breakdown": rows, "total": total,
                         "period": period_meta(start_date, end_date, days, group_by)})