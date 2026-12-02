from rest_framework import generics, permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db.models import Sum, Count
from django.utils import timezone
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
        return Purchase.objects.filter(farm_id=self.kwargs['farm_pk'])

    def perform_create(self, serializer):
        serializer.save(farm_id=self.kwargs['farm_pk'], created_by=self.request.user)


class PurchaseRetrieveUpdateDestroyView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = PurchaseSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return Purchase.objects.filter(farm_id=self.kwargs['farm_pk'])

    def perform_update(self, serializer):
        serializer.save(created_by=self.request.user)


class SaleListCreateView(generics.ListCreateAPIView):
    serializer_class = SaleSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return Sale.objects.filter(farm_id=self.kwargs['farm_pk'])

    def perform_create(self, serializer):
        serializer.save(farm_id=self.kwargs['farm_pk'], created_by=self.request.user)


class SaleRetrieveUpdateDestroyView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = SaleSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return Sale.objects.filter(farm_id=self.kwargs['farm_pk'])

    def perform_update(self, serializer):
        serializer.save(created_by=self.request.user)


class ExpenseListCreateView(generics.ListCreateAPIView):
    serializer_class = ExpenseSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return Expense.objects.filter(farm_id=self.kwargs['farm_pk'])

    def perform_create(self, serializer):
        serializer.save(farm_id=self.kwargs['farm_pk'], created_by=self.request.user)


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
# NEW: Report endpoints for the Records redesign
# --------------------------------------------------------------------------

class SalesStatsView(APIView):
    """Summary cards + trends for the Sales tab."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        prev_start, prev_end = previous_period(start_date, days)
        cur = Sale.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
        prev = Sale.objects.filter(farm_id=farm_pk, event_date__gte=prev_start, event_date__lte=prev_end)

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
        qs = Sale.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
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
        qs = Sale.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
        rows, total = breakdown(qs, 'party__name', 'total_amount')
        return Response({"breakdown": rows, "total": total,
                         "period": period_meta(start_date, end_date, days, group_by)})


class PurchaseStatsView(APIView):
    """Summary cards + trends for the Purchase tab."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        prev_start, prev_end = previous_period(start_date, days)
        cur = Purchase.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
        prev = Purchase.objects.filter(farm_id=farm_pk, event_date__gte=prev_start, event_date__lte=prev_end)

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
        qs = Purchase.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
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
        cur = Expense.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
        prev = Expense.objects.filter(farm_id=farm_pk, event_date__gte=prev_start, event_date__lte=prev_end)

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
        qs = Expense.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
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
        qs = Expense.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
        rows, total = breakdown(qs, 'category', 'amount')
        return Response({"breakdown": rows, "total": total,
                         "period": period_meta(start_date, end_date, days, group_by)})