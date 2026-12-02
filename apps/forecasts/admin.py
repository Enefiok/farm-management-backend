from django.contrib import admin
from .models import Target


@admin.register(Target)
class TargetAdmin(admin.ModelAdmin):
    list_display = ('farm', 'metric', 'month', 'target_value')
    list_filter = ('metric',)