import logging
from decimal import Decimal
from datetime import timedelta
from django.db.models import Q
from django.utils import timezone
from apps.transactions.models import Sale, Purchase, Expense
from .models import MatchCandidate

logger = logging.getLogger(__name__)

class ReconciliationService:
    
    @staticmethod
    def generate_candidates(farm_id, start_date, end_date):
        """
        The Matching Engine.
        Finds unmatched bank transactions and suggests links to internal records 
        based on Amount, Date, and Description/Reference.
        """
        from apps.banking.models import BankTransaction
        
        # 1. Get bank transactions that don't already have a CONFIRMED match
        matched_txn_ids = MatchCandidate.objects.filter(
            status=MatchCandidate.StatusChoices.CONFIRMED
        ).values_list('bank_transaction_id', flat=True)
        
        bank_txns = BankTransaction.objects.filter(
            connection__farm_id=farm_id,
            date__gte=start_date,
            date__lte=end_date
        ).exclude(id__in=matched_txn_ids)

        candidates_created = 0

        for txn in bank_txns:
            # 2. Find potential internal records
            # We look for records within a 3-day window of the bank transaction
            date_window_start = txn.date - timedelta(days=3)
            date_window_end = txn.date + timedelta(days=3)

            potential_sales = Sale.objects.filter(farm_id=farm_id, event_date__gte=date_window_start, event_date__lte=date_window_end)
            potential_purchases = Purchase.objects.filter(farm_id=farm_id, event_date__gte=date_window_start, event_date__lte=date_window_end)
            potential_expenses = Expense.objects.filter(farm_id=farm_id, event_date__gte=date_window_start, event_date__lte=date_window_end)

            # 3. Score and create candidates
            ReconciliationService._score_and_create(txn, potential_sales, MatchCandidate.RecordTypeChoices.SALE)
            ReconciliationService._score_and_create(txn, potential_purchases, MatchCandidate.RecordTypeChoices.PURCHASE)
            ReconciliationService._score_and_create(txn, potential_expenses, MatchCandidate.RecordTypeChoices.EXPENSE)
            candidates_created += 1 # Simplified counter

        return candidates_created

    @staticmethod
    def _score_and_create(txn, queryset, record_type):
        for record in queryset:
            score = Decimal('0.00')
            
            # Amount Match (50 points for exact, 30 for within 5%)
            amount_diff = abs(record.total_amount - txn.amount)
            if amount_diff == 0:
                score += Decimal('50.00')
            elif amount_diff / txn.amount < Decimal('0.05'):
                score += Decimal('30.00')
                
            # Date Match (30 points for exact, 15 for within 1 day)
            date_diff = abs((record.event_date - txn.date).days)
            if date_diff == 0:
                score += Decimal('30.00')
            elif date_diff <= 1:
                score += Decimal('15.00')
                
            # Description/Reference Match (20 points)
            # Very basic string inclusion check
            if txn.description and txn.description.lower() in str(record).lower():
                score += Decimal('20.00')
                
            # Only create if score is high enough to be a "Suggestion"
            if score >= Decimal('50.00'):
                MatchCandidate.objects.get_or_create(
                    bank_transaction=txn,
                    internal_record_type=record_type,
                    internal_record_id=record.id,
                    defaults={'match_score': score}
                )