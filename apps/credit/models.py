from django.db import models
from django.conf import settings

class CreditProfile(models.Model):
    """
    Aggregated financial and operational health of a specific farm.
    One profile per farm.
    """
    farm = models.OneToOneField('farms.Farm', on_delete=models.CASCADE, related_name='credit_profile')
    
    # High-level metrics
    coverage_score = models.DecimalField(max_digits=5, decimal_places=2, default=0, help_text="0-100% of required data present")
    freshness_date = models.DateTimeField(null=True, blank=True, help_text="When was the profile last updated?")
    
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'credit_profiles'

    def __str__(self):
        return f"Credit Profile for {self.farm.name}"


class CreditEvidence(models.Model):
    """
    Specific pieces of data that make up the credit profile (e.g., 12 months of sales, bank balance).
    """
    class CategoryChoices(models.TextChoices):
        PRODUCTION = 'PRODUCTION', 'Production History'
        SALES = 'SALES', 'Sales Volume'
        EXPENSES = 'EXPENSES', 'Expense Management'
        BANKING = 'BANKING', 'Bank Cashflow'
        MARKETPLACE = 'MARKETPLACE', 'Marketplace Activity'

    class VerificationStatus(models.TextChoices):
        UNVERIFIED = 'UNVERIFIED', 'Unverified'
        VERIFIED = 'VERIFIED', 'Verified'
        DISPUTED = 'DISPUTED', 'Disputed'

    profile = models.ForeignKey(CreditProfile, on_delete=models.CASCADE, related_name='evidence')
    category = models.CharField(max_length=20, choices=CategoryChoices.choices)
    title = models.CharField(max_length=255)
    description = models.TextField()
    
    # Data points
    value = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    unit = models.CharField(max_length=50, blank=True, null=True)
    
    verification_status = models.CharField(max_length=20, choices=VerificationStatus.choices, default=VerificationStatus.UNVERIFIED)
    provenance = models.CharField(max_length=255, help_text="Source of this data (e.g., 'Internal Records', 'Okra Bank Sync')")
    
    is_disputed = models.BooleanField(default=False)
    dispute_reason = models.TextField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'credit_evidence'
        unique_together = ('profile', 'category', 'title')


class CreditScore(models.Model):
    """
    Versioned numerical score derived from the CreditProfile.
    Gated behind approval (KPI 52).
    """
    class StatusChoices(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        APPROVED = 'APPROVED', 'Approved'
        DISABLED = 'DISABLED', 'Disabled'

    profile = models.ForeignKey(CreditProfile, on_delete=models.CASCADE, related_name='scores')
    version = models.IntegerField(help_text="Incremented with each recalculation")
    methodology_version = models.CharField(max_length=50, help_text="e.g., 'v1.0-agri-risk'")
    
    score_value = models.IntegerField(help_text="e.g., 300-850")
    status = models.CharField(max_length=20, choices=StatusChoices.choices, default=StatusChoices.DRAFT)
    
    calculated_at = models.DateTimeField(auto_now_add=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        db_table = 'credit_scores'
        ordering = ['-version']


class ProfileShareConsent(models.Model):
    """
    Audit trail for when a farmer allows a lender to view their profile.
    """
    profile = models.ForeignKey(CreditProfile, on_delete=models.CASCADE, related_name='share_consents')
    lender_name = models.CharField(max_length=255)
    consent_granted_at = models.DateTimeField(auto_now_add=True)
    consent_revoked_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'credit_share_consents'