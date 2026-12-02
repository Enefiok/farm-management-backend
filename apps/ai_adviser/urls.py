from django.urls import path
from . import views

urlpatterns = [
    path('chat/', views.AIChatView.as_view(), name='ai-chat'),
    path('history/', views.AIHistoryView.as_view(), name='ai-history'),
    path('messages/<int:pk>/feedback/', views.AIFeedbackView.as_view(), name='ai-feedback'),
]