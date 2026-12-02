import hashlib

from django.conf import settings
from django.db import models
from django.apps import apps


class NotificationType(models.TextChoices):
    # --- Original types ---
    LOW_STOCK = 'LOW_STOCK', 'Low stock'
    HIGH_MORTALITY = 'HIGH_MORTALITY', 'High mortality'
    OVERDUE_PAYMENT = 'OVERDUE_PAYMENT', 'Overdue payment'

    # --- Membership & Permissions ---
    ROLE_CHANGED = 'ROLE_CHANGED', 'Role changed'
    MEMBER_REMOVED = 'MEMBER_REMOVED', 'Member removed'
    INVITATION_ACCEPTED = 'INVITATION_ACCEPTED', 'Invitation accepted'
    INVITATION_SENT = 'INVITATION_SENT', 'Invitation sent'

    # --- Money & Transactions ---
    PAYMENT_RECEIVED = 'PAYMENT_RECEIVED', 'Payment received'
    NEW_SALE = 'NEW_SALE', 'New sale'
    STOCK_ADJUSTMENT = 'STOCK_ADJUSTMENT', 'Stock adjustment'

    # --- Operations ---
    NEW_FLOCK = 'NEW_FLOCK', 'New flock added'
    ITEM_OUT_OF_STOCK = 'ITEM_OUT_OF_STOCK', 'Item out of stock'

    # --- Targets & Reports ---
    TARGET_MISSED = 'TARGET_MISSED', 'Target missed'
    TARGET_ACHIEVED = 'TARGET_ACHIEVED', 'Target achieved'
    FORECAST_ANOMALY = 'FORECAST_ANOMALY', 'Forecast anomaly'

    # --- Security ---
    PASSWORD_CHANGED = 'PASSWORD_CHANGED', 'Password changed'
    NEW_LOGIN = 'NEW_LOGIN', 'New login'


class Notification(models.Model):
    """One in-app alert for one user in one farm."""
    farm = models.ForeignKey('farms.Farm', on_delete=models.CASCADE, related_name='notifications')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    notification_type = models.CharField(max_length=30, choices=NotificationType.choices)
    title = models.CharField(max_length=255)
    message = models.TextField()
    data = models.JSONField(default=dict, blank=True)

    # Same alert for the same user can never be stored twice (enforced by the database)
    dedupe_key = models.CharField(max_length=150)

    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'notifications'
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['user', 'dedupe_key'], name='uniq_notification_per_user_key'),
        ]
        indexes = [
            models.Index(fields=['user', 'farm', 'is_read']),
        ]

    def __str__(self):
        return f"{self.notification_type} for {self.user_id}: {self.title}"


class NotificationPreference(models.Model):
    """A user's choice to receive (or not) one type of alert in one farm.
    No row = enabled by default."""
    farm = models.ForeignKey('farms.Farm', on_delete=models.CASCADE, related_name='notification_preferences')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notification_preferences')
    notification_type = models.CharField(max_length=30, choices=NotificationType.choices)
    enabled = models.BooleanField(default=True)

    class Meta:
        db_table = 'notification_preferences'
        unique_together = ('user', 'farm', 'notification_type')

    def __str__(self):
        return f"{self.user_id} {self.notification_type} enabled={self.enabled}"


# ============================================================================
# HELPER FUNCTIONS: Create notifications from other views
# Accept EITHER a farm object (`farm=`) OR a farm primary key (`farm_id=`).
# This is what makes `create_notification(farm_id=farm_pk, ...)` work.
# ============================================================================

def _resolve_farm(farm=None, farm_id=None):
    """Return a Farm instance from either a passed object or a pk."""
    if farm is not None:
        return farm
    if farm_id is not None:
        Farm = apps.get_model('farms', 'Farm')  # lazy import: avoids circular import
        return Farm.objects.get(pk=farm_id)
    raise ValueError("create_notification() needs either 'farm' or 'farm_id'.")


def create_notification(farm=None, farm_id=None, user=None,
                        notification_type=None, title="", message="",
                        data=None, dedupe_key=None):
    """
    Create a notification for one user, respecting their preferences.

    Usage from other views:
        from apps.notifications.models import create_notification, NotificationType

        create_notification(
            farm_id=farm_pk,
            user=membership.user,
            notification_type=NotificationType.ROLE_CHANGED,
            title="Your role changed",
            message=f"Your role in {farm.name} changed from {old_role} to {new_role}.",
            data={"old_role": old_role, "new_role": new_role},
        )
    """
    farm = _resolve_farm(farm=farm, farm_id=farm_id)

    # Respect the user's per-type preference (no row = enabled).
    pref = NotificationPreference.objects.filter(
        farm=farm, user=user, notification_type=notification_type
    ).first()
    if pref and not pref.enabled:
        return None

    # Build a dedupe key. Hashing the full message (not just the title) means
    # distinct events (e.g. Staff->Manager vs Manager->Staff) are NOT collapsed
    # into one, while a truly identical alert is still stored only once.
    if dedupe_key is None:
        digest = hashlib.md5(f"{title}|{message}".encode("utf-8")).hexdigest()[:12]
        dedupe_key = f"{notification_type}:{farm.id}:{user.id}:{digest}"

    if Notification.objects.filter(user=user, dedupe_key=dedupe_key).exists():
        return None

    return Notification.objects.create(
        farm=farm,
        user=user,
        notification_type=notification_type,
        title=title,
        message=message,
        data=data or {},
        dedupe_key=dedupe_key,
    )


def notify_multiple(farm=None, farm_id=None, users=None,
                    notification_type=None, title="", message="",
                    data=None, dedupe_key=None):
    """
    Create notifications for several users (e.g. all owners/admins).
    Returns the list of Notification objects actually created.
    """
    farm = _resolve_farm(farm=farm, farm_id=farm_id)
    created = []
    for user in (users or []):
        # Each recipient needs a per-user dedupe key, so let the helper build it.
        notif = create_notification(
            farm=farm,
            user=user,
            notification_type=notification_type,
            title=title,
            message=message,
            data=data,
            dedupe_key=None,  # force per-user key inside create_notification
        )
        if notif:
            created.append(notif)
    return created