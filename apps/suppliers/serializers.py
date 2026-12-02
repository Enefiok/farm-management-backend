from rest_framework import serializers
from apps.accounts.models import SupplierProfile


class SupplierProfileSerializer(serializers.ModelSerializer):
    """Full serializer for viewing the supplier profile."""
    class Meta:
        model = SupplierProfile
        fields = [
            'id', 'user', 'account', 'business_name', 'business_type',
            'registration_number', 'tax_id', 'address', 'phone', 'website',
            'onboarding_status', 'reviewed_by', 'reviewed_at', 'rejection_reason',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'user', 'account', 'onboarding_status', 
            'reviewed_by', 'reviewed_at', 'rejection_reason',
            'created_at', 'updated_at'
        ]


class SupplierOnboardingSerializer(serializers.ModelSerializer):
    """Serializer for the initial onboarding application. 
    Users can only submit business details, not status or review fields."""
    class Meta:
        model = SupplierProfile
        fields = [
            'business_name', 'business_type', 'registration_number', 
            'tax_id', 'address', 'phone', 'website'
        ]