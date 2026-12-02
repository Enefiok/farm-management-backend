from rest_framework import serializers
from .models import Product, ProductListing, BulkOffer


class ProductSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source='supplier.business_name', read_only=True)
    base_unit_name = serializers.CharField(source='base_unit.name', read_only=True)

    class Meta:
        model = Product
        fields = [
            'id', 'supplier', 'supplier_name', 'name', 'category', 'description', 
            'base_unit', 'base_unit_name', 'image', 'is_active', 'created_at'
        ]
        read_only_fields = ['id', 'supplier', 'created_at']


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

    class Meta:
        model = BulkOffer
        fields = [
            'id', 'listing', 'product_name', 'original_price', 'target_quantity', 
            'min_threshold', 'discounted_price_per_unit', 'expiry_date', 
            'terms_and_conditions', 'status', 'created_at'
        ]
        read_only_fields = ['id', 'status', 'created_at']