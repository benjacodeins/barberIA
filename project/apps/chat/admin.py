from django.contrib import admin
from .models import ChatSession, ConversationSample

@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = ('customer_phone', 'tenant', 'state', 'created_at', 'updated_at')
    list_filter = ('tenant', 'state', 'created_at')
    search_fields = ('customer_phone', 'tenant__name')
    ordering = ('-created_at',)

@admin.register(ConversationSample)
class ConversationSampleAdmin(admin.ModelAdmin):
    list_display = ('id', 'tenant', 'source_format', 'processed', 'uploaded_at')
    list_filter = ('tenant', 'source_format', 'processed')
    search_fields = ('tenant__name', 'raw_text')
    ordering = ('-uploaded_at',)
