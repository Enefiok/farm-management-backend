from django.db import models
from apps.farms.models import Farm
from apps.catalog.models import Item
from core.models import BaseModel


class Flock(models.Model):
    """A distinct group of birds (SRS 5, 8.2)"""
    class StageChoices(models.TextChoices):
        CHICK = 'Chick', 'Chick'
        GROWER = 'Grower', 'Grower'
        PULLET = 'Pullet', 'Pullet'
        LAYER = 'Layer', 'Layer'
        SPENT_HEN = 'Spent hen', 'Spent hen'

    class StatusChoices(models.TextChoices):
        ACTIVE = 'Active', 'Active'
        SOLD_OUT = 'Sold out', 'Sold out'
        CLOSED = 'Closed', 'Closed'

    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name='flocks')
    identifier = models.CharField(max_length=50, help_text="e.g., 'Flock A', 'Batch 2026-1'")
    breed = models.CharField(max_length=100, blank=True, null=True)
    arrival_date = models.DateField()
    age_at_arrival = models.PositiveIntegerField(null=True, blank=True, help_text="Age in weeks/days at arrival")
    initial_count = models.PositiveIntegerField()
    
    # NEW: Flock acquisition cost
    acquisition_cost = models.DecimalField(
        max_digits=12, 
        decimal_places=2, 
        default=0, 
        help_text="Total cost to acquire this flock (e.g., cost of day-old chicks)."
    )
    
    stage = models.CharField(max_length=20, choices=StageChoices.choices, default=StageChoices.CHICK)
    status = models.CharField(max_length=20, choices=StatusChoices.choices, default=StatusChoices.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'operations_flocks'
        unique_together = ('farm', 'identifier')

    def __str__(self):
        return self.identifier

    @property
    def current_count(self):
        """Calculates current birds: initial_count minus mortality AND sold birds."""
        mortality = self.activities.filter(activity_type='MORTALITY').aggregate(total=models.Sum('quantity'))['total'] or 0
        sold = self.sales.aggregate(total=models.Sum('quantity'))['total'] or 0
        return max(0, self.initial_count - int(mortality) - int(sold))

    @property
    def mortality_rate(self):
        """Calculates mortality rate as a percentage of initial_count."""
        if self.initial_count == 0:
            return 0.0
        mortality = self.activities.filter(activity_type='MORTALITY').aggregate(total=models.Sum('quantity'))['total'] or 0
        return round((mortality / self.initial_count) * 100, 1)

    # NEW: Helper for HHEP and ROI Reports
    @property
    def total_eggs_produced(self):
        """Total saleable eggs produced by this flock."""
        total = self.production_records.aggregate(total=models.Sum('quantity_saleable'))['total'] or 0
        return float(total)

    # NEW: Helper for Flock ROI Report
    @property
    def total_revenue(self):
        """Total revenue generated from sales linked to this flock."""
        # Sums the 'total' of all sale lines linked to this flock
        revenue = self.sales.aggregate(total=models.Sum('total'))['total'] or 0
        return float(revenue)


class ProductionRecord(BaseModel):
    """Egg collection (SRS 5, 8.6)"""
    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name='production_records')
    flock = models.ForeignKey(Flock, on_delete=models.SET_NULL, null=True, blank=True, related_name='production_records')
    item = models.ForeignKey(Item, on_delete=models.PROTECT, limit_choices_to={'category': 'EGG'})
    quantity_collected = models.DecimalField(max_digits=10, decimal_places=2)
    quantity_damaged = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    quantity_saleable = models.DecimalField(max_digits=10, decimal_places=2)
    
    # Unit field for packaging
    unit = models.CharField(max_length=50, blank=True, null=True, help_text="e.g. Loose eggs, Tray, Crate") 
    
    # Financial tracking for production cost
    production_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Total cost to produce this batch")
    cost_per_unit = models.DecimalField(max_digits=10, decimal_places=4, default=0, help_text="Cost per saleable unit (base unit)")
    
    notes = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'operations_production'
        # Index added for Forecasting performance
        indexes = [models.Index(fields=['farm', 'event_date'], name='production_farm_date_idx')]


class FarmActivity(BaseModel):
    """Feed consumption, mortality, vaccination, loss (SRS 5, 8.7)"""
    class ActivityTypeChoices(models.TextChoices):
        FEED_CONSUMPTION = 'FEED_CONSUMPTION', 'Feed Consumption'
        MORTALITY = 'MORTALITY', 'Mortality'
        VACCINATION = 'VACCINATION', 'Vaccination'
        MEDICATION = 'MEDICATION', 'Medication'
        FLOCK_CHANGE = 'FLOCK_CHANGE', 'Flock Change'
        LOSS = 'LOSS', 'Loss/Spoilage'
        OTHER = 'OTHER', 'Other'

    farm = models.ForeignKey(Farm, on_delete=models.CASCADE, related_name='activities')
    flock = models.ForeignKey(Flock, on_delete=models.SET_NULL, null=True, blank=True, related_name='activities')
    activity_type = models.CharField(max_length=20, choices=ActivityTypeChoices.choices)
    item = models.ForeignKey(Item, on_delete=models.PROTECT, null=True, blank=True)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    
    # Track the cost of consumed items at time of consumption
    unit_cost_at_consumption = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True, help_text="Cost per unit at time of consumption")
    total_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Total cost of this activity")
    
    notes = models.TextField(blank=True, null=True)

    class Meta:
        db_table = 'operations_activities'
        # Indexes added for Forecasting and Reporting performance
        indexes = [
            models.Index(fields=['farm', 'event_date'], name='activity_farm_date_idx'),
            models.Index(fields=['flock', 'activity_type'], name='activity_flock_type_idx'),
        ]