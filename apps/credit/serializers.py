from rest_framework import serializers
from .models import CreditProfile, CreditEvidence, CreditScore, ProfileShareConsent

class CreditEvidenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = CreditEvidence
        fields = '__all__'
        read_only_fields = ['id', 'created_at', 'updated_at']


class CreditScoreSerializer(serializers.ModelSerializer):
    class Meta:
        model = CreditScore
        fields = ['id', 'version', 'methodology_version', 'score_value', 'status', 'calculated_at']
        read_only_fields = fields


class CreditProfileSerializer(serializers.ModelSerializer):
    evidence = CreditEvidenceSerializer(many=True, read_only=True)
    latest_score = serializers.SerializerMethodField()

    class Meta:
        model = CreditProfile
        fields = ['id', 'farm', 'coverage_score', 'freshness_date', 'is_active', 'evidence', 'latest_score', 'created_at', 'updated_at']
        read_only_fields = ['id', 'farm', 'coverage_score', 'freshness_date', 'created_at', 'updated_at']

    def get_latest_score(self, obj):
        score = obj.scores.filter(status='APPROVED').first()
        if score:
            return CreditScoreSerializer(score).data
        return None


class ProfileShareConsentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProfileShareConsent
        fields = ['id', 'profile', 'lender_name', 'consent_granted_at', 'is_active']
        read_only_fields = ['id', 'profile', 'consent_granted_at']