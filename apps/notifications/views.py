from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.farms.models import Farm
from core.permissions import IsFarmMember

from .models import Notification, NotificationPreference, NotificationType
from .serializers import NotificationSerializer
from .services import generate_notifications_for_farm


def _mine(request, farm_pk):
    return Notification.objects.filter(farm_id=farm_pk, user=request.user)


class NotificationListView(generics.ListAPIView):
    """GET /api/farms/<id>/notifications/?is_read=true|false&type=LOW_STOCK"""
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get_queryset(self):
        qs = _mine(self.request, self.kwargs['farm_pk'])
        is_read = (self.request.query_params.get('is_read') or '').lower()
        if is_read in ('true', 'false'):
            qs = qs.filter(is_read=(is_read == 'true'))
        ntype = (self.request.query_params.get('type') or '').upper()
        if ntype:
            qs = qs.filter(notification_type=ntype)
        return qs


class UnreadCountView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        return Response({"unread": _mine(request, farm_pk).filter(is_read=False).count()})


class _SetReadView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]
    mark_as_read = True

    def post(self, request, farm_pk, pk):
        n = get_object_or_404(_mine(request, farm_pk), pk=pk)
        n.is_read = self.mark_as_read
        n.read_at = timezone.now() if self.mark_as_read else None
        n.save(update_fields=['is_read', 'read_at'])
        return Response(NotificationSerializer(n).data)


class MarkReadView(_SetReadView):
    mark_as_read = True


class MarkUnreadView(_SetReadView):
    mark_as_read = False


class MarkAllReadView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def post(self, request, farm_pk):
        updated = _mine(request, farm_pk).filter(is_read=False).update(
            is_read=True, read_at=timezone.now())
        return Response({"marked_read": updated})


class RefreshView(APIView):
    """POST /api/farms/<id>/notifications/refresh/ - check the farm now and store new alerts."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def post(self, request, farm_pk):
        farm = get_object_or_404(Farm, pk=farm_pk)
        created = generate_notifications_for_farm(farm)
        return Response({"created": created})


class PreferencesView(APIView):
    """GET shows every alert type and whether it is on. PUT changes them:
    {"preferences": [{"notification_type": "LOW_STOCK", "enabled": false}]}"""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def _payload(self, request, farm_pk):
        saved = dict(NotificationPreference.objects.filter(
            farm_id=farm_pk, user=request.user).values_list('notification_type', 'enabled'))
        return {"preferences": [
            {"notification_type": value, "label": label, "enabled": saved.get(value, True)}
            for value, label in NotificationType.choices
        ]}

    def get(self, request, farm_pk):
        return Response(self._payload(request, farm_pk))

    def put(self, request, farm_pk):
        items = request.data.get('preferences')
        if not isinstance(items, list):
            return Response({"preferences": ["Send a list of preferences."]},
                            status=status.HTTP_400_BAD_REQUEST)
        valid = set(NotificationType.values)
        for item in items:
            if not isinstance(item, dict) or item.get('notification_type') not in valid \
                    or not isinstance(item.get('enabled'), bool):
                return Response(
                    {"preferences": ["Each item needs a valid notification_type and enabled true/false."]},
                    status=status.HTTP_400_BAD_REQUEST)
        for item in items:
            NotificationPreference.objects.update_or_create(
                farm_id=farm_pk, user=request.user,
                notification_type=item['notification_type'],
                defaults={'enabled': item['enabled']},
            )
        return Response(self._payload(request, farm_pk))