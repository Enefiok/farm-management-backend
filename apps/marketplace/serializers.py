from rest_framework import serializers
from .models import Product, ProductListing, BulkOffer


class ProductSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source='supplier.business_name', read_only=True)
    base_unit_name = serializers.CharField(source='base_unit.name', read_only=True)
    
    # NEW: Boolean flag for the frontend to show the "Verified" badge
    supplier_is_verified = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            'id', 'supplier', 'supplier_name', 'supplier_is_verified', 'name', 'category', 'description', 
            'base_unit', 'base_unit_name', 'image', 'is_active', 'created_at'
        ]
        read_only_fields = ['id', 'supplier', 'created_at']

    def get_supplier_is_verified(self, obj):
        return obj.supplier.onboarding_status == 'APPROVED'


class ProductListingSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)

    class Meta:
        model = ProductListing
        fields = [
            'id', 'product', 'product_name', 'price_per_unit', 'stock_quantity', 
            'location', 'available_from', 'available_until', 'is_active'
        ]


class BulkOfferSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='listing.product.name', read_only=True)
    original_price = serializers.DecimalField(source='listing.price_per_unit', max_digits=10, decimal_places=2, read_only=True)

    # NEW: Progress bar data pulled directly from the related GroupOrder
    reserved_quantity = serializers.SerializerMethodField()
    paid_quantity = serializers.SerializerMethodField()
    progress_percentage = serializers.SerializerMethodField()

    class Meta:
        model = BulkOffer
        fields = [
            'id', 'listing', 'product_name', 'original_price', 'target_quantity', 
            'min_threshold', 'discounted_price_per_unit', 'expiry_date', 
            'terms_and_conditions', 'status', 'created_at',
            'reserved_quantity', 'paid_quantity', 'progress_percentage'
        ]
        read_only_fields = ['id', 'status', 'created_at']

    def get_reserved_quantity(self, obj):
        """Fetches reserved quantity from the GroupOrder if it exists."""
        if hasattr(obj, 'group_order'):
            return obj.group_order.reserved_quantity
        return "0.00"

    def get_paid_quantity(self, obj):
        """Fetches paid quantity from the GroupOrder if it exists."""
        if hasattr(obj, 'group_order'):
            return obj.group_order.paid_quantity
        return "0.00"

    def get_progress_percentage(self, obj):
        """Calculates the percentage for the UI progress bar."""
        if hasattr(obj, 'group_order') and obj.target_quantity > 0:
            percentage = (obj.group_order.reserved_quantity / obj.target_quantity) * 100
            return float(min(percentage, 100.0))
        return 0.0