from django.urls import path
from . import views

urlpatterns = [
    path('profile/', views.CreditProfileView.as_view(), name='credit-profile'),
    path('evidence/<int:pk>/dispute/', views.DisputeEvidenceView.as_view(), name='credit-evidence-dispute'),
    path('share/', views.ProfileShareView.as_view(), name='credit-share'),
]