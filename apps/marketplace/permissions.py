from rest_framework.permissions import BasePermission

class IsApprovedSupplier(BasePermission):
    """A supplier may manage their own catalogue only once their profile is APPROVED."""
    message = "You must be an approved supplier to access this."
    def has_permission(self, request, view):
        prof = getattr(request.user, "supplier_profile", None)
        return bool(prof and prof.onboarding_status == "APPROVED")