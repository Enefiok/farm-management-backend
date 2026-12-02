from django.urls import path
from .views import TargetListCreateView, TargetDetailView, TargetProgressView, ForecastView

urlpatterns = [
    path('targets/', TargetListCreateView.as_view(), name='target-list'),
    path('targets/progress/', TargetProgressView.as_view(), name='target-progress'),
    path('targets/<int:pk>/', TargetDetailView.as_view(), name='target-detail'),
    path('forecasts/', ForecastView.as_view(), name='forecast'),
]