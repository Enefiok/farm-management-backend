from django.contrib import admin
from django.urls import path, include
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.decorators import api_view
from rest_framework.response import Response
import os

from apps.accounts.views import (
    RegisterView, LoginView, LogoutView, MeView,
    InviteUserView, AcceptInvitationView, FarmMembersView,
    PasswordResetRequestView, PasswordResetConfirmView,
    InvitationManagementView,
)
from apps.farms.views import (
    CreateFarmView, OpeningPositionCreateView, DashboardStatsView,
    InventoryStatsView, InventoryTrendView, InventoryByCategoryView,
    MemberRoleUpdateView, MemberRemoveView,
)
from apps.catalog.views import (
    UnitListCreateView, ItemListCreateView, ItemRetrieveUpdateDestroyView,
    UnitConversionListCreateView, UnitConversionRetrieveUpdateDestroyView,
    PartyListCreateView, StockMovementListView, StockAdjustmentView
)
from apps.operations.views import (
    FlockListCreateView, ProductionRecordListCreateView,
    ProductionRecordRetrieveUpdateDestroyView, FarmActivityListCreateView,
    ProductionStatsView, ProductionTrendView,
    FlockStatsView, FlockByStageView,
    ActivityStatsView, ActivityTrendView,
)
from apps.transactions.views import (
    PurchaseListCreateView, PurchaseRetrieveUpdateDestroyView, PurchaseArchiveView,
    SaleListCreateView, SaleRetrieveUpdateDestroyView, SaleArchiveView,
    ExpenseListCreateView, ExpenseArchiveView, PaymentCreateView,
    SalesStatsView, SalesTrendView, SalesByCustomerView,
    PurchaseStatsView, PurchaseTrendView,
    ExpenseStatsView, ExpenseTrendView, ExpenseByCategoryView,
)
from apps.audit.views import AdjustmentCreateView, AdjustmentListView


@api_view(['GET'])
def health_check(request):
    return Response({
        "status": "ok",
        "version": "2.0",
        "environment": os.environ.get('DJANGO_SETTINGS_ENV', 'local')
    })


urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/health/', health_check, name='health-check'),

    # =========================================================================
    # AUTH & ACCOUNTS
    # =========================================================================
    path('api/auth/register/', RegisterView.as_view(), name='auth-register'),
    path('api/auth/login/', LoginView.as_view(), name='auth-login'),
    path('api/auth/logout/', LogoutView.as_view(), name='auth-logout'),
    path('api/auth/me/', MeView.as_view(), name='auth-me'),
    path('api/auth/password-reset/request/', PasswordResetRequestView.as_view(), name='password-reset-request'),
    path('api/auth/password-reset/confirm/', PasswordResetConfirmView.as_view(), name='password-reset-confirm'),
    path('api/invitations/', InviteUserView.as_view(), name='invite-user'),
    path('api/invitations/accept/', AcceptInvitationView.as_view(), name='accept-invitation'),
    path('api/invitations/manage/', InvitationManagementView.as_view(), name='invitation-manage'),

    # =========================================================================
    # FARMS & MEMBERS
    # =========================================================================
    path('api/farms/', CreateFarmView.as_view(), name='create-farm'),
    path('api/farms/<int:farm_pk>/members/', FarmMembersView.as_view(), name='farm-members'),
    path('api/farms/<int:farm_pk>/members/<int:pk>/role/', MemberRoleUpdateView.as_view(), name='member-role-update'),
    path('api/farms/<int:farm_pk>/members/<int:pk>/remove/', MemberRemoveView.as_view(), name='member-remove'),
    path('api/farms/<int:farm_pk>/opening-position/', OpeningPositionCreateView.as_view(), name='opening-position'),
    path('api/farms/<int:farm_pk>/dashboard/', DashboardStatsView.as_view(), name='farm-dashboard'),

    # =========================================================================
    # REPORTS, NOTIFICATIONS, FORECASTS
    # =========================================================================
    path('api/farms/<int:farm_pk>/reports/', include('apps.reports.urls')),
    path('api/farms/<int:farm_pk>/notifications/', include('apps.notifications.urls')),
    path('api/farms/<int:farm_pk>/', include('apps.forecasts.urls')),

    # =========================================================================
    # CATALOG & INVENTORY
    # =========================================================================
    path('api/units/', UnitListCreateView.as_view(), name='units'),
    path('api/farms/<int:farm_pk>/items/', ItemListCreateView.as_view(), name='farm-items'),
    path('api/farms/<int:farm_pk>/items/<int:pk>/', ItemRetrieveUpdateDestroyView.as_view(), name='item-detail'),
    path('api/farms/<int:farm_pk>/items/<int:item_pk>/movements/', StockMovementListView.as_view(), name='item-stock-movements'),
    path('api/farms/<int:farm_pk>/items/<int:item_pk>/conversions/', UnitConversionListCreateView.as_view(), name='item-conversions'),
    path('api/farms/<int:farm_pk>/items/<int:item_pk>/conversions/<int:pk>/', UnitConversionRetrieveUpdateDestroyView.as_view(), name='conversion-detail'),
    path('api/farms/<int:farm_pk>/stock-adjust/', StockAdjustmentView.as_view(), name='stock-adjust'),
    path('api/farms/<int:farm_pk>/parties/', PartyListCreateView.as_view(), name='farm-parties'),

    path('api/farms/<int:farm_pk>/inventory/stats/', InventoryStatsView.as_view(), name='inventory-stats'),
    path('api/farms/<int:farm_pk>/inventory/trend/', InventoryTrendView.as_view(), name='inventory-trend'),
    path('api/farms/<int:farm_pk>/inventory/by-category/', InventoryByCategoryView.as_view(), name='inventory-by-category'),

    # =========================================================================
    # OPERATIONS
    # =========================================================================
    path('api/farms/<int:farm_pk>/flocks/', FlockListCreateView.as_view(), name='farm-flocks'),
    path('api/farms/<int:farm_pk>/flocks/stats/', FlockStatsView.as_view(), name='flock-stats'),
    path('api/farms/<int:farm_pk>/flocks/by-stage/', FlockByStageView.as_view(), name='flock-by-stage'),

    path('api/farms/<int:farm_pk>/production/stats/', ProductionStatsView.as_view(), name='production-stats'),
    path('api/farms/<int:farm_pk>/production/trend/', ProductionTrendView.as_view(), name='production-trend'),
    path('api/farms/<int:farm_pk>/production/', ProductionRecordListCreateView.as_view(), name='farm-production'),
    path('api/farms/<int:farm_pk>/production/<int:pk>/', ProductionRecordRetrieveUpdateDestroyView.as_view(), name='production-detail'),

    path('api/farms/<int:farm_pk>/activities/stats/', ActivityStatsView.as_view(), name='activity-stats'),
    path('api/farms/<int:farm_pk>/activities/trend/', ActivityTrendView.as_view(), name='activity-trend'),
    path('api/farms/<int:farm_pk>/activities/', FarmActivityListCreateView.as_view(), name='farm-activities'),

    # =========================================================================
    # TRANSACTIONS
    # =========================================================================
    path('api/farms/<int:farm_pk>/sales/stats/', SalesStatsView.as_view(), name='sales-stats'),
    path('api/farms/<int:farm_pk>/sales/trend/', SalesTrendView.as_view(), name='sales-trend'),
    path('api/farms/<int:farm_pk>/sales/by-customer/', SalesByCustomerView.as_view(), name='sales-by-customer'),
    path('api/farms/<int:farm_pk>/sales/', SaleListCreateView.as_view(), name='farm-sales'),
    path('api/farms/<int:farm_pk>/sales/<int:pk>/', SaleRetrieveUpdateDestroyView.as_view(), name='sale-detail'),
    path('api/farms/<int:farm_pk>/sales/<int:pk>/archive/', SaleArchiveView.as_view(), name='sale-archive'),

    path('api/farms/<int:farm_pk>/purchases/stats/', PurchaseStatsView.as_view(), name='purchase-stats'),
    path('api/farms/<int:farm_pk>/purchases/trend/', PurchaseTrendView.as_view(), name='purchase-trend'),
    path('api/farms/<int:farm_pk>/purchases/', PurchaseListCreateView.as_view(), name='farm-purchases'),
    path('api/farms/<int:farm_pk>/purchases/<int:pk>/', PurchaseRetrieveUpdateDestroyView.as_view(), name='purchase-detail'),
    path('api/farms/<int:farm_pk>/purchases/<int:pk>/archive/', PurchaseArchiveView.as_view(), name='purchase-archive'),

    path('api/farms/<int:farm_pk>/expenses/stats/', ExpenseStatsView.as_view(), name='expense-stats'),
    path('api/farms/<int:farm_pk>/expenses/trend/', ExpenseTrendView.as_view(), name='expense-trend'),
    path('api/farms/<int:farm_pk>/expenses/by-category/', ExpenseByCategoryView.as_view(), name='expense-by-category'),
    path('api/farms/<int:farm_pk>/expenses/', ExpenseListCreateView.as_view(), name='farm-expenses'),
    path('api/farms/<int:farm_pk>/expenses/<int:pk>/archive/', ExpenseArchiveView.as_view(), name='expense-archive'),

    path('api/farms/<int:farm_pk>/payments/', PaymentCreateView.as_view(), name='farm-payments'),

    # =========================================================================
    # AUDIT
    # =========================================================================
    path('api/farms/<int:farm_pk>/adjustments/', AdjustmentListView.as_view(), name='farm-adjustments'),
    path('api/farms/<int:farm_pk>/adjustments/create/', AdjustmentCreateView.as_view(), name='farm-adjustment-create'),

    # =========================================================================
    # PHASE 2: SUPPLIERS & MARKETPLACE (Sprints 2 & 3)
    # =========================================================================
    path('api/suppliers/', include('apps.suppliers.urls')),
    path('api/marketplace/', include('apps.marketplace.urls')),
    path('api/group-orders/', include('apps.group_orders.urls')),

    # =========================================================================
    # PHASE 2: BANKING & RECONCILIATION (Sprints 4 & 5)
    # =========================================================================
    path('api/banking/', include('apps.banking.urls')),
    path('api/reconciliation/', include('apps.reconciliation.urls')),

    # =========================================================================
    # PHASE 2: CREDIT & AI ADVISER (Sprints 6 & 7)
    # =========================================================================
    path('api/credit/', include('apps.credit.urls')),
    path('api/ai/', include('apps.ai_adviser.urls')),

    # =========================================================================
    # API DOCUMENTATION
    # =========================================================================
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
]