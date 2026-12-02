from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.marketplace.models import BulkOffer
from apps.farms.models import FarmMembership
from .models import GroupOrder, Reservation, FulfilmentRecord
from .serializers import GroupOrderSerializer, ReservationSerializer, FulfilmentSerializer
from .services import GroupOrderService


class JoinGroupOrderView(APIView):
    """
    POST /api/group-orders/join/
    Body: {"offer_id": 1, "farm_id": 10, "quantity": 50}
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        offer_id = request.data.get('offer_id')
        farm_id = request.data.get('farm_id')
        quantity = request.data.get('quantity')

        if not all([offer_id, farm_id, quantity]):
            return Response({"error": "offer_id, farm_id, and quantity are required."}, status=status.HTTP_400_BAD_REQUEST)

        # Ensure user is a member of the farm buying the goods
        if not FarmMembership.objects.filter(user=request.user, farm_id=farm_id).exists():
            return Response({"error": "You are not a member of this farm."}, status=status.HTTP_403_FORBIDDEN)

        try:
            offer = BulkOffer.objects.get(id=offer_id, status='OPEN')
        except BulkOffer.DoesNotExist:
            return Response({"error": "Offer not found or not open."}, status=status.HTTP_404_NOT_FOUND)

        try:
            reservation = GroupOrderService.join_group_order(offer, request.user, farm_id, quantity)
            return Response(ReservationSerializer(reservation).data, status=status.HTTP_201_CREATED)
        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class MyReservationsView(generics.ListAPIView):
    """
    GET /api/group-orders/my-reservations/
    Farmers see their active reservations.
    """
    serializer_class = ReservationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Reservation.objects.filter(user=self.request.user).select_related('group_order', 'group_order__offer', 'group_order__offer__listing', 'group_order__offer__listing__product')


class GroupOrderDetailView(generics.RetrieveAPIView):
    """
    GET /api/group-orders/<pk>/
    Track progress of a specific group order.
    """
    serializer_class = GroupOrderSerializer
    permission_classes = [permissions.IsAuthenticated]
    queryset = GroupOrder.objects.all()


class MarkGoodsReceivedView(APIView):
    """
    POST /api/group-orders/<pk>/receive/
    Supplier or Farm Manager marks goods as received.
    Body: {"quantity_delivered": 50, "notes": "Delivered to warehouse B"}
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        group_order = get_object_or_404(GroupOrder, pk=pk)
        
        # In a real app, check if user is Supplier or Farm Manager here.
        
        serializer = FulfilmentSerializer(data={**request.data, 'group_order': group_order.id})
        serializer.is_valid(raise_exception=True)
        serializer.save()

        # Update GroupOrder totals
        group_order.fulfilled_quantity += serializer.validated_data['quantity_delivered']
        if group_order.fulfilled_quantity >= group_order.offer.target_quantity:
            group_order.status = GroupOrder.StatusChoices.FULFILLED
        group_order.save()

        return Response({"message": "Goods receipt recorded.", "fulfilment": serializer.data})