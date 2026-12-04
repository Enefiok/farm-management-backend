from rest_framework import generics, permissions
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db.models import Sum, Count
from core.permissions import IsFarmMember
from core.reports import (
    parse_range, previous_period, trend_pct, period_meta, fill_series,
)

from .models import Flock, ProductionRecord, FarmActivity
from .querysets import with_bird_counts, birds_now
from .serializers import FlockSerializer, ProductionRecordSerializer, FarmActivitySerializer


class FlockListCreateView(generics.ListCreateAPIView):
    serializer_class = FlockSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return Flock.objects.filter(farm_id=self.kwargs['farm_pk']).order_by('-created_at', '-id')

    def perform_create(self, serializer):
        # Save the flock first
        flock = serializer.save(farm_id=self.kwargs['farm_pk'], created_by=self.request.user)
        
        # NEW: If acquisition cost is provided and > 0, create a hidden expense record
        if flock.acquisition_cost and flock.acquisition_cost > 0:
            from apps.transactions.models import Expense
            from django.utils import timezone
            
            # Create a "Livestock Purchase" expense linked to this flock's arrival date
            Expense.objects.create(
                farm=flock.farm,
                category="Livestock Purchase",
                amount=flock.acquisition_cost,
                amount_paid=flock.acquisition_cost, # Assuming paid immediately for simplicity
                outstanding_balance=0,
                event_date=flock.arrival_date,
                notes=f"Acquisition cost for Flock: {flock.identifier}",
                created_by=self.request.user
            )


class ProductionRecordListCreateView(generics.ListCreateAPIView):
    serializer_class = ProductionRecordSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return ProductionRecord.objects.filter(farm_id=self.kwargs['farm_pk']).order_by('-event_date', '-id')

    def perform_create(self, serializer):
        serializer.save(farm_id=self.kwargs['farm_pk'], created_by=self.request.user)


class ProductionRecordRetrieveUpdateDestroyView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ProductionRecordSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return ProductionRecord.objects.filter(farm_id=self.kwargs['farm_pk'])

    def perform_update(self, serializer):
        serializer.save(created_by=self.request.user)


class FarmActivityListCreateView(generics.ListCreateAPIView):
    serializer_class = FarmActivitySerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        return FarmActivity.objects.filter(farm_id=self.kwargs['farm_pk']).order_by('-event_date', '-id')

    def perform_create(self, serializer):
        # FIXED: Reverted to simple save. The Serializer now handles StockMovement creation
        # to prevent duplicate deductions.
        serializer.save(farm_id=self.kwargs['farm_pk'], created_by=self.request.user)


# --------------------------------------------------------------------------
# Report endpoints for the Records redesign
# --------------------------------------------------------------------------

class ProductionStatsView(APIView):
    """Summary cards + period-over-period trends for the Production tab."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        prev_start, prev_end = previous_period(start_date, days)

        cur = ProductionRecord.objects.filter(
            farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
        prev = ProductionRecord.objects.filter(
            farm_id=farm_pk, event_date__gte=prev_start, event_date__lte=prev_end)

        def agg(qs):
            d = qs.aggregate(
                collected=Sum('quantity_collected'),
                damaged=Sum('quantity_damaged'),
                saleable=Sum('quantity_saleable'),
            )
            return {k: float(v or 0) for k, v in d.items()}

        c, p = agg(cur), agg(prev)
        avg_daily = (c['collected'] / days) if days else 0
        prev_avg = (p['collected'] / days) if days else 0
        saleable_rate = (c['saleable'] / c['collected'] * 100) if c['collected'] else 0

        return Response({
            "summary": {
                "eggs_collected": c['collected'],
                "eggs_damaged": c['damaged'],
                "eggs_saleable": c['saleable'],
                "avg_daily_collection": round(avg_daily, 1),
                "saleable_rate": round(saleable_rate, 1),
                "record_count": cur.count(),
            },
            "trends": {
                "collected": trend_pct(c['collected'], p['collected']),
                "damaged": trend_pct(c['damaged'], p['damaged']),
                "saleable": trend_pct(c['saleable'], p['saleable']),
                "avg_daily": trend_pct(avg_daily, prev_avg),
            },
            "period": period_meta(start_date, end_date, days, group_by),
        })


class ProductionTrendView(APIView):
    """Daily collection series for the Production chart."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        qs = ProductionRecord.objects.filter(
            farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
        series = fill_series(qs, start_date, end_date, group_by, {
            "collected": Sum('quantity_collected'),
            "damaged": Sum('quantity_damaged'),
            "saleable": Sum('quantity_saleable'),
        })
        return Response({"series": series, "period": period_meta(start_date, end_date, days, group_by)})


class FlockStatsView(APIView):
    """Summary cards for the Flock tab (bird counts computed in one query for all flocks)."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        flocks = list(with_bird_counts(Flock.objects.filter(farm_id=farm_pk)))
        active = [f for f in flocks if f.status == 'Active']
        sold_out = [f for f in flocks if f.status == 'Sold out']
        total_birds = sum(birds_now(f) for f in active)
        total_initial = sum(int(f.initial_count) for f in flocks)
        total_mortality = sum(int(f.dead_total) for f in flocks)
        avg_mortality = round((total_mortality / total_initial * 100) if total_initial else 0, 1)
        return Response({
            "summary": {
                "total_flocks": len(flocks),
                "active_flocks": len(active),
                "sold_out_flocks": len(sold_out),
                "total_birds": int(total_birds),
                "total_mortality": int(total_mortality),
                "avg_mortality_rate": avg_mortality,
            },
        })


class FlockByStageView(APIView):
    """Bird count by production stage (horizontal bar chart)."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        flocks = with_bird_counts(Flock.objects.filter(farm_id=farm_pk, status='Active'))
        buckets = {}
        for f in flocks:
            buckets[f.stage] = buckets.get(f.stage, 0) + birds_now(f)
        total = sum(buckets.values()) or 1
        rows = [{"label": k, "value": v, "pct": round(v / total * 100, 1)}
                for k, v in sorted(buckets.items(), key=lambda x: -x[1])]
        return Response({"breakdown": rows, "total": sum(buckets.values())})


class ActivityStatsView(APIView):
    """Summary cards + type breakdown for the Farm activities tab.
    
    Supports optional ?activity_type=FEED_CONSUMPTION filter.
    When a type is specified, returns type-specific KPIs instead of the generic
    "total activities" count. When omitted, returns the full breakdown (backward compatible).
    """
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        activity_type = (request.query_params.get('activity_type') or '').strip().upper()

        qs = FarmActivity.objects.filter(
            farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)

        # Apply type filter if specified
        if activity_type:
            qs = qs.filter(activity_type=activity_type)

        by_type = list(
            FarmActivity.objects.filter(
                farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date
            ).values('activity_type').annotate(count=Count('id')).order_by('-count')
        )

        response = {
            "summary": {
                "total_activities": qs.count(),
                "by_type": [{"label": r['activity_type'], "value": r['count']} for r in by_type],
            },
            "period": period_meta(start_date, end_date, days, group_by),
            "filter": activity_type or None,
        }

        # Type-specific KPIs
        if activity_type:
            type_kpis = {}
            if activity_type == 'FEED_CONSUMPTION':
                agg = qs.aggregate(
                    total_quantity=Sum('quantity'),
                    total_cost=Sum('total_cost'),
                )
                total_qty = float(agg['total_quantity'] or 0)
                total_cost = float(agg['total_cost'] or 0)
                type_kpis = {
                    "total_quantity": total_qty,
                    "total_cost": total_cost,
                    "avg_cost_per_unit": round(total_cost / total_qty, 2) if total_qty else 0,
                    "event_count": qs.count(),
                }
            elif activity_type == 'MORTALITY':
                agg = qs.aggregate(total_quantity=Sum('quantity'))
                type_kpis = {
                    "total_birds_lost": int(agg['total_quantity'] or 0),
                    "event_count": qs.count(),
                }
            elif activity_type == 'MEDICATION':
                agg = qs.aggregate(total_cost=Sum('total_cost'))
                type_kpis = {
                    "total_treatments": qs.count(),
                    "total_cost": float(agg['total_cost'] or 0),
                }
            elif activity_type == 'VACCINATION':
                type_kpis = {"total_vaccinations": qs.count()}
            elif activity_type == 'FLOCK_CHANGE':
                type_kpis = {"total_changes": qs.count()}
            elif activity_type == 'LOSS':
                agg = qs.aggregate(total_quantity=Sum('quantity'), total_cost=Sum('total_cost'))
                type_kpis = {
                    "total_quantity": float(agg['total_quantity'] or 0),
                    "total_value_lost": float(agg['total_cost'] or 0),
                    "event_count": qs.count(),
                }
            elif activity_type == 'OTHER':
                type_kpis = {"total_count": qs.count()}

            response["summary"].update(type_kpis)

        return Response(response)


class ActivityTrendView(APIView):
    """Daily activity count for the chart.
    
    Supports optional ?activity_type=FEED_CONSUMPTION filter.
    """
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        activity_type = (request.query_params.get('activity_type') or '').strip().upper()

        qs = FarmActivity.objects.filter(
            farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)

        if activity_type:
            qs = qs.filter(activity_type=activity_type)

        series = fill_series(qs, start_date, end_date, group_by, {"count": Count('id')})
        return Response({
            "series": series,
            "period": period_meta(start_date, end_date, days, group_by),
            "filter": activity_type or None,
        })