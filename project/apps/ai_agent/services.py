import json
import logging
from django.conf import settings
from django.utils import timezone
from apps.chat.models import ChatSession, ChatState
from apps.catalog.models import Product
from apps.orders.models import Order, PaymentStatus

# Intentar importar la librería oficial de Gemini 2.5
try:
    from google import genai
    from google.genai import types
    GEMINI_AVAILABLE = True
except ImportError:
    GEMINI_AVAILABLE = False

logger = logging.getLogger(__name__)

class AIAgentOrchestrator:
    """
    Orquestador principal del Agente de Inteligencia Artificial (Gemini 2.5 Flash).
    Administra la inyección de prompt del negocio, búsqueda de catálogo,
    gestión de carrito mediante llamadas a funciones (Tool Calling) y
    transición de estados conversacionales.
    """

    def __init__(self, tenant, session: ChatSession):
        self.tenant = tenant
        self.session = session
        self.api_key = getattr(settings, 'GEMINI_API_KEY', '')
        self.client = None

        if GEMINI_AVAILABLE and self.api_key:
            try:
                self.client = genai.Client(api_key=self.api_key)
            except Exception as e:
                logger.error(f"Error al inicializar cliente de Google GenAI: {str(e)}")

    def process_message(self, message_text, media_id=None, message_id=None):
        """
        Punto de entrada para procesar un mensaje entrante.
        """
        # Enviar typing indicator de inmediato para mejorar UX
        if message_id:
            self._send_typing_indicator(message_id)

        # Interceptar comando especial para reiniciar la conversación
        clean_msg = message_text.strip().lower() if message_text else ""
        if clean_msg in ["reiniciar", "reset", "clear", "vaciar", "limpiar"]:
            self.session.state = ChatState.IDLE
            self.session.context = {}
            self.session.conversation_history = []
            self.session.save()
            
            reply = "🧹 *¡Sesión y carrito reiniciados con éxito!* Ya puedes iniciar un pedido nuevo."
            self._send_whatsapp_response(reply)
            return

        # Verificar horario de atención (Modo Fuera de Horario - Fase 4)
        if not self.tenant.is_within_business_hours():
            reply = f"¡Hola! En este momento el local *{self.tenant.name}* se encuentra cerrado. 😴\n\nNuestros horarios de atención son:\n"
            
            if self.tenant.business_hours:
                for day, hours in self.tenant.business_hours.items():
                    day_name = {
                        'mon': 'Lunes', 'tue': 'Martes', 'wed': 'Miércoles',
                        'thu': 'Jueves', 'fri': 'Viernes', 'sat': 'Sábado', 'sun': 'Domingo'
                    }.get(day, day)
                    reply += f"• *{day_name}:* {hours[0]} a {hours[1]}\n"
            else:
                reply += "Consulta nuestros horarios en el local."
                
            reply += "\n¡Te esperamos pronto! 😊"
            
            self._send_whatsapp_response(reply)
            return

        # 1. Registrar mensaje del usuario en el historial
        self.session.conversation_history.append({
            "role": "user",
            "content": message_text,
            "timestamp": timezone.now().isoformat()
        })
        self.session.save(update_fields=['conversation_history'])

        # 2. Manejo de imágenes (Comprobantes de Pago)
        if media_id and self.session.state == ChatState.AWAITING_RECEIPT:
            # Simular descarga del comprobante y asociarlo al pedido pendiente de este chat
            self._handle_receipt_image(media_id)
            return

        # 3. Invocar procesamiento (Gemini real o Mock fallback)
        if self.client:
            response_text = self._call_gemini_agent(message_text)
        else:
            response_text = self._call_mock_agent(message_text)

        # 4. Registrar respuesta de la IA en el historial
        self.session.conversation_history.append({
            "role": "model",
            "content": response_text,
            "timestamp": timezone.now().isoformat()
        })
        self.session.save(update_fields=['conversation_history'])

        # 5. Enviar mensaje de vuelta a través de WhatsApp (Simulado/Mock en logs para ngrok)
        self._send_whatsapp_response(response_text)

    def _handle_receipt_image(self, media_id):
        """
        Procesa la recepción de una imagen cuando el cliente está en estado de Pago.
        Genera la orden de transferencia y dispara Celery OCR.
        """
        logger.info(f"Procesando imagen del comprobante de transferencia (MediaID: {media_id})")

        # Buscar la última orden pendiente de este cliente
        last_order = Order.objects.filter(
            tenant=self.tenant,
            customer_phone=self.session.customer_phone,
            payment_status=PaymentStatus.PENDING
        ).order_by('-created_at').first()

        if last_order:
            # En la Fase 3, esto descargaría la imagen real de Meta y la guardaría en FileSystem/Media
            last_order.receipt_image_url = f"/media/receipts/mock_receipt_{media_id}.jpg"
            last_order.save(update_fields=['receipt_image_url'])

            # Disparar tarea asíncrona de procesamiento OCR en Celery
            from apps.orders.tasks import process_ocr_receipt
            process_ocr_receipt.delay(last_order.id)

            reply = (
                "¡Muchas gracias! He recibido tu comprobante de pago. 🧾✨\n"
                "Nuestro agente inteligente de validación lo está procesando y confirmando ahora mismo. "
                "Te notificaré en un instante en cuanto el pago quede validado."
            )
            self._send_whatsapp_response(reply)
            
            # Registrar respuesta
            self.session.conversation_history.append({
                "role": "model",
                "content": reply,
                "timestamp": timezone.now().isoformat()
            })
            self.session.save(update_fields=['conversation_history'])
        else:
            reply = "Recibí tu imagen, pero no encontré ningún pedido pendiente de confirmación de pago para este número de teléfono."
            self._send_whatsapp_response(reply)

    def _get_rag_context(self, query_text):
        """
        Busca en Qdrant los ejemplos más similares al mensaje del cliente
        y devuelve un texto formateado para inyectar en el prompt.
        """
        try:
            from apps.webhooks.utils import get_qdrant_client
            qdrant_client = get_qdrant_client()
            collection_name = f"tenant_{self.tenant.id}_rag"
            
            collections = qdrant_client.get_collections().collections
            if not any(c.name == collection_name for c in collections):
                return ""
                
            if not self.client:
                return ""
                
            response = self.client.models.embed_content(
                model="gemini-embedding-001",
                contents=query_text
            )
            query_vector = response.embeddings[0].values
            
            response = qdrant_client.query_points(
                collection_name=collection_name,
                query=query_vector,
                limit=3
            )
            results = response.points
            
            if not results:
                return ""
                
            rag_text = "\n=== EJEMPLOS DE TONO Y RESPUESTA (Usa este estilo) ===\n"
            for res in results:
                payload = res.payload
                rag_text += f"Cliente: {payload['client_msg']}\nRespuesta: {payload['business_msg']}\n\n"
                
            return rag_text
            
        except Exception as e:
            logger.error(f"Error en búsqueda RAG: {str(e)}")
            return ""

    def _call_gemini_agent(self, message_text):
        """
        Llamada real a Gemini 2.5 Flash con Tool Calling e inyección de contexto.
        """
        try:
            # Preparar contexto detallado del negocio y catálogo
            catalog_summary = self._get_catalog_summary()
            rag_context = self._get_rag_context(message_text)
            cart = self.session.context.get('cart', [])
            cart_total = sum(item['qty'] * item['price'] for item in cart)

            system_instruction = (
                f"{self.tenant.ai_personality_context}\n\n"
                f"{rag_context}\n"
                f"=== INFORMACIÓN DEL NEGOCIO ===\n"
                f"Nombre: {self.tenant.name}\n"
                f"CBU/Alias de Transferencia: {self.tenant.bank_data.get('cbu', 'No disponible')} (Alias: {self.tenant.bank_data.get('alias', 'No disponible')})\n\n"
                f"=== ESTADO ACTUAL DEL CHAT ===\n"
                f"Cliente: {self.session.context.get('customer_name', 'Cliente')} ({self.session.customer_phone})\n"
                f"Estado Conversacional: {self.session.state}\n"
                f"Carrito de Compras Actual: {json.dumps(cart, ensure_ascii=False)} (Total: ${cart_total})\n\n"
                f"=== CATÁLOGO DISPONIBLE ===\n"
                f"{catalog_summary}\n\n"
                f"=== INSTRUCCIONES OPERATIVAS ===\n"
                f"1. Si el cliente tiene dudas de platos, usa la herramienta 'buscar_productos'.\n"
                f"2. Si quiere comprar o agregar algo, usa 'agregar_al_carrito'.\n"
                f"3. Si desea ver su pedido, usa 'ver_carrito'.\n"
                f"4. Si desea limpiar su pedido, usa 'vaciar_carrito'.\n"
                f"5. Si el cliente está listo para confirmar, solicita la forma de pago (efectivo o transferencia). Usa 'establecer_forma_pago'.\n"
                f"6. Si ya seleccionó la forma de pago, solicita nombre, dirección (si es delivery) o indícale retiro. Finalmente confirma con la herramienta 'confirmar_pedido'.\n"
                f"7. Adapta tu tono estrictamente al estilo de las conversaciones de ejemplo provistas arriba (RAG). Habla como una persona real atendiendo por WhatsApp para el negocio '{self.tenant.name}', de forma natural, sin usar estructuras rígidas ni listas con asteriscos para todo, a menos que estés mostrando el menú.\n"
                f"8. CRÍTICO: Los IDs numéricos de los productos son EXCLUSIVAMENTE para tu uso interno técnico (para que puedas invocar herramientas como 'agregar_al_carrito'). NUNCA debes mostrar, mencionar o escribir los IDs (ej: 'ID: 6') al cliente final en tus respuestas de chat. Presenta y describe los platos solo por su nombre."
            )

            # Definir herramientas (Python Functions)
            tools_list = [
                self.buscar_productos,
                self.agregar_al_carrito,
                self.ver_carrito,
                self.vaciar_carrito,
                self.establecer_forma_pago,
                self.confirmar_pedido
            ]

            # Convertir historial al formato de Gemini
            contents = []
            for item in self.session.conversation_history[-8:]: # Tomar las últimas 8 interacciones para mantener memoria y ahorrar tokens
                role = "user" if item["role"] == "user" else "model"
                contents.append(types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=item["content"])]
                ))

            # Configurar llamada a la API
            config = types.GenerateContentConfig(
                system_instruction=system_instruction,
                tools=tools_list,
                temperature=0.3
            )

            logger.info("Enviando petición a Gemini 3.1 Flash Lite...")
            response = self.client.models.generate_content(
                model='gemini-3.1-flash-lite',
                contents=contents,
                config=config
            )

            # Validar si Gemini ejecutó llamadas a herramientas (Function Calling)
            if response.function_calls:
                for call in response.function_calls:
                    func_name = call.name
                    args = call.args
                    logger.info(f"Gemini solicitó ejecutar la herramienta: '{func_name}' con argumentos {args}")
                    
                    # Resolver dinámicamente y ejecutar la función
                    func = getattr(self, func_name, None)
                    if func:
                        tool_result = func(**args)
                        logger.info(f"Resultado de la herramienta '{func_name}': {tool_result}")
                        
                        # Re-enviar el resultado a Gemini para que genere la respuesta conversacional final
                        follow_up_contents = contents + [
                            types.Content(role="model", parts=[types.Part.from_function_call(name=func_name, args=args)]),
                            types.Content(role="user", parts=[types.Part.from_function_response(name=func_name, response={"result": tool_result})])
                        ]
                        
                        follow_up_response = self.client.models.generate_content(
                            model='gemini-3.1-flash-lite',
                            contents=follow_up_contents,
                            config=config
                        )
                        return follow_up_response.text

            return response.text if response.text else "Disculpa, no logré procesar tu mensaje de manera correcta. ¿Podrías repetirlo?"

        except Exception as e:
            logger.exception(f"Fallo en llamada real a Gemini 2.5 Flash: {str(e)}")
            return self._call_mock_agent(message_text)

    def _parse_order_items(self, message_text):
        """
        Analizador NLP simple y robusto en español para extraer productos y cantidades
        de los mensajes cuando el agente opera en modo de simulación/mock.
        Soporta múltiples productos separados por 'y', '+' o comas, y mapea números en texto.
        """
        import re
        msg = message_text.lower()
        
        # Eliminar acentos para mayor tolerancia
        def clean_text(text):
            replacements = (
                ("á", "a"),
                ("é", "e"),
                ("í", "i"),
                ("ó", "o"),
                ("ú", "u"),
                ("ñ", "n"),
            )
            for a, b in replacements:
                text = text.replace(a, b)
            return text

        msg = clean_text(msg)
        
        # Segmentar la frase por delimitadores comunes de lista
        parts = re.split(r'[,y\+]+', msg)
        
        products = list(Product.objects.for_tenant(self.tenant).filter(is_available=True))
        added_items = []
        
        spanish_numbers = {
            'un': 1, 'una': 1, 'uno': 1, '1': 1,
            'dos': 2, '2': 2,
            'tres': 3, '3': 3,
            'cuatro': 4, '4': 4,
            'cinco': 5, '5': 5,
            'seis': 6, '6': 6,
            'siete': 7, '7': 7,
            'ocho': 8, '8': 8,
            'nueve': 9, '9': 9,
            'diez': 10, '10': 10
        }
        
        filler_words = {
            'quiero', 'dame', 'traeme', 'pedir', 'agregar', 'el', 'la', 'los', 'las',
            'de', 'con', 'a', 'para', 'por', 'favor', 'queria', 'quisiera', 'deseo',
            'agregame', 'pido', 'tentar', 'tenta', 'plato', 'platos', 'pedido', 'agregarme'
        }
        
        for part in parts:
            part = part.strip()
            if not part:
                continue
                
            # Extraer cantidad numérica (palabra o número)
            qty = 1
            words = part.split()
            for w in words:
                if w in spanish_numbers:
                    qty = spanish_numbers[w]
                    break
                elif w.isdigit():
                    qty = int(w)
                    break
                    
            # Quedarnos con las palabras descriptivas del producto
            meaningful_words = [w for w in words if w not in filler_words and w not in spanish_numbers and len(w) > 1]
            if not meaningful_words:
                meaningful_words = [w for w in words if w not in filler_words and w not in spanish_numbers]
                
            if not meaningful_words:
                continue
                
            best_prod = None
            best_score = 0
            
            for p in products:
                p_name = clean_text(p.name.lower())
                p_keywords = clean_text(p.keywords.lower()) if p.keywords else ""
                
                score = 0
                for w in meaningful_words:
                    # Dar puntos altos por coincidencia de palabra completa
                    if w in p_name.split() or w in [kw.strip() for kw in p_keywords.split(',')]:
                        score += 10
                    # Puntos medios por coincidencia bidireccional (palabra en nombre o al revés)
                    elif w in p_name or p_name in w:
                        score += 5
                    elif p_keywords:
                        for kw in p_keywords.split(','):
                            kw = kw.strip()
                            if kw and (kw in w or w in kw):
                                score += 5
                                break
                        
                if score > best_score:
                    best_score = score
                    best_prod = p
                    
            if best_prod and best_score > 0:
                added_items.append((best_prod, qty))
                
        return added_items

    def _call_mock_agent(self, message_text):
        """
        Fallback simulado e inteligente sin claves API (ideal para pruebas locales de ngrok).
        """
        msg = message_text.lower()
        cart = self.session.context.get('cart', [])

        # Transición de estado a 'browsing' si el chat acaba de iniciar
        if self.session.state == ChatState.IDLE:
            self.session.state = ChatState.BROWSING
            self.session.save(update_fields=['state'])

        # Flujo de Menú / Catálogo
        if any(w in msg for w in ['hola', 'buen', 'menu', 'carta', 'plato', 'comer', 'que tienen']):
            products = Product.objects.for_tenant(self.tenant).filter(is_available=True)
            platos_str = ""
            for p in products:
                platos_str += f"🍔 *{p.name}* - ${p.price}\n   _{p.description}_\n\n"
            
            return (
                f"¡Hola! Bienvenido a *{self.tenant.name}*! 🍕✨\n\n"
                f"Este es nuestro menú del día:\n\n{platos_str}"
                f"Para ordenar, simplemente dime qué plato te tienta y cuántos deseas (ejemplo: 'Quiero pedir 2 hamburguesas dobles' o 'Agrégame una Fugazzeta')."
            )

        # Flujo de Agregar al Carrito
        elif any(w in msg for w in ['agregar', 'quiero', 'pedir', 'dame', 'agrega', 'agregame', 'adicionar']):
            added_items = self._parse_order_items(message_text)
            if added_items:
                added_lines = []
                for prod, qty in added_items:
                    self.agregar_al_carrito(producto_id=prod.id, cantidad=qty)
                    added_lines.append(f"*{qty}x {prod.name}*")
                
                added_str = " y ".join(added_lines)
                return (
                    f"¡Entendido! Agregué {added_str} a tu pedido. 🛒\n"
                    f"¿Deseas agregar algo más, o prefieres proceder con el pago? Escribe 'ver pedido' o 'pagar'."
                )
            
            # Fallback simple si no encontró palabras descriptivas
            prod = Product.objects.for_tenant(self.tenant).first()
            if prod:
                qty = 1
                for word in msg.split():
                    if word.isdigit():
                        qty = int(word)
                        break

                self.agregar_al_carrito(producto_id=prod.id, cantidad=qty)
                
                return (
                    f"¡Entendido! Agregué *{qty}x {prod.name}* a tu pedido. 🛒\n"
                    f"¿Deseas agregar algo más, o prefieres proceder con el pago? Escribe 'ver pedido' o 'pagar'."
                )
            return "Lo siento, en este momento no tenemos productos disponibles en la carta."

        # Flujo de Ver Carrito
        elif any(w in msg for w in ['carrito', 'pedido', 'llevo', 'que compre']):
            return self.ver_carrito()

        # Flujo de Vaciar Carrito
        elif 'vaciar' in msg or 'limpiar' in msg:
            return self.vaciar_carrito()

        # Flujo de Pago / Confirmación
        elif any(w in msg for w in ['pagar', 'comprar', 'confirmar', 'listo']):
            if not cart:
                return "Tu carrito está vacío. ¡Mira nuestro 'menu' para elegir algo delicioso!"
            
            self.session.state = ChatState.ORDERING
            self.session.save(update_fields=['state'])
            
            return (
                "Excelente. ¿Cómo prefieres abonar tu pedido? 💳\n\n"
                "1. *Transferencia Bancaria*\n"
                "2. *Efectivo* (al recibir/retirar)\n\n"
                "Por favor, indícame tu opción preferida."
            )

        # Configurar método de pago
        elif self.session.state == ChatState.ORDERING and any(w in msg for w in ['transferencia', 'efectivo', '1', '2']):
            metodo = 'transfer' if 'transfer' in msg or '1' in msg else 'cash'
            self.establecer_forma_pago(metodo=metodo)
            
            # Pedir datos de envío
            return (
                f"Perfecto, método de pago seleccionado: *{self.session.context.get('payment_method').upper()}*.\n\n"
                "Para finalizar el pedido, por favor indícame tu *Nombre completo* y la *Dirección de entrega* (o escribe 'Retiro local')."
            )

        # Confirmación final de la orden
        elif self.session.state == ChatState.ORDERING:
            direccion = "Retiro en local" if 'retiro' in msg or 'local' in msg else message_text
            nombre = self.session.context.get('customer_name', 'Cliente')
            
            summary = self.confirmar_pedido(
                nombre_cliente=nombre,
                tipo_entrega='pickup' if 'retiro' in msg or 'local' in msg else 'delivery',
                direccion=direccion
            )
            return summary

        return (
            f"Lo siento, no logré comprender. 🤔\n"
            f"Puedes escribir *'menu'* para ver la carta, *'carrito'* para ver tu pedido, o *'pagar'* para finalizar tu compra."
        )

    # ==========================================
    # HERRAMIENTAS / TOOLS (Llamadas por Gemini)
    # ==========================================

    def buscar_productos(self, query: str) -> str:
        """Busca productos en el catálogo que coincidan con la búsqueda (Fuzzy/Palabras clave)."""
        logger.info(f"Tool ejecutada: buscar_productos('{query}')")
        products = Product.objects.for_tenant(self.tenant).filter(is_available=True)
        results = []
        for p in products:
            if query.lower() in p.name.lower() or query.lower() in p.description.lower() or (p.keywords and query.lower() in p.keywords.lower()):
                results.append(f"ID: {p.id} | {p.name} - ${p.price} ({p.description})")
        
        if results:
            return "Productos encontrados:\n" + "\n".join(results)
        return f"No encontré ningún plato que coincida con '{query}'. Pídele al cliente que revise el menú."

    def agregar_al_carrito(self, producto_id: int, cantidad: int) -> str:
        """Agrega un producto al carrito de compras indicando su ID y cantidad."""
        logger.info(f"Tool ejecutada: agregar_al_carrito(ID: {producto_id}, Cant: {cantidad})")
        try:
            prod = Product.objects.for_tenant(self.tenant).get(id=producto_id, is_available=True)
            cart = self.session.context.get('cart', [])

            # Buscar si el producto ya existe en el carrito
            found = False
            for item in cart:
                if item['product_id'] == prod.id:
                    item['qty'] += cantidad
                    found = True
                    break
            
            if not found:
                cart.append({
                    'product_id': prod.id,
                    'name': prod.name,
                    'qty': cantidad,
                    'price': float(prod.price)
                })

            self.session.context['cart'] = cart
            self.session.state = ChatState.ORDERING  # Pasa a ordenar una vez agrega cosas
            self.session.save(update_fields=['context', 'state'])
            
            return f"Exitoso: Se agregaron {cantidad}x '{prod.name}' al carrito."
        except Product.DoesNotExist:
            return f"Error: No existe ningún producto disponible con el ID {producto_id}."

    def ver_carrito(self) -> str:
        """Muestra el carrito de compras actual del cliente."""
        logger.info("Tool ejecutada: ver_carrito()")
        cart = self.session.context.get('cart', [])
        if not cart:
            return "El carrito de compras está vacío."
        
        lines = []
        total = 0.0
        for item in cart:
            sub = item['qty'] * item['price']
            total += sub
            lines.append(f"🛒 {item['qty']}x *{item['name']}* - ${item['price']} (Subtotal: ${sub:.2f})")
        
        lines.append(f"\n*TOTAL DEL PEDIDO: ${total:.2f}*")
        return "\n".join(lines)

    def vaciar_carrito(self) -> str:
        """Vacia por completo el carrito de compras actual."""
        logger.info("Tool ejecutada: vaciar_carrito()")
        self.session.context['cart'] = []
        self.session.state = ChatState.BROWSING
        self.session.save(update_fields=['context', 'state'])
        return "El carrito de compras ha sido vaciado exitosamente. El cliente vuelve al estado de navegación."

    def establecer_forma_pago(self, metodo: str) -> str:
        """Establece el método de pago del cliente. Debe ser 'cash' (efectivo) o 'transfer' (transferencia)."""
        logger.info(f"Tool ejecutada: establecer_forma_pago('{metodo}')")
        if metodo not in ['cash', 'transfer']:
            return "Error: Método de pago inválido. Debe ser 'cash' o 'transfer'."
        
        self.session.context['payment_method'] = metodo
        self.session.save(update_fields=['context'])
        return f"Exitoso: Método de pago establecido en '{metodo}'."

    def confirmar_pedido(self, nombre_cliente: str, tipo_entrega: str, direccion: str = "", notas: str = "") -> str:
        """Crea el pedido final en la base de datos a partir del carrito de compras actual."""
        logger.info(f"Tool ejecutada: confirmar_pedido('{nombre_cliente}', '{tipo_entrega}')")
        cart = self.session.context.get('cart', [])
        if not cart:
            return "Error: No se puede confirmar un pedido con el carrito vacío."

        if tipo_entrega not in ['delivery', 'pickup']:
            return "Error: tipo_entrega debe ser 'delivery' o 'pickup'."

        # Calcular el monto total
        total = sum(item['qty'] * item['price'] for item in cart)
        payment_method = self.session.context.get('payment_method', 'cash')

        # Crear el Pedido en base de datos
        order = Order.objects.create(
            tenant=self.tenant,
            session=self.session,
            customer_phone=self.session.customer_phone,
            customer_name=nombre_cliente,
            items=cart,
            total=total,
            payment_method=payment_method,
            payment_status=PaymentStatus.PENDING,
            delivery_type=tipo_entrega,
            delivery_address=direccion if tipo_entrega == 'delivery' else "Retiro en Local",
            notes=notas
        )

        # Limpiar carrito
        self.session.context['cart'] = []
        
        # Transición de estado conversacional final
        if payment_method == 'transfer':
            self.session.state = ChatState.AWAITING_RECEIPT
            self.session.save(update_fields=['context', 'state'])
            
            # Devolver instrucciones de CBU
            return (
                f"🎉 *¡PEDIDO REGISTRADO EXITOSAMENTE #{order.id}!* 🎉\n\n"
                f"Gracias, *{nombre_cliente}*. Hemos tomado tu pedido por un total de *${total:.2f}*.\n\n"
                f"Como elegiste pagar mediante *Transferencia Bancaria*, por favor realiza el envío a la siguiente cuenta:\n"
                f"🏦 *Banco/Entidad:* {self.tenant.name}\n"
                f"🔑 *CBU/CVU:* `{self.tenant.bank_data.get('cbu', '0000003100000000123456')}`\n"
                f"🏷️ *Alias:* *{self.tenant.bank_data.get('alias', 'la.farola.palermo')}*\n"
                f"👤 *Titular:* {self.tenant.bank_data.get('titular', 'Alberto Farola S.A.')}\n\n"
                f"⚠️ *IMPORTANTE:* Una vez realizada la transferencia, **envíame una foto legible del comprobante aquí mismo**. "
                f"Mi validador de cobros automático procesará tu pago de inmediato."
            )
        else:
            self.session.state = ChatState.CONFIRMED
            self.session.save(update_fields=['context', 'state'])
            
            return (
                f"🎉 *¡PEDIDO CONFIRMADO EXITOSAMENTE #{order.id}!* 🎉\n\n"
                f"¡Gracias, *{nombre_cliente}*! Tu pedido por un total de *${total:.2f}* ha sido registrado.\n\n"
                f"Como seleccionaste pago en *Efectivo*, abonarás el monto al momento del retiro o la entrega en tu domicilio.\n"
                f"Te avisaremos en cuanto el local empiece a preparar tu comida. ¡Que lo disfrutes! 🍕🛵"
            )

    # ==========================================
    # UTILERÍAS
    # ==========================================

    def _get_catalog_summary(self) -> str:
        """Devuelve un string condensado del menú para inyectar en el prompt de la IA."""
        products = Product.objects.for_tenant(self.tenant).filter(is_available=True).select_related('category')
        summary_lines = []
        for p in products:
            cat_name = p.category.name if p.category else "Otros"
            summary_lines.append(f"- [{cat_name}] ID {p.id}: {p.name} - ${p.price:.2f} ({p.description}) | Tags: {p.keywords or ''}")
        return "\n".join(summary_lines)

    def _get_catalog_summary_conversational(self) -> str:
        """Devuelve un string del menú bien formateado para clientes humanos de WhatsApp."""
        from apps.webhooks.utils import get_catalog_summary_conversational
        return get_catalog_summary_conversational(self.tenant)

    def _send_whatsapp_response(self, text):
        """
        Simula o envía la respuesta real de WhatsApp Cloud API.
        Si el token y número de teléfono son reales, realiza la petición POST.
        """
        print(f"🤖 [IA RESPUESTA] -> {text[:100].replace('\n', ' ')}...")
        
        logger.info(f"--- [ENVÍO WHATSAPP] ---")
        logger.info(f"Para original: {self.session.customer_phone}")
        logger.info(f"De: Tenant '{self.tenant.slug}' (ID de Teléfono: {self.tenant.whatsapp_phone_number_id})")
        logger.info(f"Mensaje: \n{text}")
        logger.info(f"------------------------")
        
        phone_number_id = self.tenant.whatsapp_phone_number_id
        token = self.tenant.whatsapp_token

        # Limpiar número utilizando el helper centralizado
        from apps.webhooks.utils import clean_whatsapp_number
        to_phone = clean_whatsapp_number(self.session.customer_phone)

        print(f"👉 Enviando a Meta -> Destinatario: {to_phone}")
        logger.info(f"👉 Intentando enviar mensaje de WhatsApp a: '{to_phone}'")

        # Si las credenciales parecen válidas (no de semilla ficticia), enviamos de verdad
        if phone_number_id and token and not token.startswith("meta_token_val"):
            import requests
            url = f"https://graph.facebook.com/v18.0/{phone_number_id}/messages"
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json"
            }
            
            payload = {
                "messaging_product": "whatsapp",
                "to": to_phone,
                "type": "text",
                "text": {
                    "body": text
                }
            }
            
            try:
                response = requests.post(url, headers=headers, json=payload, timeout=10)
                if response.status_code in [200, 201, 204]:
                    print(f"🟢 [META RESPONSE] Status: {response.status_code}")
                else:
                    print(f"🔴 [META ERROR RESPONSE] Status: {response.status_code} | Detalle: {response.text}")
                logger.info(f"Respuesta de WhatsApp Cloud API (Status Code {response.status_code}): {response.text}")
            except Exception as e:
                print(f"❌ [META ERROR]: {str(e)}")
                logger.error(f"Error crítico al disparar mensaje por WhatsApp API: {str(e)}")
        else:
            print(f"⚠️ [ENVÍO OMITIDO] Credenciales de prueba/semilla para '{self.tenant.slug}'.")
            logger.warning(
                f"⚠️ Envío omitido. Las credenciales de WhatsApp del Tenant '{self.tenant.slug}' "
                f"son las de prueba/semilla (Token: '{token}').\n"
                f"👉 Por favor configure credenciales reales en: http://127.0.0.1:8000/dashboard/settings/"
            )

    def _send_whatsapp_image_response(self, image_url, caption):
        """
        Envía un mensaje con imagen y texto de pie (caption) a través de WhatsApp Cloud API.
        """
        print(f"📷 [IA RESPUESTA IMAGEN] -> {image_url} | Caption: {caption[:100].replace('\n', ' ')}...")
        
        logger.info(f"--- [ENVÍO WHATSAPP IMAGEN] ---")
        logger.info(f"Para original: {self.session.customer_phone}")
        logger.info(f"Imagen URL: {image_url}")
        logger.info(f"Pie: {caption}")
        logger.info(f"-------------------------------")
        
        phone_number_id = self.tenant.whatsapp_phone_number_id
        token = self.tenant.whatsapp_token

        # Limpiar número utilizando el helper centralizado
        from apps.webhooks.utils import clean_whatsapp_number
        to_phone = clean_whatsapp_number(self.session.customer_phone)

        if phone_number_id and token and not token.startswith("meta_token_val"):
            import requests
            url = f"https://graph.facebook.com/v18.0/{phone_number_id}/messages"
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json"
            }
            
            payload = {
                "messaging_product": "whatsapp",
                "to": to_phone,
                "type": "image",
                "image": {
                    "link": image_url,
                    "caption": caption
                }
            }
            
            try:
                response = requests.post(url, headers=headers, json=payload, timeout=10)
                if response.status_code in [200, 201, 204]:
                    print(f"🟢 [META IMAGE RESPONSE] Status: {response.status_code}")
                else:
                    print(f"🔴 [META IMAGE ERROR RESPONSE] Status: {response.status_code} | Detalle: {response.text}")
                logger.info(f"Respuesta de WhatsApp Cloud API Imagen (Status Code {response.status_code}): {response.text}")
            except Exception as e:
                print(f"❌ [META IMAGE ERROR]: {str(e)}")
                logger.error(f"Error crítico al disparar imagen por WhatsApp API: {str(e)}")
        else:
            print(f"⚠️ [ENVÍO OMITIDO] Credenciales de prueba/semilla para '{self.tenant.slug}'.")
            logger.warning(
                f"⚠️ Envío omitido. Las credenciales de WhatsApp del Tenant '{self.tenant.slug}' "
                f"son las de prueba/semilla (Token: '{token}')."
            )

    def _send_typing_indicator(self, message_id):
        """
        Envía un indicador de 'escribiendo' (typing indicator) a WhatsApp Cloud API.
        Marca el mensaje como leído al mismo tiempo.
        """
        if not message_id:
            return

        phone_number_id = self.tenant.whatsapp_phone_number_id
        token = self.tenant.whatsapp_token

        if phone_number_id and token and not token.startswith("meta_token_val"):
            import requests
            url = f"https://graph.facebook.com/v18.0/{phone_number_id}/messages"
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json"
            }
            
            payload = {
                "messaging_product": "whatsapp",
                "status": "read",
                "message_id": message_id,
                "typing_indicator": {
                    "type": "text"
                }
            }
            
            try:
                response = requests.post(url, headers=headers, json=payload, timeout=5)
                logger.info(f"Typing indicator enviado para mensaje ID: {message_id} | Status: {response.status_code}")
            except Exception as e:
                logger.error(f"Error al enviar typing indicator: {str(e)}")

    def send_owner_payment_confirmation(self, order):
        """
        Envía un mensaje interactivo con botones al dueño del local para que confirme
        la acreditación del pago de una transferencia.
        """
        from apps.webhooks.utils import clean_whatsapp_number
        owner_phone = clean_whatsapp_number(self.tenant.owner_whatsapp)
            
        print(f"👉 Enviando botones de confirmación de pago al dueño: {owner_phone}")
        logger.info(f"Enviando botones de confirmación de pago al dueño: {owner_phone}")
        
        phone_number_id = self.tenant.whatsapp_phone_number_id
        token = self.tenant.whatsapp_token
        
        if phone_number_id and token and not token.startswith("meta_token_val"):
            import requests
            url = f"https://graph.facebook.com/v18.0/{phone_number_id}/messages"
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json"
            }
            
            # Estructurar el mensaje interactivo con botones reales de Meta Cloud API
            payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": owner_phone,
                "type": "interactive",
                "interactive": {
                    "type": "button",
                    "header": {
                        "type": "text",
                        "text": "🧾 NUEVA TRANSFERENCIA"
                    },
                    "body": {
                        "text": (
                            f"Hola. El cliente *{order.customer_name}* ({order.customer_phone}) "
                            f"envió un comprobante para el Pedido *#{order.id}*.\n\n"
                            f"💰 *Monto del Pedido:* ${order.total:.2f}\n"
                            f"🔍 *Monto en el Recibo:* ${order.ocr_extracted_data.get('monto', 0.0):.2f}\n"
                            f"👤 *Titular:* {order.ocr_extracted_data.get('titular_origen', 'N/A')}\n"
                            f"🏦 *Origen:* {order.ocr_extracted_data.get('entidad_origen', 'N/A')}\n\n"
                            f"¿Confirmas que la transferencia impactó en tu cuenta?"
                        )
                     },
                     "footer": {
                         "text": f"SaaS Gastro | Pedido #{order.id}"
                     },
                     "action": {
                         "buttons": [
                             {
                                 "type": "reply",
                                 "reply": {
                                     "id": f"confirm_pay_{order.id}",
                                     "title": "✅ Sí, recibida"
                                 }
                             },
                             {
                                 "type": "reply",
                                 "reply": {
                                     "id": f"reject_pay_{order.id}",
                                     "title": "❌ No, rechazar"
                                 }
                             }
                         ]
                     }
                 }
            }
            
            try:
                response = requests.post(url, headers=headers, json=payload, timeout=10)
                if response.status_code in [200, 201, 204]:
                    print(f"🟢 [META RESPONSE DUEÑO] Status: {response.status_code}")
                else:
                    print(f"🔴 [META ERROR DUEÑO RESPONSE] Status: {response.status_code} | Detalle: {response.text}")
                logger.info(f"Botones enviados al dueño (Status {response.status_code}): {response.text}")
            except Exception as e:
                print(f"❌ [META ERROR DUEÑO]: {str(e)}")
                logger.error(f"Error al enviar botones al dueño: {str(e)}")
        else:
            print(f"⚠️ [ENVÍO OMITIDO] Credenciales del local son las de prueba/semilla.")


