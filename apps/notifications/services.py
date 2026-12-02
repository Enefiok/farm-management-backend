"""Works out which alerts a farm needs and stores them without duplicates."""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import DecimalField, Max, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.catalog.models import Item
from apps.farms.models import FarmMembership
from apps.operations.models import Flock
from apps.transactions.models import Expense, Purchase, Sale

from .models import Notification, NotificationPreference, NotificationType

# Thresholds can be overridden in settings (e.g. NOTIFICATION_LOW_STOCK_THRESHOLD = 20)
LOW_STOCK_THRESHOLD = getattr(settings, 'NOTIFICATION_LOW_STOCK_THRESHOLD', 10)
MORTALITY_THRESHOLD_PCT = getattr(settings, 'NOTIFICATION_MORTALITY_THRESHOLD_PCT', 5)
OVERDUE_DAYS = getattr(settings, 'NOTIFICATION_OVERDUE_DAYS', 30)

ROLES = FarmMembership.RoleChoices
PAYMENT_ROLES = {ROLES.OWNER, ROLES.ADMINISTRATOR, ROLES.ACCOUNTANT}

_ZERO = Value(Decimal('0'), output_field=DecimalField(max_digits=14, decimal_places=4))


def _low_stock_candidates(farm):
    items = Item.objects.filter(
        farm=farm, is_active=True, is_stock_tracked=True
    ).annotate(
        in_qty=Coalesce(Sum('stock_movements__quantity', filter=Q(stock_movements__direction='IN')), _ZERO),
        out_qty=Coalesce(Sum('stock_movements__quantity', filter=Q(stock_movements__direction='OUT')), _ZERO),
        last_move=Max('stock_movements__id'),
    )
    out = []
    for item in items:
        if item.last_move is None:
            continue
        stock = item.in_qty - item.out_qty
        if stock <= LOW_STOCK_THRESHOLD:
            out.append({
                'type': NotificationType.LOW_STOCK,
                # Changes only when stock moves again, so one alert per stock level change
                'key': f"low_stock:{item.id}:{item.last_move}",
                'title': f"Low stock: {item.name}",
                'message': f"{item.name} is down to {stock:g} {item.base_unit.name}.",
                'data': {'item_id': item.id, 'stock': float(stock)},
                'roles': None,
            })
    return out


def _mortality_candidates(farm):
    flocks = Flock.objects.filter(farm=farm, status='Active', initial_count__gt=0).annotate(
        dead=Coalesce(Sum('activities__quantity', filter=Q(activities__activity_type='MORTALITY')), _ZERO),
    )
    out = []
    for flock in flocks:
        rate = float(flock.dead) / flock.initial_count * 100
        if rate >= MORTALITY_THRESHOLD_PCT:
            out.append({
                'type': NotificationType.HIGH_MORTALITY,
                # New alert only when the rate climbs to the next whole percent
                'key': f"high_mortality:{flock.id}:{int(rate)}",
                'title': f"High mortality: {flock.identifier}",
                'message': f"{flock.identifier} has lost {rate:.1f}% of its birds.",
                'data': {'flock_id': flock.id, 'mortality_rate': round(rate, 1)},
                'roles': None,
            })
    return out


def _overdue_candidates(farm):
    cutoff = timezone.now().date() - timedelta(days=OVERDUE_DAYS)
    out = []
    sources = (
        (Sale, 'sale', 'Customer owes you'),
        (Purchase, 'purchase', 'You owe a supplier'),
        (Expense, 'expense', 'Unpaid expense'),
    )
    for model, label, phrase in sources:
        qs = model.objects.filter(farm=farm, outstanding_balance__gt=0, event_date__lte=cutoff)
        if label != 'expense':
            qs = qs.select_related('party')
        for rec in qs:
            who = rec.party.name if getattr(rec, 'party', None) else getattr(rec, 'category', '')
            out.append({
                'type': NotificationType.OVERDUE_PAYMENT,
                'key': f"overdue:{label}:{rec.id}",
                'title': f"Overdue {label}: {who}".strip(),
                'message': f"{phrase} {rec.outstanding_balance:,.2f} from {rec.event_date}.",
                'data': {'kind': label, 'id': rec.id, 'outstanding': float(rec.outstanding_balance)},
                'roles': PAYMENT_ROLES,
            })
    return out


def generate_notifications_for_farm(farm):
    """Create any missing alerts for this farm. Returns how many new ones were stored."""
    candidates = _low_stock_candidates(farm) + _mortality_candidates(farm) + _overdue_candidates(farm)
    if not candidates:
        return 0

    members = list(FarmMembership.objects.filter(farm=farm))
    disabled = set(
        NotificationPreference.objects.filter(farm=farm, enabled=False)
        .values_list('user_id', 'notification_type')
    )
    keys = [c['key'] for c in candidates]
    existing = set(
        Notification.objects.filter(farm=farm, dedupe_key__in=keys)
        .values_list('user_id', 'dedupe_key')
    )

    new_rows = []
    for c in candidates:
        for m in members:
            if c['roles'] is not None and m.role not in c['roles']:
                continue
            if (m.user_id, c['type']) in disabled:
                continue
            if (m.user_id, c['key']) in existing:
                continue
            new_rows.append(Notification(
                farm=farm, user_id=m.user_id, notification_type=c['type'],
                title=c['title'], message=c['message'], data=c['data'], dedupe_key=c['key'],
            ))

    # ignore_conflicts: the database unique rule is the final guard against duplicates
    Notification.objects.bulk_create(new_rows, ignore_conflicts=True)
    return len(new_rows)