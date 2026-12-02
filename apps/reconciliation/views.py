from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsAccountantOrAbove
from .models import MatchCandidate, ReconciliationLog
from .serializers import MatchCandidateSerializer, MatchReviewSerializer
from .services import ReconciliationService


class AutoMatchView(APIView):
    """
    POST /api/reconciliation/auto-match/
    Body: {"farm_id": 10, "start_date": "2026-01-01", "end_date": "2026-01-31"}
    Triggers the matching engine for a specific period.
    """
    permission_classes = [permissions.IsAuthenticated, IsAccountantOrAbove]

    def post(self, request):
        farm_id = request.data.get('farm_id')
        start_date = request.data.get('start_date')
        end_date = request.data.get('end_date')

        if not all([farm_id, start_date, end_date]):
            return Response({"error": "farm_id, start_date, and end_date are required."}, status=status.HTTP_400_BAD_REQUEST)

        # In a real app, this would be a background Celery task
        created = ReconciliationService.generate_candidates(farm_id, start_date, end_date)
        return Response({"message": f"Matching complete. Processed batch.", "candidates_evaluated": created})


class MatchReviewQueueView(generics.ListAPIView):
    """
    GET /api/reconciliation/queue/?farm_id=10&status=SUGGESTED
    Lists matches pending manual review.
    """
    serializer_class = MatchCandidateSerializer
    permission_classes = [permissions.IsAuthenticated, IsAccountantOrAbove]

    def get_queryset(self):
        farm_id = self.request.query_params.get('farm_id')
        status_filter = self.request.query_params.get('status', 'SUGGESTED')
        
        if not farm_id:
            return MatchCandidate.objects.none()
            
        # Filter candidates linked to bank transactions belonging to this farm
        return MatchCandidate.objects.filter(
            bank_transaction__connection__farm_id=farm_id,
            status=status_filter
        ).order_by('-match_score')


class MatchConfirmView(APIView):
    """
    POST /api/reconciliation/matches/<pk>/review/
    Body: {"status": "CONFIRMED", "notes": "Verified with invoice #123"}
    """
    permission_classes = [permissions.IsAuthenticated, IsAccountantOrAbove]

    def post(self, request, pk):
        match = get_object_or_404(MatchCandidate, pk=pk)
        
        serializer = MatchReviewSerializer(match, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        
        new_status = serializer.validated_data.get('status', match.status)
        
        # Update match
        match.status = new_status
        match.reviewed_by = request.user
        match.reviewed_at = timezone.now()
        match.notes = serializer.validated_data.get('notes', match.notes)
        match.save()

        # Create audit log
        ReconciliationLog.objects.create(
            match_candidate=match,
            user=request.user,
            action=new_status,
            details={"notes": match.notes}
        )

        return Response(MatchCandidateSerializer(match).data)