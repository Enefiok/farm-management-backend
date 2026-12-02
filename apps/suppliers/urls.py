from django.urls import path
from . import views

urlpatterns = [
    path('onboard/', views.SupplierOnboardingView.as_view(), name='supplier-onboard'),
    path('profile/', views.SupplierProfileView.as_view(), name='supplier-profile'),
    path('<int:pk>/review/', views.SupplierApprovalView.as_view(), name='supplier-review'),
]