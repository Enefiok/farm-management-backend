from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import SupplierProfile, Membership
from .serializers import SupplierProfileSerializer, SupplierOnboardingSerializer


class SupplierOnboardingView(APIView):
    """
    POST /api/suppliers/onboard/
    Allows an authenticated user to apply to become a supplier.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        if SupplierProfile.objects.filter(user=request.user).exists():
            return Response(
                {"error": "You already have a supplier profile application."},
                status=status.HTTP_400_BAD_REQUEST
            )

        serializer = SupplierOnboardingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        membership = Membership.objects.filter(user=request.user).first()
        if not membership:
            return Response(
                {"error": "User must belong to an account to apply as a supplier."},
                status=status.HTTP_400_BAD_REQUEST
            )

        serializer.save(user=request.user, account=membership.account)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class SupplierProfileView(APIView):
    """
    GET /api/suppliers/profile/ - View own profile.
    PATCH /api/suppliers/profile/ - Update own profile details.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            profile = SupplierProfile.objects.get(user=request.user)
            return Response(SupplierProfileSerializer(profile).data)
        except SupplierProfile.DoesNotExist:
            return Response(
                {"error": "Supplier profile not found. Please complete onboarding."},
                status=status.HTTP_404_NOT_FOUND
            )

    def patch(self, request):
        try:
            profile = SupplierProfile.objects.get(user=request.user)
            # Prevent updating status or review fields via this endpoint
            serializer = SupplierProfileSerializer(profile, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data)
        except SupplierProfile.DoesNotExist:
            return Response(
                {"error": "Supplier profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )


class SupplierApprovalView(APIView):
    """
    POST /api/suppliers/<pk>/review/
    Platform admin approves or rejects a supplier application.
    Body: {"action": "approve" or "reject", "reason": "optional reason if rejected"}
    """
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk):
        try:
            profile = SupplierProfile.objects.get(pk=pk)
            action = request.data.get('action')
            reason = request.data.get('reason', '')

            if action not in ['approve', 'reject']:
                return Response(
                    {"error": "Invalid action. Use 'approve' or 'reject'."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            profile.reviewed_by = request.user
            profile.reviewed_at = timezone.now()

            if action == 'approve':
                profile.onboarding_status = SupplierProfile.OnboardingStatus.APPROVED
                profile.rejection_reason = None
                # Upgrade their account membership role to SUPPLIER_OWNER
                Membership.objects.filter(user=profile.user).update(
                    role=Membership.RoleChoices.SUPPLIER_OWNER
                )
            elif action == 'reject':
                profile.onboarding_status = SupplierProfile.OnboardingStatus.REJECTED
                profile.rejection_reason = reason

            profile.save()
            return Response({"message": f"Supplier application {action}d successfully."})

        except SupplierProfile.DoesNotExist:
            return Response(
                {"error": "Supplier profile not found."},
                status=status.HTTP_404_NOT_FOUND
            )