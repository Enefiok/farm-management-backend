from django.shortcuts import get_object_or_404
from django.utils import timezone
from datetime import timedelta
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import HasAIAccess
from .models import AIConversation, AIMessage
from .serializers import AIConversationSerializer, AIMessageSerializer, FeedbackSerializer
from .services import AIAdviserService

# Set your monthly message limit here. 
# Free users get 10, Pro users get 50 (you can adjust this logic later based on subscription).
MAX_MESSAGES_PER_MONTH = 50


class AIChatView(APIView):
    """
    POST /api/ai/chat/
    Body: {"conversation_id": 1 (optional), "farm_id": 10, "message": "How is my production trending?"}
    """
    permission_classes = [permissions.IsAuthenticated, HasAIAccess]

    def post(self, request):
        farm_id = request.data.get('farm_id')
        message_content = request.data.get('message')
        conversation_id = request.data.get('conversation_id')

        if not all([farm_id, message_content]):
            return Response({"error": "farm_id and message are required."}, status=status.HTTP_400_BAD_REQUEST)

        # --- NEW: MESSAGE BUCKET / RATE LIMITING ---
        # Count how many USER messages this user has sent in the last 30 days
        thirty_days_ago = timezone.now() - timedelta(days=30)
        message_count = AIMessage.objects.filter(
            conversation__user=request.user,
            role='USER',
            created_at__gte=thirty_days_ago
        ).count()

        # If they hit the limit, block the request to save you money
        if message_count >= MAX_MESSAGES_PER_MONTH:
            return Response(
                {"error": "You have reached your monthly AI message limit. Please upgrade to Pro."},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )
        # --- END RATE LIMITING ---

        # 1. Get or Create Conversation
        if conversation_id:
            conversation = get_object_or_404(AIConversation, pk=conversation_id, user=request.user, farm_id=farm_id)
        else:
            conversation = AIConversation.objects.create(user=request.user, farm_id=farm_id, title=message_content[:50])

        # 2. Save User Message
        AIMessage.objects.create(conversation=conversation, role='USER', content=message_content)

        # 3. Gather Context & Knowledge
        farm_context = AIAdviserService.get_farm_context(farm_id)
        knowledge = AIAdviserService.retrieve_knowledge(message_content)

        # 4. Generate AI Response
        response_data = AIAdviserService.generate_response(message_content, farm_context, knowledge)

        # 5. Save Assistant Message
        assistant_msg = AIMessage.objects.create(
            conversation=conversation, 
            role='ASSISTANT', 
            content=response_data['content'],
            sources_used=response_data.get('sources', []),
            is_safe=response_data.get('is_safe', True)
        )

        # 6. Return response with remaining message count for the UI
        response_payload = AIMessageSerializer(assistant_msg).data
        response_payload['messages_remaining'] = MAX_MESSAGES_PER_MONTH - (message_count + 1)

        return Response(response_payload, status=status.HTTP_201_CREATED)


class AIHistoryView(generics.ListAPIView):
    """
    GET /api/ai/history/?farm_id=10
    Lists past conversations for a farm.
    """
    serializer_class = AIConversationSerializer
    permission_classes = [permissions.IsAuthenticated, HasAIAccess]

    def get_queryset(self):
        farm_id = self.request.query_params.get('farm_id')
        if not farm_id:
            return AIConversation.objects.none()
        return AIConversation.objects.filter(user=self.request.user, farm_id=farm_id)


class AIFeedbackView(APIView):
    """
    POST /api/ai/messages/<pk>/feedback/
    Body: {"feedback": "HELPFUL"}
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        message = get_object_or_404(AIMessage, pk=pk, conversation__user=request.user)
        serializer = FeedbackSerializer(message, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"message": "Feedback recorded."})