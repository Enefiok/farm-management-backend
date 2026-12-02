"""
AgroFlow Reports Engine — 12 cross-domain financial & operational reports.

These reports combine data from Sales, Purchases, Expenses, Production,
Activities, Inventory and Audit into business documents that the Records
tab cannot show (because Records is single-domain).

All endpoints are farm-scoped: /api/farms/<farm_pk>/reports/<name>/
All support ?days=N or ?start_date=&end_date= (via core.reports.parse_range).
"""
from datetime import date, timedelta
import re

from django.db.models import Sum, Q, Max, Count
from django.utils import timezone
from rest_framework import status, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Item, Unit, UnitConversion, StockMovement
from apps.operations.models import Flock, ProductionRecord, FarmActivity
from apps.transactions.models import Sale, SaleLine, Purchase, Expense
from apps.audit.models import Adjustment
from core.permissions import IsFarmMember
from core.reports import parse_range, previous_period, trend_pct, period_meta


# --------------------------------------------------------------------------
# Biological feed consumption standards (kg per bird per day)
# Based on standard commercial layer poultry guidelines.
# --------------------------------------------------------------------------
BIOLOGICAL_FEED_RATES = {
    'Chick': 0.03,
    'Grower': 0.06,
    'Pullet': 0.09,
    'Layer': 0.115,
    'Spent hen': 0.115,
}

# Broader labor-category regex so "Labour", "Wages", "Staff", "Salary" and
# "Payroll" all flow into the Cost Per Crate calculation.
LABOR_CATEGORY_RE = re.compile(r'(?i)(labor|labour|wage|staff|salary|payroll)')


# --------------------------------------------------------------------------
# Shared helpers
# --------------------------------------------------------------------------

def _f(x):
    return float(x or 0)


def _crate_factor(farm_pk):
    """How many base-unit eggs make one Crate. Falls back to 30."""
    egg_item = Item.objects.filter(farm_id=farm_pk, category='EGG').first()
    if not egg_item:
        return 30.0
    crate = Unit.objects.filter(name__iexact='Crate').first()
    if not crate:
        return 30.0
    conv = UnitConversion.objects.filter(item=egg_item, unit=crate).first()
    return float(conv.factor) if conv else 30.0


def _window(farm_pk, start_date, end_date):
    """
    One aggregation pass over a date window. Reused by P&L, Cash Flow and
    Period Comparison so every report reconciles to the same numbers.
    """
    sales = Sale.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
    exps = Expense.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
    purs = Purchase.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
    acts = FarmActivity.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)
    prod = ProductionRecord.objects.filter(farm_id=farm_pk, event_date__gte=start_date, event_date__lte=end_date)

    revenue = _f(sales.aggregate(v=Sum('total_amount'))['v'])
    cogs = _f(sales.aggregate(v=Sum('total_cost_of_goods'))['v'])
    sales_paid = _f(sales.aggregate(v=Sum('amount_paid'))['v'])
    sales_outstanding = _f(sales.aggregate(v=Sum('outstanding_balance'))['v'])

    expenses_total = _f(exps.aggregate(v=Sum('amount'))['v'])
    expenses_paid = _f(exps.aggregate(v=Sum('amount_paid'))['v'])
    expenses_outstanding = _f(exps.aggregate(v=Sum('outstanding_balance'))['v'])
    expenses_by_category = [
        {"category": r['category'] or "Uncategorized", "amount": _f(r['v'])}
        for r in exps.values('category').annotate(v=Sum('amount')).order_by('-v')
    ]

    purchases_total = _f(purs.aggregate(v=Sum('total_amount'))['v'])
    purchases_paid = _f(purs.aggregate(v=Sum('amount_paid'))['v'])
    purchases_outstanding = _f(purs.aggregate(v=Sum('outstanding_balance'))['v'])

    feed_cost = _f(acts.filter(activity_type='FEED_CONSUMPTION').aggregate(v=Sum('total_cost'))['v'])
    feed_qty = _f(acts.filter(activity_type='FEED_CONSUMPTION').aggregate(v=Sum('quantity'))['v'])
    med_cost = _f(acts.filter(activity_type='MEDICATION').aggregate(v=Sum('total_cost'))['v'])
    vacc_cost = _f(acts.filter(activity_type='VACCINATION').aggregate(v=Sum('total_cost'))['v'])
    mortality_qty = _f(acts.filter(activity_type='MORTALITY').aggregate(v=Sum('quantity'))['v'])

    eggs_collected = _f(prod.aggregate(v=Sum('quantity_collected'))['v'])
    eggs_damaged = _f(prod.aggregate(v=Sum('quantity_damaged'))['v'])
    eggs_saleable = _f(prod.aggregate(v=Sum('quantity_saleable'))['v'])

    crate_factor = _crate_factor(farm_pk)
    crates = eggs_saleable / crate_factor if crate_factor else 0

    gross_profit = revenue - cogs
    net_profit = gross_profit - expenses_total
    margin = (net_profit / revenue * 100) if revenue else 0

    production_cost = feed_cost + med_cost + vacc_cost
    cost_per_crate = (production_cost / crates) if crates else 0

    true_net_profit = gross_profit - production_cost - expenses_total
    true_margin = (true_net_profit / revenue * 100) if revenue else 0

    return {
        "revenue": revenue, "cogs": cogs, "gross_profit": gross_profit,
        "expenses_total": expenses_total, "expenses_by_category": expenses_by_category,
        "expenses_paid": expenses_paid, "expenses_outstanding": expenses_outstanding,
        "net_profit": net_profit, "margin": round(margin, 2),
        "sales_paid": sales_paid, "sales_outstanding": sales_outstanding,
        "purchases_total": purchases_total, "purchases_paid": purchases_paid,
        "purchases_outstanding": purchases_outstanding,
        "feed_cost": feed_cost, "feed_qty": feed_qty,
        "med_cost": med_cost, "vacc_cost": vacc_cost, "mortality_qty": mortality_qty,
        "eggs_collected": eggs_collected, "eggs_damaged": eggs_damaged,
        "eggs_saleable": eggs_saleable, "crates": round(crates, 2),
        "crate_factor": crate_factor,
        "production_cost": production_cost, "cost_per_crate": round(cost_per_crate, 2),
        "true_net_profit": true_net_profit, "true_margin": round(true_margin, 2),
    }


def _insights(*items):
    """items = list of (level, text) tuples -> normalized insight dicts."""
    return [{"level": lvl, "text": txt} for lvl, txt in items if txt]


def _money(x):
    return round(float(x or 0), 2)


# --------------------------------------------------------------------------
# 0. Index
# --------------------------------------------------------------------------

class ReportIndexView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        catalog = [
            {"key": "pl", "title": "Income Statement (P&L)", "group": "Financial",
             "icon": "wallet", "desc": "Revenue, COGS, expenses and net profit for the period."},
            {"key": "cash-flow", "title": "Cash Flow Statement", "group": "Financial",
             "icon": "trend", "desc": "Money in vs money out, receivables and payables."},
            {"key": "inventory-valuation", "title": "Inventory Valuation", "group": "Financial",
             "icon": "inventory", "desc": "Total stock value, by category, and restock list."},
            {"key": "audit", "title": "Adjustment Audit (Black Box)", "group": "Operational",
             "icon": "shield", "desc": "Every correction grouped by employee and reason."},
            {"key": "fcr", "title": "Feed Conversion Ratio", "group": "Production",
             "icon": "egg", "desc": "Kg of feed per crate of eggs, weekly trend."},
            {"key": "hhep", "title": "Hen-Housed Egg Production", "group": "Production",
             "icon": "bird", "desc": "Lifetime eggs per bird placed, by flock."},
            {"key": "cost-per-crate", "title": "True Cost Per Crate", "group": "Production",
             "icon": "wallet", "desc": "Feed + medication + labor cost to produce one crate."},
            {"key": "flock-roi", "title": "Flock ROI", "group": "Production",
             "icon": "trend", "desc": "Profitability of each flock (cost vs revenue)."},
            {"key": "feed-forecast", "title": "Feed Runout Forecast", "group": "Predictive",
             "icon": "alert", "desc": "Days until each feed item runs out at current usage."},
            {"key": "customer-lifecycle", "title": "Customer Churn & Loyalty", "group": "Predictive",
             "icon": "users", "desc": "Loyal, at-risk and dormant customers."},
            {"key": "traceability", "title": "Batch Traceability", "group": "Operational",
             "icon": "records", "desc": "Pick a date: flock -> feed -> recorder for that day."},
            {"key": "period-comparison", "title": "Period Comparison", "group": "Financial",
             "icon": "trend", "desc": "Compare any two custom date ranges."},
        ]
        return Response({"reports": catalog, "count": len(catalog)})


# --------------------------------------------------------------------------
# 1. Income Statement (P&L)
# --------------------------------------------------------------------------

class ProfitLossView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        s, e, days, gb = parse_range(request)
        ps, pe = previous_period(s, days)
        cur = _window(farm_pk, s, e)
        prev = _window(farm_pk, ps, pe)

        prev_cat = {c['category']: c['amount'] for c in prev['expenses_by_category']}

        lines = [
            {"label": "Revenue", "value": _money(cur['revenue']), "prev": _money(prev['revenue'])},
            {"label": "Cost of Goods Sold", "value": -_money(cur['cogs']), "prev": -_money(prev['cogs'])},
            {"label": "Gross Profit", "value": _money(cur['gross_profit']), "prev": _money(prev['gross_profit']), "bold": True},
            {"label": "Direct Production Costs (Feed/Meds)", "value": -_money(cur['production_cost']),
             "prev": -_money(prev['production_cost']), "indent": True},
            {"label": "Adjusted Gross Profit", "value": _money(cur['gross_profit'] - cur['production_cost']),
             "prev": _money(prev['gross_profit'] - prev['production_cost']), "bold": True},
        ]
        for cat in cur['expenses_by_category']:
            lines.append({
                "label": "Expense: " + str(cat['category']),
                "value": -_money(cat['amount']),
                "prev": -_money(prev_cat.get(cat['category'], 0)),
                "indent": True,
            })
        lines.append({"label": "Total Operating Expenses", "value": -_money(cur['expenses_total']),
                      "prev": -_money(prev['expenses_total'])})
        lines.append({"label": "Net Profit", "value": _money(cur['true_net_profit']),
                      "prev": _money(prev['true_net_profit']), "bold": True})

        insights = []
        if cur['revenue'] > 0:
            if cur['true_margin'] < 0:
                insights.append(("red", "Farm is operating at a loss this period after production costs."))
            elif cur['true_margin'] < 20:
                insights.append(("amber", f"Margin is thin at {cur['true_margin']}%. Review feed and labor costs."))
            else:
                insights.append(("green", f"Healthy margin of {cur['true_margin']}%."))
        insights.append(("info", f"Net profit changed {trend_pct(cur['true_net_profit'], prev['true_net_profit'])}% vs previous period."))

        return Response({
            "statement": lines,
            "totals": {
                "revenue": _money(cur['revenue']),
                "gross_profit": _money(cur['gross_profit']),
                "production_costs": _money(cur['production_cost']),
                "adjusted_gross_profit": _money(cur['gross_profit'] - cur['production_cost']),
                "expenses": _money(cur['expenses_total']),
                "net_profit": _money(cur['true_net_profit']),
                "margin": cur['true_margin'],
            },
            "expenses_by_category": cur['expenses_by_category'],
            "insights": _insights(*insights),
            "note": "Net Profit here deducts Direct Production Costs (feed, medication, vaccines) "
                    "in addition to COGS and operating expenses. The Dashboard 'Net Profit' card uses "
                    "an operating definition that excludes feed cost; Period Comparison matches this P&L.",
            "period": period_meta(s, e, days, gb),
        })


# --------------------------------------------------------------------------
# 2. Cash Flow Statement
# --------------------------------------------------------------------------

class CashFlowView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        s, e, days, gb = parse_range(request)
        cur = _window(farm_pk, s, e)

        inflows = [
            {"label": "Sales received (cash in)", "value": _money(cur['sales_paid'])},
        ]
        outflows = [
            {"label": "Supplier payments (cash out)", "value": _money(cur['purchases_paid'])},
            {"label": "Expenses paid (cash out)", "value": _money(cur['expenses_paid'])},
        ]
        total_in = sum(x['value'] for x in inflows)
        total_out = sum(x['value'] for x in outflows)
        net_cash = total_in - total_out

        insights = []
        if net_cash < 0:
            insights.append(("red", f"Cash outflow exceeded inflow by {_money(-net_cash)}."))
        else:
            insights.append(("green", f"Net cash position is positive: {_money(net_cash)}."))
        if cur['sales_outstanding'] > cur['sales_paid']:
            insights.append(("amber", f"Customers owe {_money(cur['sales_outstanding'])} — more than collected."))

        return Response({
            "inflows": inflows, "outflows": outflows,
            "total_in": _money(total_in), "total_out": _money(total_out), "net_cash": _money(net_cash),
            "receivables": _money(cur['sales_outstanding']),
            "payables": _money(cur['purchases_outstanding'] + cur['expenses_outstanding']),
            "insights": _insights(*insights),
            "period": period_meta(s, e, days, gb),
        })


# --------------------------------------------------------------------------
# 3. Inventory Valuation
# --------------------------------------------------------------------------

class InventoryValuationView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        items = Item.objects.filter(farm_id=farm_pk, is_active=True, is_stock_tracked=True)
        total_value = _f(items.aggregate(v=Sum('total_stock_value'))['v'])

        by_cat = [
            {"category": r['category'], "value": _f(r['v']), "items": r['c']}
            for r in items.values('category').annotate(v=Sum('total_stock_value'), c=Count('id')).order_by('-v')
        ]

        detail = []
        restock = []
        for it in items.order_by('name'):
            stock = float(it.current_stock or 0)
            val = _f(it.total_stock_value)
            detail.append({
                "id": it.id, "name": it.name, "category": it.category,
                "unit": it.base_unit.name, "stock": round(stock, 2),
                "avg_cost": _money(it.current_average_cost), "value": _money(val),
            })
            if stock <= 0:
                restock.append({"name": it.name, "category": it.category})

        insights = []
        if restock:
            insights.append(("red", f"{len(restock)} item(s) are out of stock and need restocking."))
        else:
            insights.append(("green", "All tracked items have stock on hand."))

        return Response({
            "total_value": _money(total_value),
            "by_category": by_cat,
            "items": detail,
            "restock_list": restock,
            "insights": _insights(*insights),
        })


# --------------------------------------------------------------------------
# 4. Adjustment Audit (Black Box)
# --------------------------------------------------------------------------

class AuditReportView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        s, e, days, gb = parse_range(request)
        adj = Adjustment.objects.filter(farm_id=farm_pk, entry_timestamp__date__gte=s, entry_timestamp__date__lte=e)

        by_reason = [
            {"reason": r['reason'], "count": r['c']}
            for r in adj.values('reason').annotate(c=Count('id')).order_by('-c')
        ]

        by_actor = {}
        recent = []
        for a in adj.order_by('-entry_timestamp'):
            name = a.created_by.full_name if a.created_by else "Unknown"
            by_actor[name] = by_actor.get(name, 0) + 1
            if len(recent) < 25:
                recent.append({
                    "id": a.id, "actor": name, "reason": a.reason,
                    "target": f"{a.target_model} #{a.target_id}",
                    "changes": a.changes, "notes": a.notes or "",
                    "at": a.entry_timestamp.isoformat(),
                })

        theft_like = sum(x['count'] for x in by_reason if x['reason'] in ('THEFT', 'LOSS', 'DISCREPANCY'))
        insights = []
        if theft_like:
            insights.append(("amber", f"{theft_like} adjustments were real-world losses (theft/damage/discrepancy)."))
        if by_actor:
            top = max(by_actor.items(), key=lambda kv: kv[1])
            insights.append(("info", f"{top[0]} made the most corrections ({top[1]})."))

        return Response({
            "total": adj.count(),
            "by_reason": by_reason,
            "by_actor": [{"name": k, "count": v} for k, v in sorted(by_actor.items(), key=lambda kv: -kv[1])],
            "recent": recent,
            "insights": _insights(*insights),
            "period": period_meta(s, e, days, gb),
        })


# --------------------------------------------------------------------------
# 5. Feed Conversion Ratio (weekly) — FIXED
# --------------------------------------------------------------------------

class FeedConversionRatioView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        s, e, days, gb = parse_range(request)
        crate_factor = _crate_factor(farm_pk)

        weeks = []
        cur = s
        while cur <= e:
            w_end = min(cur + timedelta(days=6), e)
            feed = _f(FarmActivity.objects.filter(
                farm_id=farm_pk, activity_type='FEED_CONSUMPTION',
                event_date__gte=cur, event_date__lte=w_end).aggregate(v=Sum('quantity'))['v'])
            eggs = _f(ProductionRecord.objects.filter(
                farm_id=farm_pk, event_date__gte=cur, event_date__lte=w_end).aggregate(v=Sum('quantity_saleable'))['v'])
            crates = eggs / crate_factor if crate_factor else 0
            fcr = round(feed / crates, 2) if crates else None
            weeks.append({"week_start": cur.isoformat(), "feed_kg": round(feed, 2),
                          "crates": round(crates, 2), "fcr": fcr})
            cur = cur + timedelta(days=7)

        # FIXED: Aggregate FCR = total feed over total crates (NOT the mean of weekly ratios).
        # Averaging ratios is statistically invalid — a week with 0 feed but many eggs
        # would drag the average down and hide real inefficiency.
        total_feed = sum(w['feed_kg'] for w in weeks)
        total_crates = sum(w['crates'] for w in weeks)
        avg_fcr = round(total_feed / total_crates, 2) if total_crates else None

        # Keep the per-week list for the trend check below.
        valid = [w['fcr'] for w in weeks if w['fcr'] is not None]

        insights = []
        if avg_fcr is not None:
            # Benchmark: ~4-5 kg/crate is normal for layers. 5.0 is a realistic "high" threshold.
            if avg_fcr > 5.0:
                insights.append(("amber", f"Average FCR {avg_fcr} kg/crate is high — check feed quality or bird health."))
            else:
                insights.append(("green", f"Average FCR {avg_fcr} kg/crate is efficient."))
        if len(valid) >= 2 and valid[-1] > valid[0] * 1.1:
            insights.append(("amber", "FCR is trending upward this period."))

        return Response({
            "average_fcr": avg_fcr,
            "crate_factor": crate_factor,
            "weekly": weeks,
            "insights": _insights(*insights),
            "period": period_meta(s, e, days, gb),
        })


# --------------------------------------------------------------------------
# 6. Hen-Housed Egg Production (HHEP)
# --------------------------------------------------------------------------

class HHEPView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        flocks = Flock.objects.filter(farm_id=farm_pk).order_by('-arrival_date')
        rows = []
        for f in flocks:
            eggs = f.total_eggs_produced
            hhep = round(eggs / f.initial_count, 1) if f.initial_count else None
            rows.append({
                "id": f.id, "identifier": f.identifier, "breed": f.breed or "",
                "initial_count": f.initial_count, "current_count": int(f.current_count),
                "eggs_produced": round(eggs, 0), "hhep": hhep, "status": f.status,
            })

        best = max((r for r in rows if r['hhep'] is not None), key=lambda r: r['hhep'], default=None)
        insights = []
        if best:
            insights.append(("green", f"{best['identifier']} is your most productive flock ({best['hhep']} eggs/bird)."))

        return Response({"flocks": rows, "best_flock": best, "insights": _insights(*insights)})


# --------------------------------------------------------------------------
# 7. True Cost Per Crate
# --------------------------------------------------------------------------

class CostPerCrateView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        s, e, days, gb = parse_range(request)
        cur = _window(farm_pk, s, e)

        # Broadened regex catches labor/labour/wages/staff/salary/payroll
        labor = _f(Expense.objects.filter(
            farm_id=farm_pk,
            category__regex=LABOR_CATEGORY_RE.pattern,
            event_date__gte=s, event_date__lte=e
        ).aggregate(v=Sum('amount'))['v'])

        total_cost = cur['feed_cost'] + cur['med_cost'] + cur['vacc_cost'] + labor
        crates = cur['crates']
        cost = round(total_cost / crates, 2) if crates else 0

        components = [
            {"label": "Feed", "value": _money(cur['feed_cost'])},
            {"label": "Medication", "value": _money(cur['med_cost'])},
            {"label": "Vaccination", "value": _money(cur['vacc_cost'])},
            {"label": "Labor (allocated)", "value": _money(labor)},
        ]

        insights = []
        
        # Warn if quantity was logged but cost is zero (missing purchase records)
        if cur['feed_qty'] > 0 and cur['feed_cost'] == 0:
            insights.append(("amber", "Feed quantity was logged, but no purchase cost was found. Your true cost per crate is under-reported. Please record purchases for your feed items."))
        elif cur['feed_cost'] == 0 and cur['med_cost'] == 0 and cur['vacc_cost'] == 0 and crates > 0:
            insights.append(("amber", "No production costs (feed/meds/labor) were found for this period. Ensure you have recorded purchases and linked them to activities."))

        if crates and cost:
            insights.append(("info", f"True cost to produce one crate is {_money(cost)}."))
            if cost > 0:
                insights.append(("green", f"Break-even crate price = {_money(cost)}. Price above this to profit."))

        return Response({
            "components": components,
            "total_cost": _money(total_cost),
            "crates_produced": crates,
            "cost_per_crate": cost,
            "insights": _insights(*insights),
            "period": period_meta(s, e, days, gb),
        })


# --------------------------------------------------------------------------
# 8. Flock ROI
# --------------------------------------------------------------------------

class FlockROIView(APIView):
    """
    Assumption: egg revenue is allocated to a flock by its share of total
    saleable eggs, because SaleLine.flock only links direct bird sales.
    Adjust the allocation rule here if your model changes.
    """
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        s, e, days, gb = parse_range(request)

        egg_revenue = _f(SaleLine.objects.filter(
            sale__farm_id=farm_pk, item__category='EGG',
            sale__event_date__gte=s, sale__event_date__lte=e).aggregate(v=Sum('total'))['v'])
        total_eggs_all = _f(ProductionRecord.objects.filter(
            farm_id=farm_pk, event_date__gte=s, event_date__lte=e).aggregate(v=Sum('quantity_saleable'))['v'])

        flocks = Flock.objects.filter(farm_id=farm_pk).order_by('-arrival_date')
        rows = []
        for f in flocks:
            acts = FarmActivity.objects.filter(flock=f, event_date__gte=s, event_date__lte=e)
            feed_cost = _f(acts.filter(activity_type='FEED_CONSUMPTION').aggregate(v=Sum('total_cost'))['v'])
            med_cost = _f(acts.filter(activity_type='MEDICATION').aggregate(v=Sum('total_cost'))['v'])
            vacc_cost = _f(acts.filter(activity_type='VACCINATION').aggregate(v=Sum('total_cost'))['v'])
            costs = feed_cost + med_cost + vacc_cost

            bird_rev = _f(f.sales.aggregate(v=Sum('total'))['v'])
            share = (f.total_eggs_produced / total_eggs_all) if total_eggs_all else 0
            egg_alloc = egg_revenue * share
            revenue = bird_rev + egg_alloc

            profit = revenue - costs
            roi = round((profit / costs * 100) if costs else 0, 1)
            rows.append({
                "id": f.id, "identifier": f.identifier, "status": f.status,
                "costs": _money(costs), "revenue": _money(revenue),
                "profit": _money(profit), "roi_pct": roi,
            })

        best = max((r for r in rows if r['costs'] > 0), key=lambda r: r['roi_pct'], default=None)
        worst = min((r for r in rows if r['costs'] > 0), key=lambda r: r['roi_pct'], default=None)
        insights = []
        if best:
            insights.append(("green", f"{best['identifier']} has the best ROI ({best['roi_pct']}%)."))
        if worst and worst is not best and worst['roi_pct'] < 0:
            insights.append(("red", f"{worst['identifier']} is losing money (ROI {worst['roi_pct']}%)."))

        return Response({"flocks": rows, "best": best, "worst": worst,
                         "insights": _insights(*insights),
                         "period": period_meta(s, e, days, gb)})


# --------------------------------------------------------------------------
# 9. Feed Runout Forecast (Biological Model)
# --------------------------------------------------------------------------

class FeedForecastView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        today = timezone.now().date()
        items = Item.objects.filter(farm_id=farm_pk, is_active=True, category='FEED')

        active_flocks = Flock.objects.filter(farm_id=farm_pk, status='Active')
        total_expected_daily_use = 0.0

        for flock in active_flocks:
            birds = int(flock.current_count)
            rate = BIOLOGICAL_FEED_RATES.get(flock.stage, 0.115)
            total_expected_daily_use += (birds * rate)

        if total_expected_daily_use == 0:
            start = today - timedelta(days=14)
            total_expected_daily_use = _f(StockMovement.objects.filter(
                farm_id=farm_pk, direction='OUT', event_date__gte=start, event_date__lte=today
            ).aggregate(v=Sum('quantity'))['v']) / 14

        rows = []
        for it in items.order_by('name'):
            stock = float(it.current_stock or 0)
            days_left = round(stock / total_expected_daily_use, 1) if total_expected_daily_use > 0 else None

            severity = None
            if days_left is not None:
                if days_left <= 3:
                    severity = "critical"
                elif days_left <= 7:
                    severity = "warning"
                else:
                    severity = "ok"

            rows.append({
                "id": it.id, "name": it.name, "unit": it.base_unit.name,
                "stock": round(stock, 2), "avg_daily_use": round(total_expected_daily_use, 3),
                "days_left": days_left, "severity": severity,
            })

        critical = [r for r in rows if r['severity'] == 'critical']
        insights = []
        if critical:
            insights.append(("red", f"{len(critical)} feed item(s) will run out within 3 days based on current flock size."))
        elif any(r['days_left'] is not None for r in rows):
            total_birds = sum(int(f.current_count) for f in active_flocks)
            insights.append(("green", f"Feed stock is healthy. Based on your {total_birds} birds, you are covered for the week."))
        else:
            insights.append(("info", "No active flocks or feed stock found."))

        return Response({"items": rows, "as_of": today.isoformat(),
                         "insights": _insights(*insights)})


# --------------------------------------------------------------------------
# 10. Customer Churn & Loyalty
# --------------------------------------------------------------------------

class CustomerLifecycleView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        today = timezone.now().date()
        parties = Sale.objects.filter(farm_id=farm_pk).values(
            'party__id', 'party__name'
        ).annotate(
            orders=Count('id'), total=Sum('total_amount'), last=Max('event_date')
        ).order_by('-total')

        rows = []
        counts = {"loyal": 0, "at_risk": 0, "dormant": 0, "new": 0}
        for p in parties:
            last = p['last']
            days_since = (today - last).days if last else 999
            orders = p['orders']
            if orders == 1:
                seg = "new"
            elif orders >= 3 and days_since <= 14:
                seg = "loyal"
            elif orders >= 2 and days_since <= 30:
                seg = "at_risk"
            else:
                seg = "dormant"
            counts[seg] += 1
            rows.append({
                "id": p['party__id'], "name": p['party__name'],
                "orders": orders, "total": _money(p['total']),
                "last_order": last.isoformat() if last else None,
                "days_since": days_since, "segment": seg,
            })

        insights = []
        if counts['at_risk'] or counts['dormant']:
            insights.append(("amber", f"{counts['at_risk']} at-risk and {counts['dormant']} dormant customers to re-engage."))
        if counts['loyal']:
            insights.append(("green", f"{counts['loyal']} loyal customers driving repeat revenue."))

        return Response({"customers": rows, "summary": counts, "insights": _insights(*insights)})


# --------------------------------------------------------------------------
# 11. Batch Traceability (needs ?date=YYYY-MM-DD)
# --------------------------------------------------------------------------

class BatchTraceabilityView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        d = request.query_params.get('date')
        if not d:
            return Response({"error": "Provide ?date=YYYY-MM-DD"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            target = date.fromisoformat(d)
        except ValueError:
            return Response({"error": "Invalid date format. Use YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)

        prod = ProductionRecord.objects.filter(farm_id=farm_pk, event_date=target)
        feed = FarmActivity.objects.filter(
            farm_id=farm_pk, activity_type='FEED_CONSUMPTION', event_date=target)
        other = FarmActivity.objects.filter(
            farm_id=farm_pk, event_date=target).exclude(activity_type='FEED_CONSUMPTION')

        feed_by_flock = {}
        for f in feed:
            key = f.flock_id if f.flock_id else None
            flock_dict = feed_by_flock.setdefault(key, {})
            name = f.item.name if f.item else "Unspecified feed"
            flock_dict[name] = flock_dict.get(name, 0) + float(f.quantity or 0)

        trace = []
        for p in prod:
            flock = p.flock
            feed_map = feed_by_flock.get(flock.id if flock else None, {})
            trace.append({
                "production_id": p.id,
                "flock": flock.identifier if flock else "Unassigned",
                "eggs_saleable": float(p.quantity_saleable or 0),
                "eggs_damaged": float(p.quantity_damaged or 0),
                "recorded_by": p.created_by.full_name if p.created_by else "Unknown",
                "feed_used": [
                    {"item": name, "qty": qty} for name, qty in feed_map.items()
                ],
                "other_activities": [
                    {"type": o.activity_type, "qty": float(o.quantity or 0)} for o in other.filter(flock=flock)
                ],
            })

        insights = []
        if not trace:
            insights.append(("info", "No production recorded on this date."))

        return Response({"date": target.isoformat(), "batches": trace,
                         "insights": _insights(*insights)})


# --------------------------------------------------------------------------
# 12. Period Comparison (Custom Dual-Range)
# --------------------------------------------------------------------------

class PeriodComparisonView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsFarmMember]

    def get(self, request, farm_pk):
        # Check for explicit dual-period parameters (Period A vs Period B)
        sa = request.query_params.get('start_date_a')
        ea = request.query_params.get('end_date_a')
        sb = request.query_params.get('start_date_b')
        eb = request.query_params.get('end_date_b')

        if sa and ea and sb and eb:
            try:
                d_a_start = date.fromisoformat(sa)
                d_a_end = date.fromisoformat(ea)
                d_b_start = date.fromisoformat(sb)
                d_b_end = date.fromisoformat(eb)
                
                cur = _window(farm_pk, d_a_start, d_a_end)
                prev = _window(farm_pk, d_b_start, d_b_end)
                
                period_a = {"start": sa, "end": ea, "label": "Period A"}
                period_b = {"start": sb, "end": eb, "label": "Period B"}
            except ValueError:
                # Fallback to standard if dates are invalid
                s, e, days, gb = parse_range(request)
                ps, pe = previous_period(s, days)
                cur = _window(farm_pk, s, e)
                prev = _window(farm_pk, ps, pe)
                period_a = period_meta(s, e, days, gb)
                period_b = period_meta(ps, pe, days, gb)
        else:
            # Backward compatibility: standard single range + previous period
            s, e, days, gb = parse_range(request)
            ps, pe = previous_period(s, days)
            cur = _window(farm_pk, s, e)
            prev = _window(farm_pk, ps, pe)
            period_a = period_meta(s, e, days, gb)
            period_b = period_meta(ps, pe, days, gb)

        metrics = [
            ("Revenue", 'revenue', 'money'),
            ("Gross Profit", 'gross_profit', 'money'),
            ("Direct Production Costs", 'production_cost', 'money'),
            ("Net Profit", 'true_net_profit', 'money'),
            ("Total Expenses", 'expenses_total', 'money'),
            ("Eggs Saleable", 'eggs_saleable', 'int'),
            ("Crates Produced", 'crates', 'int'),
            ("Feed Cost", 'feed_cost', 'money'),
            ("Cost Per Crate", 'cost_per_crate', 'money'),
        ]
        rows = []
        for label, key, kind in metrics:
            cv = cur[key]; pv = prev[key]
            rows.append({
                "metric": label,
                "current": _money(cv) if kind == 'money' else round(cv, 2),
                "previous": _money(pv) if kind == 'money' else round(pv, 2),
                "change_pct": trend_pct(cv, pv),
            })

        insights = []
        if cur['true_net_profit'] > prev['true_net_profit']:
            insights.append(("green", f"{period_a.get('label', 'Period A')} performed better than {period_b.get('label', 'Period B')}."))
        elif cur['true_net_profit'] < prev['true_net_profit']:
            insights.append(("amber", f"{period_a.get('label', 'Period A')} declined vs {period_b.get('label', 'Period B')}."))

        return Response({
            "rows": rows,
            "period_a": period_a,
            "period_b": period_b,
            "insights": _insights(*insights),
        })