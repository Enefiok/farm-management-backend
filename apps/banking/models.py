from django.db import models
from django.conf import settings

class BankConnection(models.Model):
    """
    Represents a user's consent to share bank data with the platform.
    Handles the lifecycle: ACTIVE, REVOKED, EXPIRED.
    """
    class ConsentStatus(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Active'
        REVOKED = 'REVOKED', 'Revoked'
        EXPIRED = 'EXPIRED', 'Expired'
        PENDING = 'PENDING', 'Pending'

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='bank_connections')
    farm = models.ForeignKey('farms.Farm', on_delete=models.CASCADE, related_name='bank_connections')
    
    provider = models.CharField(max_length=50, help_text="e.g., 'okra', 'mono', 'stitch'")
    provider_connection_id = models.CharField(max_length=255, unique=True, help_text="Unique ID from the Open Banking provider")
    
    bank_name = models.CharField(max_length=255)
    masked_account_number = models.CharField(max_length=20, help_text="e.g., '****1234'")
    account_name = models.CharField(max_length=255, blank=True, null=True)
    
    consent_status = models.CharField(max_length=20, choices=ConsentStatus.choices, default=ConsentStatus.PENDING)
    
    # In production, this must be encrypted at rest (e.g., using django-fernet-fields)
    access_token = models.TextField(blank=True, null=True) 
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'bank_connections'

    def __str__(self):
        return f"{self.bank_name} ({self.masked_account_number}) - {self.consent_status}"


class BankTransaction(models.Model):
    """
    Imported transactions from a connected bank account.
    Uses provider_transaction_id for strict duplicate prevention.
    """
    class Direction(models.TextChoices):
        CREDIT = 'CREDIT', 'Credit (Inflow)'
        DEBIT = 'DEBIT', 'Debit (Outflow)'

    connection = models.ForeignKey(BankConnection, on_delete=models.CASCADE, related_name='transactions')
    provider_transaction_id = models.CharField(max_length=255, db_index=True, help_text="Provider's unique ID for deduplication")
    
    date = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, default='NGN')
    description = models.TextField(blank=True, null=True)
    reference = models.CharField(max_length=255, blank=True, null=True)
    direction = models.CharField(max_length=10, choices=Direction.choices)
    
    # Store raw payload for future reconciliation or auditing
    raw_data = models.JSONField(default=dict, blank=True) 
    
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'bank_transactions'
        # Strict unique constraint to prevent duplicate imports
        unique_together = ('connection', 'provider_transaction_id')
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f"{self.direction} {self.amount} {self.currency} on {self.date}"