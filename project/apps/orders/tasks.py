import time
from celery import shared_task
from django.utils import timezone
from apps.orders.models import Order, PaymentStatus

@shared_task
def process_ocr_receipt(order_id):
    """
    Procesa de manera asíncrona la imagen del comprobante de pago.
    En la Fase 3, esto integrará la llamada real al modelo de visión
    Gemini 2.5 Pro para extraer datos del recibo y contrastar con el total.
    """
    try:
        order = Order.objects.get(id=order_id)
        if not order.receipt_image_url:
            return f"Order #{order_id} does not have a receipt image."

        # Simular retardo del análisis de visión OCR (1.5 segundos)
        time.sleep(1.5)

        # Mock de datos extraídos por Gemini 2.5 Pro
        monto_comprobante = float(order.total)  # Simulamos coincidencia de monto
        
        order.ocr_extracted_data = {
            "monto": monto_comprobante,
            "monto_coincide": monto_comprobante == float(order.total),
            "operacion": "TRX9827401924",
            "fecha": timezone.now().strftime("%d/%m/%Y %H:%M:%S"),
            "entidad_origen": "Mercado Pago",
            "titular_origen": "Benjamín Cliente",
            "cbu_destino": order.tenant.bank_data.get("cbu", "")
        }
        
        # En vez de auto-aprobar automáticamente en el Sandbox, cambiamos el estado
        # a "Esperando confirmación del dueño" (AWAITING_OWNER_CONFIRMATION)
        if order.session:
            from apps.chat.models import ChatState
            order.session.state = ChatState.AWAITING_OWNER_CONFIRMATION
            order.session.save(update_fields=['state'])
            
            # 1. Notificar al cliente que recibimos el comprobante y el dueño lo está confirmando
            from apps.ai_agent.services import AIAgentOrchestrator
            orchestrator = AIAgentOrchestrator(tenant=order.tenant, session=order.session)
            
            customer_reply = (
                f"🧾 *Comprobante Recibido con éxito.* \n\n"
                f"Hemos extraído los datos de tu transferencia por *${order.ocr_extracted_data.get('monto', 0.0):.2f}*.\n"
                f"Le hemos enviado una notificación al dueño del local para que confirme la acreditación del pago. "
                f"Te avisaremos por este chat de inmediato en cuanto lo confirme. ¡Muchas gracias por tu paciencia! ⏳✨"
            )
            orchestrator._send_whatsapp_response(customer_reply)
            
            # 2. Despachar mensaje interactivo con botones al dueño del local
            orchestrator.send_owner_payment_confirmation(order)
            
        order.save()
        return f"OCR completado para Pedido #{order_id}. Aceptación pendiente de confirmación del dueño."
        
    except Order.DoesNotExist:
        return f"Pedido #{order_id} no encontrado."

@shared_task
def alert_pending_orders():
    """
    Verifica pedidos que quedaron sin confirmar por más de 15 minutos
    y envía una alerta (re-envía botones) al dueño.
    """
    from apps.chat.models import ChatSession, ChatState
    from apps.orders.models import Order
    from apps.ai_agent.services import AIAgentOrchestrator
    from datetime import timedelta
    
    # X = 15 minutos
    limit_time = timezone.now() - timedelta(minutes=15)
    
    # Buscar sesiones en espera de confirmación que no se hayan actualizado hace tiempo
    sessions = ChatSession.objects.filter(
        state=ChatState.AWAITING_OWNER_CONFIRMATION,
        updated_at__lte=limit_time
    )
    
    count = 0
    for session in sessions:
        # Buscar el último pedido de esta sesión
        order = session.orders.order_by('-created_at').first()
        if order and order.payment_status == 'pending':
            orchestrator = AIAgentOrchestrator(tenant=session.tenant, session=session)
            # Re-enviar botones de confirmación como alerta
            orchestrator.send_owner_payment_confirmation(order)
            count += 1
                
    return f"Se enviaron {count} alertas de pedidos pendientes."
