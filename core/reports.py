"""Shared helpers for report/stats endpoints (date ranges, trends, chart series)."""
from datetime import date, datetime, timedelta

from django.db.models import Count, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone


def parse_range(request, default_days=30):
    """Return (start_date, end_date, days, group_by).

    Accepts ?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD, or ?days=N.
    Falls back to the last `default_days` days. Long ranges auto-switch to
    month grouping so charts stay readable.
    """
    group_by = (request.query_params.get("group_by") or "").strip().lower()
    start = request.query_params.get("start_date")
    end = request.query_params.get("end_date")

    if start and end:
        try:
            start_date = datetime.strptime(start, "%Y-%m-%d").date()
            end_date = datetime.strptime(end, "%Y-%m-%d").date()
        except ValueError:
            start_date = end_date = None

        if start_date and end_date:
            if end_date < start_date:
                start_date, end_date = end_date, start_date
        else:
            days = int(request.query_params.get("days", default_days) or default_days)
            end_date = timezone.now().date()
            start_date = end_date - timedelta(days=days - 1)
    else:
        days = int(request.query_params.get("days", default_days) or default_days)
        end_date = timezone.now().date()
        start_date = end_date - timedelta(days=days - 1)

    days = (end_date - start_date).days + 1

    if group_by not in ("day", "month"):
        group_by = "day"
    if group_by == "day" and days > 60:
        group_by = "month"

    return start_date, end_date, days, group_by


def previous_period(start_date, days):
    """The equal-length window immediately before the current one."""
    prev_end = start_date - timedelta(days=1)
    prev_start = prev_end - timedelta(days=days - 1)
    return prev_start, prev_end


def trend_pct(current, previous):
    """Percent change vs the previous period. 0 when there is no baseline."""
    current = float(current or 0)
    previous = float(previous or 0)
    if previous == 0:
        return 0.0
    return round(((current - previous) / previous) * 100, 1)


def period_meta(start_date, end_date, days, group_by):
    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "days": days,
        "group_by": group_by,
    }


def fill_series(queryset, start_date, end_date, group_by, value_fields):
    """Build a zero-filled time series from a date-filtered queryset.

    value_fields: {output_key: aggregate_expr} e.g. {"collected": Sum("quantity_collected")}
    Returns [{date, <output_key>: float, ...}, ...] with gaps filled as 0.
    """
    if group_by == "month":
        rows = (
            queryset.annotate(bucket=TruncMonth("event_date"))
            .values("bucket")
            .annotate(**value_fields)
            .order_by("bucket")
        )
        buckets = []
        y, m = start_date.year, start_date.month
        while True:
            b = date(y, m, 1)
            if b > end_date:
                break
            buckets.append(b)
            m += 1
            if m == 13:
                m, y = 1, y + 1
    else:
        rows = (
            queryset.values("event_date")
            .annotate(**value_fields)
            .order_by("event_date")
        )
        buckets = [start_date + timedelta(days=i) for i in range((end_date - start_date).days + 1)]

    data_map = {}
    for r in rows:
        key = r.get("bucket") or r.get("event_date")
        if key is not None:
            data_map[key] = r

    series = []
    for b in buckets:
        r = data_map.get(b)
        item = {"date": b.isoformat()}
        for k in value_fields:
            item[k] = float((r.get(k) if r else 0) or 0)
        series.append(item)
    return series


def breakdown(queryset, label_field, value_field, limit=8):
    """Top-N groups by a label field. Returns [{label, value, pct}, ...]."""
    rows = (
        queryset.values(label_field)
        .annotate(value=Sum(value_field))
        .order_by("-value")
    )
    total = sum(float(r["value"] or 0) for r in rows) or 0.0
    out = []
    for r in rows[:limit]:
        v = float(r["value"] or 0)
        label = r[label_field]
        out.append({
            "label": (label if label not in (None, "") else "Uncategorized"),
            "value": v,
            "pct": round((v / total * 100) if total else 0.0, 1),
        })
    return out, total