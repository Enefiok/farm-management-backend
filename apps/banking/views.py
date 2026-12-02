from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.farms.models import FarmMembership
from .models import BankConnection, BankTransaction
from .serializers import BankConnectionSerializer, BankTransactionSerializer
from .services import BankingService


class BankConnectView(APIView):
    """
    POST /api/banking/connect/
    Body: {"farm_id": 10, "provider": "okra"}
    Initiates the bank connection flow.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        farm_id = request.data.get('farm_id')
        provider = request.data.get('provider')

        if not farm_id or not provider:
            return Response({"error": "farm_id and provider are required."}, status=status.HTTP_400_BAD_REQUEST)

        if not FarmMembership.objects.filter(user=request.user, farm_id=farm_id).exists():
            return Response({"error": "You are not a member of this farm."}, status=status.HTTP_403_FORBIDDEN)

        connection, auth_url = BankingService.initiate_connection(request.user, farm_id, provider)
        
        return Response({
            "connection_id": connection.id,
            "auth_url": auth_url,
            "message": "Please redirect the user to the auth_url to complete bank authorization."
        }, status=status.HTTP_201_CREATED)


class BankCallbackView(APIView):
    """
    GET /api/banking/callback/
    Handles the provider's redirect after user authorization.
    Query params: ?connection_id=xxx&status=success&bank_name=...
    """
    permission_classes = [permissions.AllowAny] # Provider callbacks might not have session auth

    def get(self, request):
        connection_id = request.query_params.get('connection_id')
        status_param = request.query_params.get('status')
        
        if not connection_id:
            return Response({"error": "Missing connection_id."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            connection = BankConnection.objects.get(id=connection_id)
        except BankConnection.DoesNotExist:
            return Response({"error": "Connection not found."}, status=status.HTTP_404_NOT_FOUND)

        if status_param == 'success':
            account_details = {
                'bank_name': request.query_params.get('bank_name', 'Unknown'),
                'masked_account': request.query_params.get('account', '****'),
                'account_name': request.query_params.get('name', ''),
                'access_token': 'mock_token_123'
            }
            BankingService.handle_callback(connection.provider_connection_id, 'success', account_details)
            # Trigger initial sync
            BankingService.sync_transactions(connection)
            return Response({"message": "Bank connected and transactions synced successfully."})
        else:
            connection.consent_status = BankConnection.ConsentStatus.REVOKED
            connection.save()
            return Response({"message": "Bank connection failed or was denied."}, status=status.HTTP_400_BAD_REQUEST)


class BankConnectionListView(generics.ListAPIView):
    """
    GET /api/banking/connections/?farm_id=10
    Lists all bank connections for a specific farm.
    """
    serializer_class = BankConnectionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        farm_id = self.request.query_params.get('farm_id')
        if not farm_id:
            return BankConnection.objects.none()
        return BankConnection.objects.filter(user=self.request.user, farm_id=farm_id)


class BankTransactionListView(generics.ListAPIView):
    """
    GET /api/banking/transactions/?connection_id=1
    Lists imported transactions for a specific connection.
    """
    serializer_class = BankTransactionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        connection_id = self.request.query_params.get('connection_id')
        if not connection_id:
            return BankTransaction.objects.none()
        return BankTransaction.objects.filter(connection_id=connection_id, connection__user=self.request.user)


class RevokeConnectionView(APIView):
    """
    POST /api/banking/connections/<pk>/revoke/
    Revokes consent for a specific bank connection.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        connection = get_object_or_404(BankConnection, pk=pk, user=request.user)
        connection.consent_status = BankConnection.ConsentStatus.REVOKED
        connection.save()
        return Response({"message": "Bank connection revoked successfully."})