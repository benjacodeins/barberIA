import logging
from celery import shared_task
from django.utils import timezone
from apps.tenants.models import Tenant
from apps.chat.models import ChatSession, ChatState
from apps.ai_agent.services import AIAgentOrchestrator
from apps.webhooks.utils import get_catalog_summary_conversational, send_whatsapp_message_direct

logger = logging.getLogger(__name__)

@shared_task(name="apps.webhooks.tasks.process_whatsapp_webhook")
def process_whatsapp_webhook(payload, base_url=None):
    """
    Tarea de Celery para procesar asíncronamente los payloads del webhook de WhatsApp.
    Esto extrae el mensaje del cliente, asocia el Tenant correspondiente por el
    phone_number_id, recupera o crea la sesión de chat y delega al orquestador de IA.
    """
    try:
        # Validar la estructura del payload enviado por Meta
        if 'entry' not in payload or not payload['entry']:
            return "No entries found in payload."

        entry = payload['entry'][0]
        if 'changes' not in entry or not entry['changes']:
            return "No changes found in entry."

        change = entry['changes'][0]
        value = change.get('value', {})

        # Verificar si hay un mensaje nuevo en este evento
        if 'messages' not in value or not value['messages']:
            # Podría ser una actualización de entrega o lectura (read/delivered/sent), las ignoramos.
            print("ℹ️ Recibida actualización de estado de Meta (leído, entregado, enviado, etc.). Omitiendo procesamiento de IA.")
            return "No new messages in webhook event (status update)."

        message = value['messages'][0]
        metadata = value.get('metadata', {})
        phone_number_id = metadata.get('phone_number_id')

        if not phone_number_id:
            print("❌ ERROR: No se encontró phone_number_id en los metadatos del webhook.")
            logger.error("No se encontró phone_number_id en los metadatos del webhook.")
            return "Missing phone_number_id."

        # 1. Asociar el Tenant (negocio) correspondiente al número receptor
        try:
            tenant = Tenant.objects.get(whatsapp_phone_number_id=phone_number_id)
        except Tenant.DoesNotExist:
            print(f"❌ ERROR: Se recibió un mensaje para el Phone Number ID '{phone_number_id}' pero ningún local de tu base de datos tiene este número configurado.")
            print("👉 Inicia sesión en http://127.0.0.1:8000/dashboard/settings/ y pon el ID de Teléfono correcto.")
            logger.error(f"Webhook recibido para phone_number_id '{phone_number_id}' pero no hay ningún Tenant asociado en la base de datos.")
            return f"Tenant with phone_number_id {phone_number_id} not found."

        # INTERCEPTAR RESPUESTA DE BOTONES DEL DUEÑO (Aprobación/Rechazo de transferencia)
        msg_type = message.get('type')
        button_reply_id = None
        if msg_type == 'interactive':
            button_reply_id = message.get('interactive', {}).get('button_reply', {}).get('id', '')

        if button_reply_id and (button_reply_id.startswith("confirm_pay_") or button_reply_id.startswith("reject_pay_")):
            parts = button_reply_id.split("_")
            action = parts[0]  # "confirm" o "reject"
            order_id = int(parts[2])
            
            try:
                from apps.orders.models import Order, PaymentStatus
                order = Order.objects.get(id=order_id, tenant=tenant)
                customer_session = order.session
                
                print(f"🧾 [INTERCEPTOR DUEÑO] Acción '{action}' detectada para el Pedido #{order.id}.")
                
                # Instanciar orquestador apuntando al chat del cliente
                orchestrator = AIAgentOrchestrator(tenant=tenant, session=customer_session)
                
                if action == "confirm":
                    order.payment_status = PaymentStatus.PAID
                    order.save(update_fields=['payment_status'])
                    
                    if customer_session:
                        customer_session.state = ChatState.CONFIRMED
                        customer_session.save(update_fields=['state'])
                        
                        # Notificar al cliente que su pago fue validado
                        customer_msg = (
                            f"✅ *¡PAGO VERIFICADO CON ÉXITO!* 🧾🎉\n\n"
                            f"El local ha verificado la acreditación de tu transferencia por *${order.total:.2f}*.\n\n"
                            f"Tu pedido *#{order.id}* ya ingresó a la cocina y está siendo preparado. 🍳👨‍🍳\n"
                            f"¡Te avisaremos cuando esté en camino! 🛵🍔"
                        )
                        orchestrator._send_whatsapp_response(customer_msg)
                    
                    # Notificar de vuelta al dueño de la confirmación exitosa
                    from apps.webhooks.utils import clean_whatsapp_number
                    owner_phone = clean_whatsapp_number(tenant.owner_whatsapp)
                        
                    if customer_session:
                        original_phone = customer_session.customer_phone
                        customer_session.customer_phone = owner_phone
                        orchestrator._send_whatsapp_response(
                            f"🟢 *[SISTEMA]* ¡Entendido! Confirmaste el Pedido *#{order.id}* ($ {order.total:.2f}). "
                            f"El cliente ha sido notificado y el pedido pasó a estado 'Pagado'. ¡A cocinar! 🍳"
                        )
                        customer_session.customer_phone = original_phone
                        
                elif action == "reject":
                    if customer_session:
                        customer_session.state = ChatState.AWAITING_RECEIPT
                        customer_session.save(update_fields=['state'])
                        
                        # Notificar al cliente que hubo un inconveniente con su comprobante
                        customer_msg = (
                            f"❌ *PROBLEMA CON TU COMPROBANTE* ⚠️\n\n"
                            f"El local nos informa que no ha podido acreditar la transferencia de *${order.total:.2f}* o los datos no coinciden.\n\n"
                            f"Por favor, revisa el comprobante e inténtalo de nuevo enviando la imagen correspondiente. 🧾"
                        )
                        orchestrator._send_whatsapp_response(customer_msg)
                    
                    from apps.webhooks.utils import clean_whatsapp_number
                    owner_phone = clean_whatsapp_number(tenant.owner_whatsapp)
                        
                    if customer_session:
                        original_phone = customer_session.customer_phone
                        customer_session.customer_phone = owner_phone
                        orchestrator._send_whatsapp_response(
                            f"❌ *[SISTEMA]* Registrado. Rechazaste el comprobante del Pedido *#{order.id}*. "
                            f"Se le ha pedido al cliente que envíe el comprobante de nuevo."
                        )
                        customer_session.customer_phone = original_phone
                
                return f"Payment action '{action}' successfully completed for Order #{order_id}."
            except Exception as ex:
                print(f"❌ [INTERCEPTOR ERROR] Falló procesar confirmación del dueño: {str(ex)}")
                logger.exception(f"Error procesando confirmación del dueño: {str(ex)}")
                return f"Error matching order confirmation: {str(ex)}"

        # 2. Extraer datos del cliente
        customer_phone = message.get('from')
        contacts = value.get('contacts', [])
        customer_name = contacts[0].get('profile', {}).get('name', 'Cliente') if contacts else 'Cliente'

        # 3. Obtener o crear sesión conversacional aislada
        session, created = ChatSession.objects.get_or_create(
            tenant=tenant,
            customer_phone=customer_phone,
            defaults={
                'state': ChatState.IDLE,
                'context': {
                    'customer_name': customer_name,
                    'cart': []
                },
                'conversation_history': []
            }
        )

        # Actualizar nombre del cliente si cambió
        if session.context.get('customer_name') != customer_name:
            session.context['customer_name'] = customer_name
            session.save(update_fields=['context'])

        # Rate Limiting (Fase 4)
        from django.core.cache import cache
        cache_key = f"rate_limit_{customer_phone}"
        msg_count = cache.get(cache_key, 0)
        
        if msg_count >= 5: # Máximo 5 mensajes por minuto
            print(f"🚫 [RATE LIMIT] Cliente {customer_phone} superó el límite.")
            if msg_count == 5:
                orchestrator = AIAgentOrchestrator(tenant=tenant, session=session)
                orchestrator._send_whatsapp_response("⚠️ Estás enviando mensajes demasiado rápido. Por favor, espera un minuto.")
            
            cache.set(cache_key, msg_count + 1, timeout=60)
            return f"Rate limit exceeded for {customer_phone}."
            
        cache.set(cache_key, msg_count + 1, timeout=60)

        # 4. Extraer el tipo de mensaje y su contenido
        msg_type = message.get('type')
        message_body = ""
        media_id = None

        if msg_type == 'text':
            message_body = message.get('text', {}).get('body', '').strip()
        elif msg_type == 'interactive':
            interactive = message.get('interactive', {})
            int_type = interactive.get('type')
            if int_type == 'button_reply':
                message_body = interactive.get('button_reply', {}).get('title', '')
            elif int_type == 'list_reply':
                message_body = interactive.get('list_reply', {}).get('title', '')
        elif msg_type == 'image':
            media_id = message.get('image', {}).get('id')
            message_body = "[Imagen Adjunta]"
            logger.info(f"El cliente {customer_phone} envió una imagen. MediaID: {media_id}")
        elif msg_type == 'document':
            media_id = message.get('document', {}).get('id')
            message_body = "[Documento Adjunto]"
            logger.info(f"El cliente {customer_phone} envió un documento (PDF). MediaID: {media_id}")
        else:
            message_body = f"[Mensaje de tipo no soportado: {msg_type}]"

        if not message_body and not media_id:
            return "Empty message body and no media."

        print(f"💬 [MENSAJE ENTRANTE] {customer_name} ({customer_phone}): '{message_body}'")
        logger.info(f"Procesando mensaje para Tenant: {tenant.slug} | Cliente: {customer_phone} ({customer_name}) | Mensaje: '{message_body}'")

        if session.ai_disabled:
            session.conversation_history.append({
                "role": "user",
                "content": message_body,
                "timestamp": timezone.now().isoformat()
            })
            session.save(update_fields=['conversation_history'])
            print(f"🔕 [CRM TAKE-OVER] La IA está desactivada para el cliente {customer_phone}. Guardado en historial.")
            return f"Session #{session.id} is in human takeover mode. Message registered."

        clean_msg = message_body.strip().lower() if message_body else ""
        is_new_session = (
            session.state == ChatState.IDLE and 
            (not session.conversation_history or len(session.conversation_history) == 0)
        )
        
        greetings = [
            "hola", "buenas", "buen dia", "buen día", "buenos dias", "buenos días", 
            "buenas tardes", "buenas noches", "hola!", "holaa", "holaaa", "hello", 
            "que tal", "qué tal", "como va", "cómo va", "hola buenas", "buenas!"
        ]
        
        if is_new_session and (clean_msg in greetings or clean_msg.replace("!", "").strip() in greetings):
            # Registrar mensaje del usuario en el historial
            session.conversation_history.append({
                "role": "user",
                "content": message_body,
                "timestamp": timezone.now().isoformat()
            })
            
            # Generar catálogo conversacional de forma estática
            catalog_summary = get_catalog_summary_conversational(tenant)
            
            # Cargar saludo personalizado del restaurante o usar uno genérico por defecto
            custom_greeting = tenant.welcome_message.strip() if tenant.welcome_message else ""
            if not custom_greeting:
                custom_greeting = f"¡Hola! Bienvenido/a a *{tenant.name}*! 🍔🍕✨\n\nSoy tu asistente virtual y estoy aquí para ayudarte a tomar tu pedido de forma rápida."
            
            # Concatenar automáticamente el menú del día sin requerir tags ni fricción para el usuario
            reply = f"{custom_greeting}\n\n📖 *NUESTRO MENÚ DE HOY:* \n{catalog_summary}\n\n¿Qué te gustaría pedir hoy? Solo dime el nombre del plato y la cantidad (ej: *'quiero 2 hamburguesas completas'*) y yo lo anoto en tu carrito. 🛒"
            
            # Construir URL del flyer de bienvenida usando el base_url dinámico de la petición
            flyer_url = None
            if tenant.welcome_image and base_url:
                flyer_url = f"{base_url.rstrip('/')}{tenant.welcome_image.url}"
                # Meta requiere HTTPS para cargar la imagen desde servidores externos.
                # Si estamos usando ngrok u otro dominio público sobre HTTP local, forzar HTTPS.
                if not any(lh in flyer_url for lh in ["localhost", "127.0.0.1"]) and flyer_url.startswith("http://"):
                    flyer_url = flyer_url.replace("http://", "https://")
                print(f"🖼️ [FLYER DETECTADO] URL absoluta para Meta: {flyer_url}")
            
            # Enviar imagen con caption si está configurada, de lo contrario texto
            if flyer_url:
                send_whatsapp_message_direct(tenant, customer_phone, reply, flyer_url)
            else:
                send_whatsapp_message_direct(tenant, customer_phone, reply)
                
            # Registrar respuesta en el historial
            session.conversation_history.append({
                "role": "model",
                "content": reply,
                "timestamp": timezone.now().isoformat()
            })
            
            session.save(update_fields=['conversation_history'])
            
            print(f"⚡ [BYPASS IA] Mensaje de bienvenida/saludo enviado directamente a {customer_phone}.")
            return f"Bypassed AI orchestrator: Static welcome sent directly to {customer_phone}."

        # 6. Invocar al orquestador del Agente de IA (Gemini 2.5 Flash / Pro) - Solo si no fue un saludo
        orchestrator = AIAgentOrchestrator(tenant=tenant, session=session)
        orchestrator.process_message(
            message_text=message_body,
            media_id=media_id,
            message_id=message.get('id')
        )

        return f"Successfully processed WhatsApp message for session #{session.id} ({tenant.slug})."

    except Exception as e:
        logger.exception(f"Error crítico en process_whatsapp_webhook task: {str(e)}")
        raise e
