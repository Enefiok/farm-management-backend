from django.utils import timezone
from decimal import Decimal
from apps.transactions.models import Sale, Expense
from apps.banking.models import BankConnection
from .models import CreditProfile, CreditEvidence

class CreditAggregationService:
    
    @staticmethod
    def update_profile(farm_id):
        """
        Pulls data from various apps to build the CreditEvidence for a farm.
        """
        profile, created = CreditProfile.objects.get_or_create(farm_id=farm_id)
        profile.freshness_date = timezone.now()
        
        total_categories = 5
        verified_categories = 0

        # 1. Sales Evidence
        total_sales = Sale.objects.filter(farm_id=farm_id).aggregate(total=models.Sum('total_amount'))['total'] or 0
        CreditEvidence.objects.update_or_create(
            profile=profile, category='SALES', title='Total Lifetime Sales',
            defaults={'value': total_sales, 'unit': 'NGN', 'provenance': 'Internal Records', 'verification_status': 'VERIFIED'}
        )
        if total_sales > 0: verified_categories += 1

        # 2. Banking Evidence
        active_connections = BankConnection.objects.filter(farm_id=farm_id, consent_status='ACTIVE').count()
        CreditEvidence.objects.update_or_create(
            profile=profile, category='BANKING', title='Active Bank Connections',
            defaults={'value': active_connections, 'provenance': 'Open Banking Sync', 'verification_status': 'VERIFIED' if active_connections > 0 else 'UNVERIFIED'}
        )
        if active_connections > 0: verified_categories += 1

        # 3. Expenses Evidence
        total_expenses = Expense.objects.filter(farm_id=farm_id).aggregate(total=models.Sum('amount'))['total'] or 0
        CreditEvidence.objects.update_or_create(
            profile=profile, category='EXPENSES', title='Total Lifetime Expenses',
            defaults={'value': total_expenses, 'unit': 'NGN', 'provenance': 'Internal Records', 'verification_status': 'VERIFIED'}
        )
        if total_expenses > 0: verified_categories += 1

        # Update Coverage Score
        profile.coverage_score = Decimal((verified_categories / total_categories) * 100)
        profile.save()
        
        return profile

# Need to import models at the top for the aggregation service to work properly
from django.db import models