from django.urls import path
from . import views

urlpatterns = [
    path('join/', views.JoinGroupOrderView.as_view(), name='group-order-join'),
    path('my-reservations/', views.MyReservationsView.as_view(), name='my-reservations'),
    path('<int:pk>/', views.GroupOrderDetailView.as_view(), name='group-order-detail'),
    path('<int:pk>/receive/', views.MarkGoodsReceivedView.as_view(), name='group-order-receive'),
]