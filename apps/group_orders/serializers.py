from rest_framework import serializers
from .models import GroupOrder, Reservation, FulfilmentRecord

class ReservationSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source='user.email', read_only=True)
    farm_name = serializers.CharField(source='farm.name', read_only=True)

    class Meta:
        model = Reservation
        fields = ['id', 'group_order', 'user', 'user_email', 'farm', 'farm_name', 'quantity', 'status', 'created_at']
        read_only_fields = ['id', 'user', 'status', 'created_at']


class GroupOrderSerializer(serializers.ModelSerializer):
    offer_details = serializers.SerializerMethodField()
    reservations_count = serializers.IntegerField(source='reservations.count', read_only=True)

    class Meta:
        model = GroupOrder
        fields = [
            'id', 'offer', 'offer_details', 'reserved_quantity', 'paid_quantity', 
            'fulfilled_quantity', 'status', 'deadline', 'reservations_count', 'created_at'
        ]
        read_only_fields = ['id', 'reserved_quantity', 'paid_quantity', 'fulfilled_quantity', 'status', 'created_at']

    def get_offer_details(self, obj):
        return {
            "product": obj.offer.listing.product.name,
            "target": obj.offer.target_quantity,
            "min_threshold": obj.offer.min_threshold,
            "discounted_price": obj.offer.discounted_price_per_unit
        }


class FulfilmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = FulfilmentRecord
        fields = ['id', 'group_order', 'delivery_date', 'quantity_delivered', 'notes', 'is_disputed', 'dispute_reason']
        read_only_fields = ['id', 'created_at']