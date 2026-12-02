from django.db import models
from django.conf import settings

class MatchCandidate(models.Model):
    """
    Represents a potential link between a Bank Transaction and an internal record 
    (Sale, Purchase, or Expense).
    """
    class StatusChoices(models.TextChoices):
        SUGGESTED = 'SUGGESTED', 'Suggested'
        CONFIRMED = 'CONFIRMED', 'Confirmed'
        REJECTED = 'REJECTED', 'Rejected'
        UNMATCHED = 'UNMATCHED', 'Unmatched'

    class RecordTypeChoices(models.TextChoices):
        SALE = 'SALE', 'Sale'
        PURCHASE = 'PURCHASE', 'Purchase'
        EXPENSE = 'EXPENSE', 'Expense'

    bank_transaction = models.ForeignKey(
        'banking.BankTransaction', 
        on_delete=models.CASCADE, 
        related_name='match_candidates'
    )
    
    # We use type + ID instead of GenericForeignKey for simpler serialization and querying
    internal_record_type = models.CharField(max_length=20, choices=RecordTypeChoices.choices)
    internal_record_id = models.IntegerField()
    
    match_score = models.DecimalField(max_digits=5, decimal_places=2, help_text="0.00 to 100.00")
    status = models.CharField(max_length=20, choices=StatusChoices.choices, default=StatusChoices.SUGGESTED)
    
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='reviewed_matches'
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'reconciliation_matches'
        # A bank transaction can only be matched to a specific internal record once
        unique_together = ('bank_transaction', 'internal_record_type', 'internal_record_id')

    def __str__(self):
        return f"Match for {self.bank_transaction.id} -> {self.internal_record_type} #{self.internal_record_id} ({self.status})"


class ReconciliationLog(models.Model):
    """Audit trail for manual reconciliation actions."""
    match_candidate = models.ForeignKey(MatchCandidate, on_delete=models.CASCADE, related_name='logs')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    action = models.CharField(max_length=50) # e.g., 'CONFIRMED', 'REJECTED'
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'reconciliation_logs'
        ordering = ['-created_at']