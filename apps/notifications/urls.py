from django.urls import path
from .views import (
    NotificationListView, UnreadCountView, MarkReadView, MarkUnreadView,
    MarkAllReadView, RefreshView, PreferencesView,
)

urlpatterns = [
    path('', NotificationListView.as_view(), name='notification-list'),
    path('unread-count/', UnreadCountView.as_view(), name='notification-unread-count'),
    path('mark-all-read/', MarkAllReadView.as_view(), name='notification-mark-all-read'),
    path('refresh/', RefreshView.as_view(), name='notification-refresh'),
    path('preferences/', PreferencesView.as_view(), name='notification-preferences'),

    # Mark read / unread (these are the URLs the frontend calls)
    path('<int:pk>/mark-read/', MarkReadView.as_view(), name='notification-mark-read'),
    path('<int:pk>/mark-unread/', MarkUnreadView.as_view(), name='notification-mark-unread'),

    # Older short forms kept so nothing else breaks
    path('<int:pk>/read/', MarkReadView.as_view(), name='notification-read'),
    path('<int:pk>/unread/', MarkUnreadView.as_view(), name='notification-unread'),
]