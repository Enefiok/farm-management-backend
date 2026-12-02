from rest_framework import serializers

from .models import Target


class MonthField(serializers.DateField):
    """Accepts '2026-11' or '2026-11-01'. Always stored as the 1st of the month."""

    def to_internal_value(self, value):
        if isinstance(value, str) and len(value.strip()) == 7:
            value = value.strip() + '-01'
        return super().to_internal_value(value).replace(day=1)

    def to_representation(self, value):
        return value.strftime('%Y-%m')


class TargetSerializer(serializers.ModelSerializer):
    month = MonthField()

    class Meta:
        model = Target
        fields = ['id', 'metric', 'month', 'target_value', 'notes', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']

    def validate_target_value(self, value):
        if value <= 0:
            raise serializers.ValidationError("Target must be greater than zero.")
        return value