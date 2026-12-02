from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsApprovedSupplier
from .models import Product, ProductListing, BulkOffer
from .serializers import ProductSerializer, ProductListingSerializer, BulkOfferSerializer


# --- PUBLIC / FARMER FACING VIEWS ---

class ProductCatalogueView(generics.ListAPIView):
    """
    GET /api/marketplace/products/
    Browse active products and their listings.
    """
    serializer_class = ProductSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        # Only show active products from approved suppliers
        return Product.objects.filter(
            is_active=True, 
            supplier__onboarding_status='APPROVED'
        ).prefetch_related('listings')


class BulkOfferDiscoveryView(generics.ListAPIView):
    """
    GET /api/marketplace/offers/
    Farmers browse available bulk offers.
    """
    serializer_class = BulkOfferSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return BulkOffer.objects.filter(
            status='OPEN',
            expiry_date__gt=timezone.now(),
            listing__is_active=True,
            listing__product__is_active=True
        ).select_related('listing', 'listing__product')


# --- SUPPLIER MANAGEMENT VIEWS ---

class SupplierProductManageView(APIView):
    """
    POST /api/marketplace/supplier/products/ (Create product)
    GET /api/marketplace/supplier/products/ (List own products)
    """
    permission_classes = [permissions.IsAuthenticated, IsApprovedSupplier]

    def get(self, request):
        products = Product.objects.filter(supplier=request.user.supplier_profile)
        serializer = ProductSerializer(products, many=True)
        return Response(serializer.data)

    def post(self, request):
        serializer = ProductSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Force the supplier to be the logged-in user's profile
        serializer.save(supplier=request.user.supplier_profile)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class SupplierListingManageView(APIView):
    """
    POST /api/marketplace/supplier/listings/ (Create listing for a product)
    """
    permission_classes = [permissions.IsAuthenticated, IsApprovedSupplier]

    def post(self, request):
        serializer = ProductListingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        # Security check: Ensure the product belongs to this supplier
        product_id = serializer.validated_data['product'].id
        if not Product.objects.filter(id=product_id, supplier=request.user.supplier_profile).exists():
            return Response(
                {"error": "You can only create listings for your own products."},
                status=status.HTTP_403_FORBIDDEN
            )
            
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class SupplierBulkOfferManageView(APIView):
    """
    POST /api/marketplace/supplier/offers/ (Create bulk offer for a listing)
    """
    permission_classes = [permissions.IsAuthenticated, IsApprovedSupplier]

    def post(self, request):
        serializer = BulkOfferSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        # Security check: Ensure the listing belongs to this supplier
        listing_id = serializer.validated_data['listing'].id
        if not ProductListing.objects.filter(
            id=listing_id, 
            product__supplier=request.user.supplier_profile
        ).exists():
            return Response(
                {"error": "You can only create offers for your own listings."},
                status=status.HTTP_403_FORBIDDEN
            )
            
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)