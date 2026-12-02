"""Target progress and simple, honest forecasts."""
import math
from datetime import date, datetime, timedelta

from django.db.models import Sum

from apps.operations.models import ProductionRecord
from apps.transactions.models import Expense, Sale

from .models import TargetMetric

LOOKBACK_DAYS = 30      # how much recent history the forecast learns from
Z_80 = 1.28             # gives a range that holds about 80% of the time
ON_TRACK_MARGIN = 10    # percentage points either side of the expected pace

METRIC_UNITS = {
    TargetMetric.EGGS_SALEABLE: 'eggs',
    TargetMetric.REVENUE: 'currency',
    TargetMetric.EXPENSES: 'currency',
    TargetMetric.GROSS_PROFIT: 'currency',
}


def parse_month(value):
    """'2026-11' or '2026-11-15' -> date(2026, 11, 1). Returns None if invalid."""
    if not value:
        return None
    try:
        text = value.strip()[:7]
        return datetime.strptime(text, '%Y-%m').date().replace(day=1)
    except (ValueError, AttributeError):
        return None


def month_bounds(month_start):
    next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
    return month_start, next_month - timedelta(days=1)


def daily_values(farm_id, metric, start, end):
    """One number per day from start to end (inclusive). Days with no records are 0."""
    if end < start:
        return []
    if metric == TargetMetric.EGGS_SALEABLE:
        qs, field = ProductionRecord.objects.filter(farm_id=farm_id), 'quantity_saleable'
    elif metric == TargetMetric.REVENUE:
        qs, field = Sale.objects.filter(farm_id=farm_id), 'total_amount'
    elif metric == TargetMetric.EXPENSES:
        qs, field = Expense.objects.filter(farm_id=farm_id), 'amount'
    elif metric == TargetMetric.GROSS_PROFIT:
        qs, field = Sale.objects.filter(farm_id=farm_id), 'gross_profit'
    else:
        return []
    rows = (qs.filter(event_date__gte=start, event_date__lte=end)
              .values('event_date').annotate(total=Sum(field)))
    by_day = {r['event_date']: float(r['total'] or 0) for r in rows}
    days = (end - start).days + 1
    return [by_day.get(start + timedelta(days=i), 0.0) for i in range(days)]


def forecast_window(farm_id, metric, today, n_days, already=0.0):
    """Predict the total for the next `n_days`, on top of `already` (what is done so far)."""
    hist_end = today - timedelta(days=1)
    hist_start = hist_end - timedelta(days=LOOKBACK_DAYS - 1)
    history = daily_values(farm_id, metric, hist_start, hist_end)

    count = len(history) or 1
    mean = sum(history) / count
    variance = sum((x - mean) ** 2 for x in history) / (count - 1) if count > 1 else 0.0
    std = math.sqrt(variance)
    days_with_data = sum(1 for x in history if x != 0)

    expected = already + mean * n_days
    margin = Z_80 * std * math.sqrt(max(n_days, 0))
    low, high = expected - margin, expected + margin
    if metric != TargetMetric.GROSS_PROFIT:
        low = max(0.0, low)

    if days_with_data == 0:
        confidence = 'none'
    elif days_with_data < 7:
        confidence = 'low'
    elif days_with_data < 20:
        confidence = 'medium'
    else:
        confidence = 'high'

    assumptions = [
        f"Learns from the last {LOOKBACK_DAYS} days of records ({days_with_data} of those days had records).",
        "Days with no records are counted as zero, so missing entries will pull the forecast down.",
        "Assumes the coming days look like the recent daily average: no change in flock size, prices, season or stock.",
        "The range is an 80% estimate: about 4 times in 5 the real figure should land inside it.",
    ]
    if already:
        assumptions.append("Includes what has already been recorded this month.")
    if confidence == 'none':
        assumptions.append("There are no records in the last 30 days, so no real prediction can be made.")

    return {
        'metric': metric,
        'metric_label': TargetMetric(metric).label,
        'unit': METRIC_UNITS[metric],
        'days_ahead': n_days,
        'expected': round(expected, 2),
        'range_low': round(low, 2),
        'range_high': round(high, 2),
        'range_confidence_pct': 80,
        'daily_average_used': round(mean, 2),
        'history_days_used': len(history),
        'history_days_with_data': days_with_data,
        'confidence': confidence,
        'assumptions': assumptions,
    }


def target_progress(target, today):
    start, end = month_bounds(target.month)
    total_days = (end - start).days + 1
    goal = float(target.target_value)
    metric = target.metric
    lower_is_better = metric == TargetMetric.EXPENSES

    started = today >= start
    finished = today > end

    if started:
        upto = min(today, end)
        actual = sum(daily_values(target.farm_id, metric, start, upto))
        elapsed = (upto - start).days + 1
    else:
        actual, elapsed = 0.0, 0

    percent_done = round(actual / goal * 100, 1) if goal else 0.0
    expected_pct = round(elapsed / total_days * 100, 1)

    if not started:
        status = 'not_started'
    elif finished:
        if lower_is_better:
            status = 'within_budget' if actual <= goal else 'over_budget'
        else:
            status = 'achieved' if actual >= goal else 'missed'
    elif lower_is_better:
        status = 'on_track' if percent_done <= expected_pct + ON_TRACK_MARGIN else 'over_pace'
    elif percent_done >= 100:
        status = 'achieved'
    else:
        status = 'on_track' if percent_done >= expected_pct - ON_TRACK_MARGIN else 'behind'

    projection = None
    if not finished:
        if started:
            projection = forecast_window(target.farm_id, metric, today, (end - today).days, already=actual)
        else:
            projection = forecast_window(target.farm_id, metric, today, total_days, already=0.0)

    return {
        'id': target.id,
        'metric': metric,
        'metric_label': TargetMetric(metric).label,
        'unit': METRIC_UNITS[metric],
        'month': start.strftime('%Y-%m'),
        'target_value': goal,
        'actual_so_far': round(actual, 2),
        'percent_done': percent_done,
        'expected_percent_by_today': expected_pct,
        'days_elapsed': elapsed,
        'days_in_month': total_days,
        'status': status,
        'lower_is_better': lower_is_better,
        'month_end_projection': projection,
    }