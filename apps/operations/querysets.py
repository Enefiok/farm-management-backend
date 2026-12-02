"""Fast bird counts: one query for all flocks instead of two queries per flock."""
from django.db.models import DecimalField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce

_DEC = DecimalField(max_digits=12, decimal_places=2)


def with_bird_counts(queryset):
    """Adds dead_total and sold_total to each flock."""
    from apps.transactions.models import SaleLine
    from .models import FarmActivity

    dead = (FarmActivity.objects
            .filter(flock=OuterRef('pk'), activity_type='MORTALITY')
            .order_by().values('flock').annotate(t=Sum('quantity')).values('t'))
    sold = (SaleLine.objects
            .filter(flock=OuterRef('pk'))
            .order_by().values('flock').annotate(t=Sum('quantity')).values('t'))
    zero = Value(0, output_field=_DEC)
    return queryset.annotate(
        dead_total=Coalesce(Subquery(dead, output_field=_DEC), zero),
        sold_total=Coalesce(Subquery(sold, output_field=_DEC), zero),
    )


def birds_now(flock):
    """Same rule as Flock.current_count, but uses the pre-computed totals."""
    return max(0, flock.initial_count - int(flock.dead_total) - int(flock.sold_total))