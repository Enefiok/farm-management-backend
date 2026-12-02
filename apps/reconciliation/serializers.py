from rest_framework import serializers
from .models import MatchCandidate, ReconciliationLog

class MatchCandidateSerializer(serializers.ModelSerializer):
    bank_date = serializers.DateField(source='bank_transaction.date', read_only=True)
    bank_amount = serializers.DecimalField(source='bank_transaction.amount', max_digits=14, decimal_places=2, read_only=True)
    bank_description = serializers.CharField(source='bank_transaction.description', read_only=True)

    class Meta:
        model = MatchCandidate
        fields = [
            'id', 'bank_transaction', 'bank_date', 'bank_amount', 'bank_description',
            'internal_record_type', 'internal_record_id', 'match_score', 
            'status', 'reviewed_by', 'reviewed_at', 'notes', 'created_at'
        ]
        read_only_fields = ['id', 'bank_transaction', 'bank_date', 'bank_amount', 'bank_description', 'created_at']


class MatchReviewSerializer(serializers.ModelSerializer):
    """Used for the manual review queue actions."""
    class Meta:
        model = MatchCandidate
        fields = ['status', 'notes']