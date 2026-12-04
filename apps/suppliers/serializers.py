from rest_framework import serializers
from apps.accounts.models import SupplierProfile


class SupplierProfileSerializer(serializers.ModelSerializer):
    """Full serializer for viewing the supplier profile."""
    
    # NEW: Boolean flag for the UI
    is_verified = serializers.SerializerMethodField()

    class Meta:
        model = SupplierProfile
        fields = [
            'id', 'user', 'account', 'business_name', 'business_type',
            'registration_number', 'tax_id', 'address', 'phone', 'website',
            'onboarding_status', 'is_verified', 'reviewed_by', 'reviewed_at', 'rejection_reason',
            'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'user', 'account', 'onboarding_status', 'is_verified',
            'reviewed_by', 'reviewed_at', 'rejection_reason',
            'created_at', 'updated_at'
        ]

    def get_is_verified(self, obj):
        return obj.onboarding_status == 'APPROVED'


class SupplierOnboardingSerializer(serializers.ModelSerializer):
    """Serializer for the initial onboarding application. 
    Users can only submit business details, not status or review fields."""
    class Meta:
        model = SupplierProfile
        fields = [
            'business_name', 'business_type', 'registration_number', 
            'tax_id', 'address', 'phone', 'website'
        ]