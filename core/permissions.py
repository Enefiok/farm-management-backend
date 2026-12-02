from rest_framework import permissions
from apps.farms.models import FarmMembership


class IsFarmMember(permissions.BasePermission):
    """
    Allows access only if the user has ANY membership in the target farm.
    Used for read-only or general farm endpoints.
    """
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        farm_pk = view.kwargs.get('farm_pk') or view.kwargs.get('pk')

        if not farm_pk:
            return True  # Let the view handle queryset scoping if no farm_pk in URL

        return FarmMembership.objects.filter(
            user=request.user,
            farm_id=farm_pk
        ).exists()


class HasFarmRole(permissions.BasePermission):
    """
    Reusable role permission.
    Fails closed if no farm_pk is in the URL. Does exactly one DB lookup per request.
    You can override `allowed_roles` on the view, or use the subclasses below.
    """
    allowed_roles = []

    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False

        farm_pk = view.kwargs.get('farm_pk')
        if not farm_pk:
            return False  # Fails closed

        # Allow the view to override the roles if needed
        allowed = getattr(view, 'allowed_roles', self.allowed_roles)
        if not allowed:
            return False

        return FarmMembership.objects.filter(
            user=request.user,
            farm_id=farm_pk,
            role__in=allowed
        ).exists()


# --- Pre-built Role Subclasses for the Matrix ---

class IsOwnerOrAdmin(HasFarmRole):
    allowed_roles = [FarmMembership.RoleChoices.OWNER, FarmMembership.RoleChoices.ADMINISTRATOR]

class IsAccountantOrAbove(HasFarmRole):
    allowed_roles = [
        FarmMembership.RoleChoices.OWNER,
        FarmMembership.RoleChoices.ADMINISTRATOR,
        FarmMembership.RoleChoices.ACCOUNTANT
    ]

class IsFarmManagerOrAbove(HasFarmRole):
    allowed_roles = [
        FarmMembership.RoleChoices.OWNER,
        FarmMembership.RoleChoices.ADMINISTRATOR,
        FarmMembership.RoleChoices.FARM_MANAGER,
        FarmMembership.RoleChoices.ACCOUNTANT
    ]


# =========================================================================
# PHASE 2: SUPPLIER PERMISSIONS
# =========================================================================

class IsSupplier(permissions.BasePermission):
    """
    Allows access only if the user has an approved SupplierProfile.
    """
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        from apps.accounts.models import SupplierProfile
        return SupplierProfile.objects.filter(
            user=request.user,
            onboarding_status=SupplierProfile.OnboardingStatus.APPROVED
        ).exists()


class IsSupplierOwner(permissions.BasePermission):
    """
    Allows access only if the user is a SUPPLIER_OWNER or SUPPLIER_MANAGER.
    """
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        from apps.accounts.models import Membership
        return Membership.objects.filter(
            user=request.user,
            role__in=[Membership.RoleChoices.SUPPLIER_OWNER, Membership.RoleChoices.SUPPLIER_MANAGER]
        ).exists()


class IsApprovedSupplier(permissions.BasePermission):
    """
    Allows access only if the user has an approved SupplierProfile
    AND is a supplier owner/manager in their account membership.
    """
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        from apps.accounts.models import SupplierProfile, Membership
        has_profile = SupplierProfile.objects.filter(
            user=request.user,
            onboarding_status=SupplierProfile.OnboardingStatus.APPROVED
        ).exists()
        has_role = Membership.objects.filter(
            user=request.user,
            role__in=[Membership.RoleChoices.SUPPLIER_OWNER, Membership.RoleChoices.SUPPLIER_MANAGER]
        ).exists()
        return has_profile and has_role


# =========================================================================
# PHASE 2: BANKING PERMISSIONS
# =========================================================================

class IsBankConnected(permissions.BasePermission):
    """
    Allows access only if the user has at least one active bank connection.
    """
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        farm_pk = view.kwargs.get('farm_pk')
        if not farm_pk:
            return False
        from apps.banking.models import BankConnection
        return BankConnection.objects.filter(
            user=request.user,
            farm_id=farm_pk,
            status='ACTIVE'
        ).exists()


# =========================================================================
# PHASE 2: CREDIT PERMISSIONS
# =========================================================================

class HasCreditAccess(permissions.BasePermission):
    """
    Allows access only if the user is an Owner or Administrator of the farm.
    Credit profiles contain sensitive financial data.
    """
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        farm_pk = view.kwargs.get('farm_pk')
        if not farm_pk:
            return False
        return FarmMembership.objects.filter(
            user=request.user,
            farm_id=farm_pk,
            role__in=[FarmMembership.RoleChoices.OWNER, FarmMembership.RoleChoices.ADMINISTRATOR]
        ).exists()


# =========================================================================
# PHASE 2: AI ADVISER PERMISSIONS
# =========================================================================

class HasAIAccess(permissions.BasePermission):
    """
    Allows access to the AI adviser for any authenticated farm member.
    """
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        farm_pk = view.kwargs.get('farm_pk')
        if not farm_pk:
            return False
        return FarmMembership.objects.filter(
            user=request.user,
            farm_id=farm_pk
        ).exists()