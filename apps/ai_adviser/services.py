import logging
from django.conf import settings
from apps.operations.models import ProductionRecord, Flock
from apps.transactions.models import Sale, Expense
from .models import KnowledgeSource

logger = logging.getLogger(__name__)

class AIAdviserService:
    
    @staticmethod
    def get_farm_context(farm_id):
        """
        KPI 54 & 55: Deterministic analytics tools. 
        Gathers recent farm data to inject into the AI prompt.
        """
        context = {
            "active_flocks": Flock.objects.filter(farm_id=farm_id, status='Active').count(),
            "recent_production": list(ProductionRecord.objects.filter(farm_id=farm_id).order_by('-event_date')[:5].values('date', 'quantity_collected')),
            "recent_sales": list(Sale.objects.filter(farm_id=farm_id).order_by('-event_date')[:3].values('event_date', 'total_amount')),
            "recent_expenses": list(Expense.objects.filter(farm_id=farm_id).order_by('-event_date')[:3].values('event_date', 'amount')),
        }
        return context

    @staticmethod
    def retrieve_knowledge(query):
        """
        KPI 57: Basic keyword-based retrieval from the knowledge base.
        In production, this would use vector embeddings (e.g., Pinecone/FAISS).
        """
        # Simple split and search for demonstration
        keywords = query.lower().split()
        sources = KnowledgeSource.objects.filter(is_active=True)
        
        # Very basic matching logic
        matched_sources = []
        for source in sources:
            content_lower = source.content.lower()
            if any(kw in content_lower for kw in keywords):
                matched_sources.append({"title": source.title, "snippet": source.content[:200]})
                
        return matched_sources[:3] # Return top 3

    @staticmethod
    def generate_response(prompt, farm_context, knowledge_sources):
        """
        KPI 53 & 57: Orchestrates the LLM call. 
        Falls back to a mock response if no API key is configured.
        """
        api_key = getattr(settings, 'AI_API_KEY', None)
        
        if not api_key:
            # Mock response for development/testing without a live provider
            return {
                "content": f"This is a mock AI response based on your farm data. You have {farm_context['active_flocks']} active flocks. I see your recent production and sales data. (Configure AI_API_KEY in .env for real responses).",
                "sources": [s['title'] for s in knowledge_sources],
                "is_safe": True
            }

        # --- REAL PROVIDER INTEGRATION (Example for OpenAI) ---
        try:
            # In production: import openai; client = openai.OpenAI(api_key=api_key)
            # response = client.chat.completions.create(...)
            # return {"content": response.choices[0].message.content, ...}
            pass
        except Exception as e:
            logger.error(f"AI Provider error: {e}")
            return {"content": "I'm sorry, I encountered an error connecting to the AI service.", "sources": [], "is_safe": True}