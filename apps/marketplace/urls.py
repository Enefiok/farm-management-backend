from django.urls import path
from . import views

urlpatterns = [
    # Public / Farmer Facing
    path('products/', views.ProductCatalogueView.as_view(), name='marketplace-products'),
    path('offers/', views.BulkOfferDiscoveryView.as_view(), name='marketplace-offers'),

    # Supplier Management - Products
    path('supplier/products/', views.SupplierProductListView.as_view(), name='supplier-product-list'),
    path('supplier/products/create/', views.SupplierProductCreateView.as_view(), name='supplier-product-create'),
    path('supplier/products/<int:pk>/', views.SupplierProductDetailView.as_view(), name='supplier-product-detail'),

    # Supplier Management - Listings
    path('supplier/listings/', views.SupplierListingListView.as_view(), name='supplier-listing-list'),
    path('supplier/listings/create/', views.SupplierListingCreateView.as_view(), name='supplier-listing-create'),
    path('supplier/listings/<int:pk>/', views.SupplierListingDetailView.as_view(), name='supplier-listing-detail'),

    # Supplier Management - Bulk Offers
    path('supplier/offers/', views.SupplierOfferListView.as_view(), name='supplier-offer-list'),
    path('supplier/offers/create/', views.SupplierOfferCreateView.as_view(), name='supplier-offer-create'),
    path('supplier/offers/<int:pk>/', views.SupplierOfferDetailView.as_view(), name='supplier-offer-detail'),
]