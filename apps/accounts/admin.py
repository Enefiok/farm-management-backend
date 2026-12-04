from django.contrib import admin
from .models import Account, Membership, Invitation, SupplierProfile

@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ('name', 'created_at')

@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ('user', 'account', 'role', 'joined_at')

@admin.register(Invitation)
class InvitationAdmin(admin.ModelAdmin):
    list_display = ('email', 'farm', 'role', 'status', 'expires_at')
    list_filter = ('status', 'role')

@admin.register(SupplierProfile)
class SupplierProfileAdmin(admin.ModelAdmin):
    list_display = ('business_name', 'user', 'business_type', 'onboarding_status', 'created_at')
    list_filter = ('onboarding_status', 'business_type')
    search_fields = ('business_name', 'user__email')
    readonly_fields = ('created_at', 'updated_at')