from django.urls import path
from .views import (
    ReportIndexView, ProfitLossView, CashFlowView, InventoryValuationView,
    AuditReportView, FeedConversionRatioView, HHEPView, CostPerCrateView,
    FlockROIView, FeedForecastView, CustomerLifecycleView,
    BatchTraceabilityView, PeriodComparisonView,
)

urlpatterns = [
    path('index/', ReportIndexView.as_view(), name='report-index'),
    path('pl/', ProfitLossView.as_view(), name='report-pl'),
    path('cash-flow/', CashFlowView.as_view(), name='report-cash-flow'),
    path('inventory-valuation/', InventoryValuationView.as_view(), name='report-inventory-valuation'),
    path('audit/', AuditReportView.as_view(), name='report-audit'),
    path('fcr/', FeedConversionRatioView.as_view(), name='report-fcr'),
    path('hhep/', HHEPView.as_view(), name='report-hhep'),
    path('cost-per-crate/', CostPerCrateView.as_view(), name='report-cost-per-crate'),
    path('flock-roi/', FlockROIView.as_view(), name='report-flock-roi'),
    path('feed-forecast/', FeedForecastView.as_view(), name='report-feed-forecast'),
    path('customer-lifecycle/', CustomerLifecycleView.as_view(), name='report-customer-lifecycle'),
    path('traceability/', BatchTraceabilityView.as_view(), name='report-traceability'),
    path('period-comparison/', PeriodComparisonView.as_view(), name='report-period-comparison'),
]