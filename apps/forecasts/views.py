from django.utils import timezone
from rest_framework import generics, permissions
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsFarmMember, IsOwnerOrAdmin

from .models import Target, TargetMetric
from .serializers import TargetSerializer
from .services import forecast_window, parse_month, target_progress


class _TargetPermissions:
    """Everyone on the farm can read. Only Owner/Administrator can change."""

    def get_permissions(self):
        classes = [permissions.IsAuthenticated, IsFarmMember]
        if self.request.method not in permissions.SAFE_METHODS:
            classes.append(IsOwnerOrAdmin)
        return [c() for c in classes]


class TargetListCreateView(_TargetPermissions, generics.ListCreateAPIView):
    serializer_class = TargetSerializer

    def get_queryset(self):
        qs = Target.objects.filter(farm_id=self.kwargs['farm_pk'])
        month = parse_month(self.request.query_params.get('month'))
        if month:
            qs = qs.filter(month=month)
        return qs

    def perform_create(self, serializer):
        farm_pk = self.kwargs['farm_pk']
        data = serializer.validated_data
        if Target.objects.filter(farm_id=farm_pk, metric=data['metric'], month=data['month']).exists():
            raise ValidationError({"metric": ["A target for this metric and month already exists. Edit it instead."]})
        serializer.save(farm_id=farm_pk, created_by=self.request.user)


class TargetDetailView(_TargetPermissions, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = TargetSerializer

    def get_queryset(self):
        return Target.objects.filter(farm_id=self.kwargs['farm_pk'])

    def perform_update(self, serializer):
        inst = serializer.instance
        metric = serializer.validated_data.get('metric', inst.metric)
        month = serializer.validated_data.get('month', inst.month)
        clash = Target.objects.filter(farm_id=inst.farm_id, metric=metric, month=month).exclude(pk=inst.pk)
        if clash.exists():
            raise ValidationError({"metric": ["A target for this metric and month already exists."]})
        serializer.save()


class TargetProgressView(APIView):
    """GET /api/farms/<id>/targets/progress/?month=2026-11 (defaults to this month)"""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        today = timezone.localdate()
        raw = request.query_params.get('month')
        month = parse_month(raw) if raw else today.replace(day=1)
        if not month:
            raise ValidationError({"month": ["Use the format YYYY-MM, for example 2026-11."]})
        targets = Target.objects.filter(farm_id=farm_pk, month=month)
        return Response({
            "month": month.strftime('%Y-%m'),
            "as_of": today.isoformat(),
            "targets": [target_progress(t, today) for t in targets],
        })


class ForecastView(APIView):
    """GET /api/farms/<id>/forecasts/?metric=REVENUE&days=30  (metric optional = all four)"""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        today = timezone.localdate()
        try:
            days = int(request.query_params.get('days', 30))
        except ValueError:
            raise ValidationError({"days": ["Days must be a whole number."]})
        days = max(1, min(days, 90))

        metric = (request.query_params.get('metric') or '').upper()
        valid = TargetMetric.values
        if metric and metric not in valid:
            raise ValidationError({"metric": [f"Choose one of: {', '.join(valid)}."]})
        metrics = [metric] if metric else valid

        return Response({
            "as_of": today.isoformat(),
            "forecasts": [forecast_window(farm_pk, m, today, days) for m in metrics],
        })