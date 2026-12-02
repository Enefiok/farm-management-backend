import logging

from rest_framework import status, permissions, generics
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db import transaction
from django.db.models import Sum, Q, Value, DecimalField
from django.db.models.functions import Coalesce
from django.utils import timezone
from datetime import timedelta
from django.contrib.auth import get_user_model

from .models import Farm, FarmMembership, FarmSetting, OpeningPosition
from .serializers import CreateFarmSerializer, OpeningPositionSerializer
from apps.accounts.models import Membership
from apps.catalog.models import Item, Unit, UnitConversion, StockMovement
from apps.notifications.models import create_notification, notify_multiple, NotificationType
from core.models import AuditEvent
from core.permissions import IsFarmMember, IsOwnerOrAdmin
from core.reports import (
    parse_range, previous_period, trend_pct, period_meta, fill_series, breakdown,
)

logger = logging.getLogger(__name__)
User = get_user_model()


class CreateFarmView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        memberships = FarmMembership.objects.filter(
            user=request.user
        ).select_related('farm', 'farm__settings')

        data = []
        for membership in memberships:
            farm = membership.farm
            settings_obj = getattr(farm, 'settings', None)
            settings_data = {
                "currency": settings_obj.currency,
                "timezone": settings_obj.timezone,
                "unit_system": settings_obj.unit_system
            } if settings_obj else {
                "currency": "NGN", "timezone": "Africa/Lagos", "unit_system": "metric"
            }
            data.append({
                "farm": {
                    "id": farm.id,
                    "name": farm.name,
                    "location": farm.location,
                    "contact_info": farm.contact_info,
                    "settings": settings_data
                },
                "role": membership.role
            })
        return Response(data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = CreateFarmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        currency = serializer.validated_data.pop('currency', 'NGN')
        timezone_val = serializer.validated_data.pop('timezone', 'Africa/Lagos')
        unit_system = serializer.validated_data.pop('unit_system', 'metric')

        try:
            with transaction.atomic():
                user_account_membership = Membership.objects.filter(user=request.user).first()
                if not user_account_membership:
                    return Response(
                        {"error": "User must belong to an account to create a farm."},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                farm = serializer.save(account=user_account_membership.account)
                FarmSetting.objects.create(
                    farm=farm, currency=currency, timezone=timezone_val, unit_system=unit_system
                )
                FarmMembership.objects.create(
                    user=request.user, farm=farm, role=FarmMembership.RoleChoices.OWNER
                )
                AuditEvent.objects.create(
                    actor=request.user, farm=farm, action="farm_created",
                    details={"farm_name": farm.name, "currency": currency,
                             "timezone": timezone_val, "unit_system": unit_system}
                )
                self._create_default_items(farm)
                return Response({
                    "farm": {"id": farm.id, "name": farm.name, "location": farm.location,
                             "contact_info": farm.contact_info},
                    "settings": {"currency": currency, "timezone": timezone_val,
                                 "unit_system": unit_system},
                    "role": "OWNER",
                    "message": "Farm created successfully."
                }, status=status.HTTP_201_CREATED)
        except Exception as e:
            # Item 29: Log the real error but return a generic message to the client
            logger.exception("Farm creation failed for user %s", request.user.id)
            return Response(
                {"error": "Farm could not be created. Please check your details and try again."},
                status=status.HTTP_400_BAD_REQUEST
            )

    def _create_default_items(self, farm):
        egg_unit, _ = Unit.objects.get_or_create(name="Egg", defaults={"abbreviation": "egg"})
        tray_unit, _ = Unit.objects.get_or_create(name="Tray", defaults={"abbreviation": "tray"})
        crate_unit, _ = Unit.objects.get_or_create(name="Crate", defaults={"abbreviation": "crate"})
        kg_unit, _ = Unit.objects.get_or_create(name="Kilogram", defaults={"abbreviation": "kg"})
        bag_unit, _ = Unit.objects.get_or_create(name="Bag", defaults={"abbreviation": "bag"})

        egg_item = Item.objects.create(
            farm=farm, name="Egg", category="EGG", base_unit=egg_unit,
            is_stock_tracked=True, is_active=True
        )
        UnitConversion.objects.create(item=egg_item, unit=tray_unit, factor=30, is_base=False)
        UnitConversion.objects.create(item=egg_item, unit=crate_unit, factor=30, is_base=False)

        mash_item = Item.objects.create(
            farm=farm, name="Layer Mash", category="FEED", base_unit=kg_unit,
            is_stock_tracked=True, is_active=True
        )
        UnitConversion.objects.create(item=mash_item, unit=bag_unit, factor=25, is_base=False)


class OpeningPositionCreateView(generics.CreateAPIView):
    serializer_class = OpeningPositionSerializer
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def perform_create(self, serializer):
        serializer.save(
            farm_id=self.kwargs['farm_pk'],
            classification='OPENING',
            created_by=self.request.user
        )


class DashboardStatsView(APIView):
    """Financial + operational summary for the dashboard / reports page.
    Supports ?days=N or ?start_date=&end_date=, and adds period-over-period trends."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        from apps.transactions.models import Sale, Purchase, Expense
        from apps.operations.models import ProductionRecord, Flock
        from apps.operations.querysets import with_bird_counts, birds_now

        start_date, end_date, days, group_by = parse_range(request)
        prev_start, prev_end = previous_period(start_date, days)

        def sales_qs(s, e):
            return Sale.objects.filter(farm_id=farm_pk, event_date__gte=s, event_date__lte=e)
        def exp_qs(s, e):
            return Expense.objects.filter(farm_id=farm_pk, event_date__gte=s, event_date__lte=e)
        def pur_qs(s, e):
            return Purchase.objects.filter(farm_id=farm_pk, event_date__gte=s, event_date__lte=e)

        cur_sales, prev_sales = sales_qs(start_date, end_date), sales_qs(prev_start, prev_end)
        cur_exp, prev_exp = exp_qs(start_date, end_date), exp_qs(prev_start, prev_end)
        cur_pur, prev_pur = pur_qs(start_date, end_date), pur_qs(prev_start, prev_end)

        def agg(qs):
            d = qs.aggregate(
                revenue=Sum('total_amount'), cogs=Sum('total_cost_of_goods'),
                paid=Sum('amount_paid'), outstanding=Sum('outstanding_balance'),
            )
            d['paid'] = float(d['paid'] or 0)
            d['revenue'] = float(d['revenue'] or 0)
            d['cogs'] = float(d['cogs'] or 0)
            d['outstanding'] = float(d['outstanding'] or 0)
            d['expenses'] = float(qs.aggregate(a=Sum('amount'))['a'] or 0) if False else 0
            return d

        cur = agg(cur_sales); prev = agg(prev_sales)
        cur_exp_total = float(cur_exp.aggregate(a=Sum('amount'))['a'] or 0)
        prev_exp_total = float(prev_exp.aggregate(a=Sum('amount'))['a'] or 0)
        cur_pur_paid = float(cur_pur.aggregate(a=Sum('amount_paid'))['a'] or 0)
        prev_pur_paid = float(prev_pur.aggregate(a=Sum('amount_paid'))['a'] or 0)

        gross_profit = cur['revenue'] - cur['cogs']
        prev_gross = prev['revenue'] - prev['cogs']
        net_profit = gross_profit - cur_exp_total
        prev_net = prev_gross - prev_exp_total
        net_cash = cur['paid'] - cur_pur_paid - cur_exp_total
        prev_cash = prev['paid'] - prev_pur_paid - prev_exp_total

        inventory_value = float(Item.objects.filter(
            farm_id=farm_pk, is_active=True, is_stock_tracked=True
        ).aggregate(Sum('total_stock_value'))['total_stock_value__sum'] or 0)

        production = ProductionRecord.objects.filter(
            farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
        total_eggs_collected = float(production.aggregate(Sum('quantity_collected'))['quantity_collected__sum'] or 0)
        total_eggs_saleable = float(production.aggregate(Sum('quantity_saleable'))['quantity_saleable__sum'] or 0)

        active_flocks = list(with_bird_counts(Flock.objects.filter(farm_id=farm_pk, status='Active')))
        total_birds = sum(birds_now(f) for f in active_flocks)

        recent_sales = cur_sales.order_by('-event_date')[:5].values(
            'id', 'party__name', 'total_amount', 'event_date', 'gross_profit')
        recent_expenses = cur_exp.order_by('-event_date')[:5].values(
            'id', 'category', 'amount', 'event_date')

        # Empty IN/OUT totals count as 0, so an item that was only ever
        # stocked in (or only taken out) is no longer dropped from this list.
        zero = Value(0, output_field=DecimalField(max_digits=14, decimal_places=4))
        low_stock_items = Item.objects.filter(
            farm_id=farm_pk, is_active=True, is_stock_tracked=True
        ).filter(Q(stock_movements__direction='IN') | Q(stock_movements__direction='OUT')
        ).annotate(
            current_stock=Coalesce(
                Sum('stock_movements__quantity', filter=Q(stock_movements__direction='IN')),
                zero, output_field=DecimalField(max_digits=14, decimal_places=4)
            ) - Coalesce(
                Sum('stock_movements__quantity', filter=Q(stock_movements__direction='OUT')),
                zero, output_field=DecimalField(max_digits=14, decimal_places=4)
            )
        ).filter(current_stock__lte=10).values('id', 'name', 'current_stock')[:5]

        return Response({
            "financial": {
                "total_revenue": cur['revenue'],
                "total_cogs": cur['cogs'],
                "gross_profit": gross_profit,
                "total_expenses": cur_exp_total,
                "net_profit": net_profit,
                "profit_margin": round((net_profit / cur['revenue'] * 100) if cur['revenue'] else 0, 2),
                "inventory_value": inventory_value,
            },
            "trends": {
                "revenue": trend_pct(cur['revenue'], prev['revenue']),
                "expenses": trend_pct(cur_exp_total, prev_exp_total),
                "net_profit": trend_pct(net_profit, prev_net),
                "cash_flow": trend_pct(net_cash, prev_cash),
            },
            "cash_flow": {
                "total_received": cur['paid'],
                "total_outstanding": cur['outstanding'],
                "total_paid_to_suppliers": cur_pur_paid,
                "total_purchase_amount": float(cur_pur.aggregate(a=Sum('total_amount'))['a'] or 0),
                "net_cash_flow": net_cash,
            },
            "operations": {
                "total_eggs_collected": total_eggs_collected,
                "total_eggs_saleable": total_eggs_saleable,
                "total_birds": int(total_birds),
                "active_flocks": len(active_flocks),
            },
            "recent_activity": {
                "recent_sales": list(recent_sales),
                "recent_expenses": list(recent_expenses),
            },
            "alerts": {"low_stock_items": list(low_stock_items)},
            "period": period_meta(start_date, end_date, days, group_by),
        })


class InventoryStatsView(APIView):
    """Summary cards for the Inventory report page."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        items = Item.objects.filter(farm_id=farm_pk, is_active=True)
        tracked = items.filter(is_stock_tracked=True)
        total_value = float(tracked.aggregate(Sum('total_stock_value'))['total_stock_value__sum'] or 0)

        stock_map = {}
        rows = tracked.values('id').annotate(
            in_qty=Sum('stock_movements__quantity', filter=Q(stock_movements__direction='IN')),
            out_qty=Sum('stock_movements__quantity', filter=Q(stock_movements__direction='OUT')),
        )
        in_stock = out_of_stock = 0
        for r in rows:
            qty = float(r['in_qty'] or 0) - float(r['out_qty'] or 0)
            stock_map[r['id']] = qty
            if qty > 0:
                in_stock += 1
            else:
                out_of_stock += 1

        return Response({
            "summary": {
                "total_items": items.count(),
                "stock_tracked": tracked.count(),
                "in_stock": in_stock,
                "out_of_stock": out_of_stock,
                "total_value": total_value,
            },
            "period": period_meta(*parse_range(request)[:3], parse_range(request)[3]),
        })


class InventoryTrendView(APIView):
    """Daily IN vs OUT stock value for the inventory chart."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        start_date, end_date, days, group_by = parse_range(request)
        qs = StockMovement.objects.filter(
            farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
        series = fill_series(qs, start_date, end_date, group_by, {
            "in_value": Sum('total_value', filter=Q(direction='IN')),
            "out_value": Sum('total_value', filter=Q(direction='OUT')),
            "in_qty": Sum('quantity', filter=Q(direction='IN')),
            "out_qty": Sum('quantity', filter=Q(direction='OUT')),
        })
        return Response({"series": series, "period": period_meta(start_date, end_date, days, group_by)})


class InventoryByCategoryView(APIView):
    """Stock value split by item category (donut chart)."""
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        items = Item.objects.filter(farm_id=farm_pk, is_active=True, is_stock_tracked=True)
        rows, total = breakdown(items, 'category', 'total_stock_value')
        return Response({"breakdown": rows, "total": total})


# =========================================================================
# USER & PERMISSIONS MANAGEMENT
# =========================================================================

class MemberRoleUpdateView(APIView):
    """
    PATCH /api/farms/<farm_pk>/members/<membership_id>/role/
    Body: {"role": "FARM_MANAGER"}
    Only Owners and Administrators may change roles.
    Only an Owner may assign Owner or Administrator.
    The last Owner cannot be demoted.
    """
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrAdmin]

    def patch(self, request, farm_pk, pk):
        try:
            # Added select_related('farm') to avoid extra DB query for the farm name
            membership = FarmMembership.objects.select_related('farm').get(id=pk, farm_id=farm_pk)
        except FarmMembership.DoesNotExist:
            return Response({"error": "Member not found."}, status=status.HTTP_404_NOT_FOUND)

        new_role = request.data.get('role')
        valid_roles = [c[0] for c in FarmMembership.RoleChoices.choices]
        if not new_role or new_role not in valid_roles:
            return Response(
                {"error": f"Invalid role. Choose from: {', '.join(valid_roles)}"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # The requester must be a member of this farm to know their own role.
        requester = FarmMembership.objects.filter(
            user=request.user, farm_id=farm_pk
        ).first()
        if not requester:
            return Response({"error": "Access denied."}, status=status.HTTP_403_FORBIDDEN)

        # Only an Owner may hand out the Owner or Administrator role.
        privileged_roles = ['OWNER', 'ADMINISTRATOR']
        if new_role in privileged_roles and requester.role != 'OWNER':
            return Response(
                {"error": "Only an Owner can assign the Owner or Administrator role."},
                status=status.HTTP_403_FORBIDDEN
            )

        # A member cannot change their own role.
        if membership.user_id == request.user.id:
            return Response(
                {"error": "You cannot change your own role. Ask another Owner."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Safety: cannot demote the last Owner.
        if membership.role == 'OWNER' and new_role != 'OWNER':
            other_owners = FarmMembership.objects.filter(
                farm_id=farm_pk, role='OWNER'
            ).exclude(id=membership.id).count()
            if other_owners == 0:
                return Response(
                    {"error": "Cannot demote the last Owner of the farm."},
                    status=status.HTTP_400_BAD_REQUEST
                )

        old_role = membership.role
        membership.role = new_role
        membership.save(update_fields=['role'])

        AuditEvent.objects.create(
            actor=request.user,
            farm_id=farm_pk,
            action="member_role_changed",
            details={
                "membership_id": membership.id,
                "user_email": membership.user.email,
                "old_role": old_role,
                "new_role": new_role,
            }
        )

        # --- NOTIFICATIONS ---
        # 1. Notify the user whose role changed (works for both promotions and demotions)
        create_notification(
            farm_id=farm_pk,
            user=membership.user,
            notification_type=NotificationType.ROLE_CHANGED,
            title="Your role changed",
            message=f"Your role in {membership.farm.name} changed from {old_role} to {new_role}.",
            data={"old_role": old_role, "new_role": new_role}
        )

        # 2. Notify other Owners/Admins about the change
        admin_members = FarmMembership.objects.filter(
            farm_id=farm_pk,
            role__in=['OWNER', 'ADMINISTRATOR']
        ).exclude(user=membership.user).select_related('user')

        admin_users = [m.user for m in admin_members]
        if admin_users:
            notify_multiple(
                farm_id=farm_pk,
                users=admin_users,
                notification_type=NotificationType.ROLE_CHANGED,
                title="Member role changed",
                message=f"{membership.user.email}'s role changed from {old_role} to {new_role}.",
                data={"user_email": membership.user.email, "old_role": old_role, "new_role": new_role}
            )
        # --- END NOTIFICATIONS ---

        return Response({
            "message": "Role updated successfully.",
            "id": membership.id,
            "role": new_role,
        })


class MemberRemoveView(APIView):
    """
    DELETE /api/farms/<farm_pk>/members/<membership_id>/remove/
    Only Owners and Administrators may remove members.
    The last Owner cannot be removed.
    A member cannot remove themselves.
    """
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrAdmin]

    def delete(self, request, farm_pk, pk):
        try:
            # Added select_related('farm') to avoid extra DB query for the farm name
            membership = FarmMembership.objects.select_related('farm').get(id=pk, farm_id=farm_pk)
        except FarmMembership.DoesNotExist:
            return Response({"error": "Member not found."}, status=status.HTTP_404_NOT_FOUND)

        # A member cannot remove themselves.
        if membership.user_id == request.user.id:
            return Response(
                {"error": "You cannot remove yourself from the farm. Ask another Owner."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Safety: cannot remove the last Owner.
        if membership.role == 'OWNER':
            other_owners = FarmMembership.objects.filter(
                farm_id=farm_pk, role='OWNER'
            ).exclude(id=membership.id).count()
            if other_owners == 0:
                return Response(
                    {"error": "Cannot remove the last Owner of the farm."},
                    status=status.HTTP_400_BAD_REQUEST
                )

        user_email = membership.user.email
        user_name = membership.user.full_name
        affected_user = membership.user  # Capture the user object before deletion
        farm_name = membership.farm.name # Capture farm name before deletion

        AuditEvent.objects.create(
            actor=request.user,
            farm_id=farm_pk,
            action="member_removed",
            details={
                "removed_email": user_email,
                "removed_name": user_name,
            }
        )

        # --- NOTIFICATIONS ---
        # 1. Notify the removed user
        create_notification(
            farm_id=farm_pk,
            user=affected_user,
            notification_type=NotificationType.MEMBER_REMOVED,
            title="You were removed from the farm",
            message=f"You have been removed from {farm_name}.",
            data={"farm_name": farm_name}
        )

        # 2. Notify other Owners/Admins about the removal
        admin_members = FarmMembership.objects.filter(
            farm_id=farm_pk,
            role__in=['OWNER', 'ADMINISTRATOR']
        ).exclude(user=affected_user).select_related('user')

        admin_users = [m.user for m in admin_members]
        if admin_users:
            notify_multiple(
                farm_id=farm_pk,
                users=admin_users,
                notification_type=NotificationType.MEMBER_REMOVED,
                title="Member removed",
                message=f"{user_email} was removed from {farm_name}.",
                data={"user_email": user_email}
            )
        # --- END NOTIFICATIONS ---

        membership.delete()

        return Response({"message": "Member removed successfully."}, status=status.HTTP_200_OK)