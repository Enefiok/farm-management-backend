from django.db import models
from apps.accounts.models import SupplierProfile

class Product(models.Model):
    """
    A product defined by a supplier (e.g., Layer Mash, Vaccines, Drinkers).
    """
    class CategoryChoices(models.TextChoices):
        FEED = 'FEED', 'Feed & Nutrition'
        VET = 'VET', 'Veterinary & Health'
        EQUIPMENT = 'EQUIPMENT', 'Equipment & Housing'
        OTHER = 'OTHER', 'Other'

    supplier = models.ForeignKey(
        SupplierProfile, 
        on_delete=models.CASCADE, 
        related_name='products'
    )
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=20, choices=CategoryChoices.choices)
    description = models.TextField(blank=True, null=True)
    # Link to the global Unit model from the catalog app
    base_unit = models.ForeignKey('catalog.Unit', on_delete=models.PROTECT, help_text="e.g., Bag, Crate, Piece")
    image = models.ImageField(upload_to='product_images/', blank=True, null=True)
    is_active = models.BooleanField(default=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'marketplace_products'

    def __str__(self):
        return f"{self.name} ({self.supplier.business_name})"


class ProductListing(models.Model):
    """
    A specific active listing for a product, including current price, stock, and location.
    A supplier can have multiple listings for the same product (e.g., different locations).
    """
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='listings')
    price_per_unit = models.DecimalField(max_digits=10, decimal_places=2)
    stock_quantity = models.DecimalField(max_digits=12, decimal_places=2)
    location = models.CharField(max_length=255, help_text="Delivery origin or warehouse location")
    available_from = models.DateField()
    available_until = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'marketplace_listings'

    def __str__(self):
        return f"{self.product.name} listing at {self.price_per_unit}"


class BulkOffer(models.Model):
    """
    A bulk discount offer created by a supplier for a specific listing.
    Farmers can join this offer (handled in Sprint 3: Group Orders).
    """
    class StatusChoices(models.TextChoices):
        OPEN = 'OPEN', 'Open'
        MET = 'MET', 'Threshold Met'
        CLOSED = 'CLOSED', 'Closed'
        CANCELLED = 'CANCELLED', 'Cancelled'

    listing = models.ForeignKey(ProductListing, on_delete=models.CASCADE, related_name='bulk_offers')
    target_quantity = models.DecimalField(max_digits=12, decimal_places=2, help_text="Total quantity needed for the discount")
    min_threshold = models.DecimalField(max_digits=12, decimal_places=2, help_text="Minimum quantity to activate the offer")
    discounted_price_per_unit = models.DecimalField(max_digits=10, decimal_places=2)
    expiry_date = models.DateTimeField()
    terms_and_conditions = models.TextField(blank=True, null=True)
    
    status = models.CharField(max_length=20, choices=StatusChoices.choices, default=StatusChoices.OPEN)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'marketplace_bulk_offers'

    def __str__(self):
        return f"Bulk offer for {self.listing.product.name} (Status: {self.status})"