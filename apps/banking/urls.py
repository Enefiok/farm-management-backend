from django.urls import path
from . import views

urlpatterns = [
    path('connect/', views.BankConnectView.as_view(), name='bank-connect'),
    path('callback/', views.BankCallbackView.as_view(), name='bank-callback'),
    path('connections/', views.BankConnectionListView.as_view(), name='bank-connections'),
    path('transactions/', views.BankTransactionListView.as_view(), name='bank-transactions'),
    path('connections/<int:pk>/revoke/', views.RevokeConnectionView.as_view(), name='bank-revoke'),
]