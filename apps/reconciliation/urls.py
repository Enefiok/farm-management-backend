from django.urls import path
from . import views

urlpatterns = [
    path('auto-match/', views.AutoMatchView.as_view(), name='reconciliation-auto-match'),
    path('queue/', views.MatchReviewQueueView.as_view(), name='reconciliation-queue'),
    path('matches/<int:pk>/review/', views.MatchConfirmView.as_view(), name='reconciliation-review'),
]