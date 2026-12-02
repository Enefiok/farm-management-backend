from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsOwnerOrAdmin
from .models import CreditProfile, CreditEvidence, ProfileShareConsent
from .serializers import CreditProfileSerializer, ProfileShareConsentSerializer
from .services import CreditAggregationService


class CreditProfileView(APIView):
    """
    GET /api/credit/profile/?farm_id=10
    POST /api/credit/profile/?farm_id=10 (Triggers aggregation/update)
    """
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrAdmin]

    def get(self, request):
        farm_id = request.query_params.get('farm_id')
        if not farm_id:
            return Response({"error": "farm_id is required."}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            profile = CreditProfile.objects.get(farm_id=farm_id)
            return Response(CreditProfileSerializer(profile).data)
        except CreditProfile.DoesNotExist:
            return Response({"error": "Profile not found. Run aggregation first."}, status=status.HTTP_404_NOT_FOUND)

    def post(self, request):
        farm_id = request.query_params.get('farm_id')
        if not farm_id:
            return Response({"error": "farm_id is required."}, status=status.HTTP_400_BAD_REQUEST)
            
        profile = CreditAggregationService.update_profile(farm_id)
        return Response(CreditProfileSerializer(profile).data, status=status.HTTP_200_OK)


class DisputeEvidenceView(APIView):
    """
    POST /api/credit/evidence/<pk>/dispute/
    Body: {"reason": "This sale was cancelled but still counted."}
    """
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrAdmin]

    def post(self, request, pk):
        evidence = get_object_or_404(CreditEvidence, pk=pk, profile__farm__memberships__user=request.user)
        reason = request.data.get('reason')
        
        if not reason:
            return Response({"error": "Dispute reason is required."}, status=status.HTTP_400_BAD_REQUEST)
            
        evidence.is_disputed = True
        evidence.dispute_reason = reason
        evidence.verification_status = CreditEvidence.VerificationStatus.DISPUTED
        evidence.save()
        
        return Response({"message": "Evidence disputed successfully."})


class ProfileShareView(APIView):
    """
    POST /api/credit/share/
    Body: {"profile_id": 1, "lender_name": "AgroBank Ltd"}
    """
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrAdmin]

    def post(self, request):
        profile_id = request.data.get('profile_id')
        lender_name = request.data.get('lender_name')
        
        if not all([profile_id, lender_name]):
            return Response({"error": "profile_id and lender_name are required."}, status=status.HTTP_400_BAD_REQUEST)
            
        profile = get_object_or_404(CreditProfile, pk=profile_id, farm__memberships__user=request.user)
        
        consent = ProfileShareConsent.objects.create(profile=profile, lender_name=lender_name)
        return Response(ProfileShareConsentSerializer(consent).data, status=status.HTTP_201_CREATED)