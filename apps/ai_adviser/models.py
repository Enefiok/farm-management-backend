from django.db import models
from django.conf import settings

class AIConversation(models.Model):
    """
    A chat session between a user and the AI Adviser, scoped to a specific farm.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='ai_conversations')
    farm = models.ForeignKey('farms.Farm', on_delete=models.CASCADE, related_name='ai_conversations')
    title = models.CharField(max_length=255, default="New Conversation")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ai_conversations'
        ordering = ['-updated_at']

    def __str__(self):
        return f"{self.title} ({self.farm.name})"


class AIMessage(models.Model):
    """
    Individual messages within a conversation.
    """
    class RoleChoices(models.TextChoices):
        USER = 'USER', 'User'
        ASSISTANT = 'ASSISTANT', 'Assistant'
        SYSTEM = 'SYSTEM', 'System'

    class FeedbackChoices(models.TextChoices):
        HELPFUL = 'HELPFUL', 'Helpful'
        UNHELPFUL = 'UNHELPFUL', 'Unhelpful'

    conversation = models.ForeignKey(AIConversation, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField(max_length=20, choices=RoleChoices.choices)
    content = models.TextField()
    
    # Metadata for grounding and safety
    sources_used = models.JSONField(default=list, blank=True, help_text="List of knowledge sources or data points used")
    is_safe = models.BooleanField(default=True, help_text="False if the model flagged high-risk advice")
    
    feedback = models.CharField(max_length=20, choices=FeedbackChoices.choices, null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'ai_messages'
        ordering = ['created_at']


class KnowledgeSource(models.Model):
    """
    Curated agricultural knowledge base for RAG (Retrieval-Augmented Generation).
    """
    title = models.CharField(max_length=255)
    content = models.TextField()
    # NEW: Allows you to upload actual PDF or TXT files via the Django Admin panel
    document = models.FileField(upload_to='ai_documents/', blank=True, null=True, help_text="Upload PDF or TXT document")
    category = models.CharField(max_length=100, help_text="e.g., 'Poultry Health', 'Feed Formulation'")
    version = models.CharField(max_length=20, default="1.0")
    review_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'ai_knowledge_sources'

    def __str__(self):
        return self.title