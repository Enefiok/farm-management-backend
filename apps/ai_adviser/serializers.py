from rest_framework import serializers
from .models import AIConversation, AIMessage, KnowledgeSource

class AIMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIMessage
        fields = ['id', 'conversation', 'role', 'content', 'sources_used', 'is_safe', 'feedback', 'created_at']
        read_only_fields = ['id', 'conversation', 'is_safe', 'created_at']


class AIConversationSerializer(serializers.ModelSerializer):
    messages = AIMessageSerializer(many=True, read_only=True)
    farm_name = serializers.CharField(source='farm.name', read_only=True)

    class Meta:
        model = AIConversation
        fields = ['id', 'user', 'farm', 'farm_name', 'title', 'messages', 'created_at', 'updated_at']
        read_only_fields = ['id', 'user', 'farm', 'created_at', 'updated_at']


class FeedbackSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIMessage
        fields = ['feedback']