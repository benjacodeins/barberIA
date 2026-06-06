from django.db import models
from apps.tenants.models import TenantAwareModel

class ChatState(models.TextChoices):
    IDLE = 'idle', 'Inactivo'
    BROWSING = 'browsing', 'Viendo menú'
    ORDERING = 'ordering', 'Tomando pedido'
    AWAITING_PAYMENT_METHOD = 'awaiting_payment_method', 'Esperando método de pago'
    AWAITING_RECEIPT = 'awaiting_receipt', 'Esperando comprobante'
    AWAITING_DELIVERY_DATA = 'awaiting_delivery_data', 'Esperando datos de envío'
    AWAITING_OWNER_CONFIRMATION = 'awaiting_owner_confirmation', 'Esperando confirmación del dueño'
    CONFIRMED = 'confirmed', 'Pedido confirmado'
    CANCELLED = 'cancelled', 'Cancelado'


class ChatSession(TenantAwareModel):
    """Una conversación activa de WhatsApp con un cliente final."""
    customer_phone = models.CharField(max_length=20, verbose_name="Teléfono del Cliente")
    state = models.CharField(
        max_length=50, 
        choices=ChatState.choices, 
        default=ChatState.IDLE,
        verbose_name="Estado del Chat"
    )
    context = models.JSONField(default=dict, blank=True, verbose_name="Contexto Temporal (Carrito, etc.)")
    conversation_history = models.JSONField(default=list, blank=True, verbose_name="Historial de Conversación")
    ai_disabled = models.BooleanField(default=False, verbose_name="Agente IA Desactivado")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Creado el")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Actualizado el")

    class Meta:
        verbose_name = "Sesión de Chat"
        verbose_name_plural = "Sesiones de Chat"
        unique_together = ('tenant', 'customer_phone')

    def __str__(self):
        return f"{self.customer_phone} - {self.state} ({self.tenant.name})"

    def save(self, *args, **kwargs):
        update_fields = kwargs.get('update_fields')
        is_critical_change = True
        
        # Solo emitir por WebSocket si no hay update_fields (save completo) o si se actualizan campos críticos de UI
        if update_fields is not None:
            is_critical_change = any(f in update_fields for f in ['state', 'ai_disabled'])

        super().save(*args, **kwargs)
        
        if is_critical_change:
            # Transmitir actualización en tiempo real vía WebSockets al panel de control
            try:
                from channels.layers import get_channel_layer
                from asgiref.sync import async_to_sync
                channel_layer = get_channel_layer()
                if channel_layer:
                    async_to_sync(channel_layer.group_send)(
                        f"chat_{self.id}",
                        {
                            "type": "chat_message",
                            "message": {
                                "session_id": self.id,
                                "ai_disabled": self.ai_disabled,
                                "state": self.state
                            }
                        }
                    )
            except Exception as e:
                # Prevenir que fallas en WebSockets/Redis bloqueen guardar en base de datos
                import logging
                logging.getLogger(__name__).warning(f"No se pudo transmitir actualización por WebSocket: {str(e)}")



class ConversationSample(TenantAwareModel):
    """Historial de conversaciones subido por el dueño para personalizar el tono."""
    raw_text = models.TextField(verbose_name="Texto de la Conversación")
    source_format = models.CharField(
        max_length=10, 
        choices=[('txt','TXT'),('csv','CSV')],
        verbose_name="Formato de Origen"
    )
    processed = models.BooleanField(default=False, verbose_name="Procesado")
    vector_store_id = models.CharField(max_length=255, blank=True, verbose_name="ID en Vector Store")
    uploaded_at = models.DateTimeField(auto_now_add=True, verbose_name="Subido el")

    class Meta:
        verbose_name = "Muestra de Conversación"
        verbose_name_plural = "Muestras de Conversación"

    def __str__(self):
        return f"Muestra #{self.id} ({self.tenant.name}) - {self.source_format}"
