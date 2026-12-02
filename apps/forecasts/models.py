from django.conf import settings
from django.db import models


class TargetMetric(models.TextChoices):
    EGGS_SALEABLE = 'EGGS_SALEABLE', 'Saleable eggs'
    REVENUE = 'REVENUE', 'Revenue'
    EXPENSES = 'EXPENSES', 'Expenses'
    GROSS_PROFIT = 'GROSS_PROFIT', 'Gross profit'


class Target(models.Model):
    """A monthly goal for a farm. `month` is always the 1st day of that month."""
    farm = models.ForeignKey('farms.Farm', on_delete=models.CASCADE, related_name='targets')
    metric = models.CharField(max_length=20, choices=TargetMetric.choices)
    month = models.DateField(help_text="First day of the target month.")
    target_value = models.DecimalField(max_digits=14, decimal_places=2)
    notes = models.TextField(blank=True, null=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='targets_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'farm_targets'
        ordering = ['-month', 'metric']
        constraints = [
            models.UniqueConstraint(fields=['farm', 'metric', 'month'], name='uniq_target_per_farm_metric_month'),
        ]

    def __str__(self):
        return f"{self.metric} {self.month:%Y-%m} = {self.target_value}"