from django.urls import path
from . import views

urlpatterns = [
    # Public / Farmer Facing
    path('products/', views.ProductCatalogueView.as_view(), name='marketplace-products'),
    path('offers/', views.BulkOfferDiscoveryView.as_view(), name='marketplace-offers'),

    # Supplier Management
    path('supplier/products/', views.SupplierProductManageView.as_view(), name='supplier-manage-products'),
    path('supplier/listings/', views.SupplierListingManageView.as_view(), name='supplier-manage-listings'),
    path('supplier/offers/', views.SupplierBulkOfferManageView.as_view(), name='supplier-manage-offers'),
]