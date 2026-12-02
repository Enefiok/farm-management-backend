from django.contrib import admin
from .models import Notification, NotificationPreference


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('notification_type', 'title', 'user', 'farm', 'is_read', 'created_at')
    list_filter = ('notification_type', 'is_read')


@admin.register(NotificationPreference)
class NotificationPreferenceAdmin(admin.ModelAdmin):
    list_display = ('user', 'farm', 'notification_type', 'enabled')