from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.response import Response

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

class SupplierProductListView(generics.ListAPIView):
    """
    GET /api/marketplace/supplier/products/
    List all products owned by the logged-in supplier.
    """
    serializer_class = ProductSerializer
    permission_classes = [permissions.IsAuthenticated, IsApprovedSupplier]

    def get_queryset(self):
        return Product.objects.filter(
            supplier=self.request.user.supplier_profile
        ).order_by('-created_at')


class SupplierProductCreateView(generics.CreateAPIView):
    """
    POST /api/marketplace/supplier/products/create/
    Create a new product for the logged-in supplier.
    """
    serializer_class = ProductSerializer
    permission_classes = [permissions.IsAuthenticated, IsApprovedSupplier]

    def perform_create(self, serializer):
        serializer.save(supplier=self.request.user.supplier_profile)


class SupplierProductDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET /api/marketplace/supplier/products/<id>/ - View product
    PATCH /api/marketplace/supplier/products/<id>/ - Update product
    DELETE /api/marketplace/supplier/products/<id>/ - Delete product
    """
    serializer_class = ProductSerializer
    permission_classes = [permissions.IsAuthenticated, IsApprovedSupplier]

    def get_queryset(self):
        # Only allow access to products owned by the logged-in supplier
        return Product.objects.filter(supplier=self.request.user.supplier_profile)


class SupplierListingListView(generics.ListAPIView):
    """
    GET /api/marketplace/supplier/listings/
    List all listings for products owned by the logged-in supplier.
    """
    serializer_class = ProductListingSerializer
    permission_classes = [permissions.IsAuthenticated, IsApprovedSupplier]

    def get_queryset(self):
        return ProductListing.objects.filter(
            product__supplier=self.request.user.supplier_profile
        ).select_related('product').order_by('-id')


class SupplierListingCreateView(generics.CreateAPIView):
    """
    POST /api/marketplace/supplier/listings/create/
    Create a new listing for a product owned by the logged-in supplier.
    """
    serializer_class = ProductListingSerializer
    permission_classes = [permissions.IsAuthenticated, IsApprovedSupplier]

    def perform_create(self, serializer):
        product = serializer.validated_data.get('product')
        # Security check: Ensure the product belongs to this supplier
        if product and product.supplier != self.request.user.supplier_profile:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You can only create listings for your own products.")
        serializer.save()


class SupplierListingDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET /api/marketplace/supplier/listings/<id>/ - View listing
    PATCH /api/marketplace/supplier/listings/<id>/ - Update listing
    DELETE /api/marketplace/supplier/listings/<id>/ - Delete listing
    """
    serializer_class = ProductListingSerializer
    permission_classes = [permissions.IsAuthenticated, IsApprovedSupplier]

    def get_queryset(self):
        # Only allow access to listings for products owned by the logged-in supplier
        return ProductListing.objects.filter(
            product__supplier=self.request.user.supplier_profile
        )


class SupplierOfferListView(generics.ListAPIView):
    """
    GET /api/marketplace/supplier/offers/
    List all bulk offers for listings owned by the logged-in supplier.
    """
    serializer_class = BulkOfferSerializer
    permission_classes = [permissions.IsAuthenticated, IsApprovedSupplier]

    def get_queryset(self):
        return BulkOffer.objects.filter(
            listing__product__supplier=self.request.user.supplier_profile
        ).select_related('listing', 'listing__product').order_by('-created_at')


class SupplierOfferCreateView(generics.CreateAPIView):
    """
    POST /api/marketplace/supplier/offers/create/
    Create a new bulk offer for a listing owned by the logged-in supplier.
    """
    serializer_class = BulkOfferSerializer
    permission_classes = [permissions.IsAuthenticated, IsApprovedSupplier]

    def perform_create(self, serializer):
        listing = serializer.validated_data.get('listing')
        # Security check: Ensure the listing belongs to this supplier
        if listing and listing.product.supplier != self.request.user.supplier_profile:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You can only create offers for your own listings.")
        serializer.save()


class SupplierOfferDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET /api/marketplace/supplier/offers/<id>/ - View offer
    PATCH /api/marketplace/supplier/offers/<id>/ - Update offer
    DELETE /api/marketplace/supplier/offers/<id>/ - Delete offer
    """
    serializer_class = BulkOfferSerializer
    permission_classes = [permissions.IsAuthenticated, IsApprovedSupplier]

    def get_queryset(self):
        # Only allow access to offers for listings owned by the logged-in supplier
        return BulkOffer.objects.filter(
            listing__product__supplier=self.request.user.supplier_profile
        )