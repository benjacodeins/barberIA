# 🍽️ Plan de Implementación: SaaS Multi-Tenant Gastronómico con Agente IA en WhatsApp

> **Rol:** Arquitecto de Software Senior · Experto Django · IA · Product Manager SaaS  
> **Fecha:** Mayo 2026 | **Stack:** Django · PostgreSQL · Celery · Redis · WhatsApp Cloud API · Gemini 2.5

---

## 1. Arquitectura de Datos — Modelado Multi-Tenant

### Decisión Arquitectónica: Shared Database + `tenant_id`

**Recomendación: Esquema compartido con columna `tenant_id` (Row-Level Tenancy)**

| Criterio | Esquemas separados | Shared + tenant_id ✅ |
|---|---|---|
| Complejidad operativa | Alta (migraciones por tenant) | Baja (una sola migración) |
| Costo de BD | Alto (N conexiones) | Bajo |
| Escalabilidad inicial | Compleja | Simple |
| Aislamiento de datos | Máximo | Suficiente con RLS / ORM filtering |
| Ideal para | Enterprise (>500 tenants grandes) | SaaS B2B Growth (1–500 tenants) |

Para la fase inicial y de crecimiento de este producto, `tenant_id` compartido es la elección correcta. Se implementa seguridad a nivel ORM con un `TenantAwareManager` que filtra automáticamente.

---

### Modelos Principales Django

```python
# core/models.py

class Tenant(models.Model):
    """Representa un negocio gastronómico (cliente del SaaS)."""
    name = models.CharField(max_length=255)
    slug = models.SlugField(unique=True)
    whatsapp_phone_number_id = models.CharField(max_length=50, unique=True)
    whatsapp_token = models.TextField()          # Token de acceso WA Cloud API
    owner_whatsapp = models.CharField(max_length=20)  # Para notificaciones al dueño
    is_active = models.BooleanField(default=True)
    business_hours = models.JSONField(default=dict) # {"mon": ["09:00","22:00"], ...}
    bank_data = models.JSONField(default=dict)       # {"cbu": "...", "alias": "...", "titular": "..."}
    ai_personality_context = models.TextField(blank=True)  # Prompt base inyectado al agente
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Negocio (Tenant)"


class TenantAwareModel(models.Model):
    """Clase base abstracta. TODOS los modelos heredan de aquí."""
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)

    objects = TenantAwareManager()  # Manager personalizado

    class Meta:
        abstract = True


class Category(TenantAwareModel):
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)


class Product(TenantAwareModel):
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    photo = models.ImageField(upload_to='products/', blank=True)
    is_available = models.BooleanField(default=True)
    stock = models.IntegerField(null=True, blank=True)  # None = sin límite
    keywords = models.TextField(blank=True)  # Alias para el agente IA ("milanesa", "milas")


class ChatSession(TenantAwareModel):
    """Una conversación activa de WhatsApp con un cliente final."""
    customer_phone = models.CharField(max_length=20)
    state = models.CharField(max_length=50, choices=ChatState.choices, default=ChatState.IDLE)
    context = models.JSONField(default=dict)  # Carrito temporal, última intención, etc.
    conversation_history = models.JSONField(default=list)  # [{role, content}, ...]
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('tenant', 'customer_phone')


class Order(TenantAwareModel):
    session = models.ForeignKey(ChatSession, on_delete=models.SET_NULL, null=True)
    customer_phone = models.CharField(max_length=20)
    customer_name = models.CharField(max_length=255, blank=True)
    items = models.JSONField()           # [{"product_id": 1, "name": "...", "qty": 2, "price": 500}]
    total = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=30, choices=[('transfer','Transferencia'),('cash','Efectivo')])
    payment_status = models.CharField(max_length=30, choices=PaymentStatus.choices, default='pending')
    delivery_type = models.CharField(max_length=20, choices=[('delivery','Delivery'),('pickup','Retiro')])
    delivery_address = models.TextField(blank=True)
    receipt_image_url = models.URLField(blank=True)
    ocr_extracted_data = models.JSONField(null=True, blank=True)  # Datos extraídos del comprobante
    owner_confirmation_wamid = models.CharField(max_length=100, blank=True)  # ID msg enviado al dueño
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class ConversationSample(TenantAwareModel):
    """Historial de conversaciones subido por el dueño para personalizar el tono."""
    raw_text = models.TextField()
    source_format = models.CharField(max_length=10, choices=[('txt','TXT'),('csv','CSV')])
    processed = models.BooleanField(default=False)
    vector_store_id = models.CharField(max_length=255, blank=True)  # ID en ChromaDB/Pinecone
    uploaded_at = models.DateTimeField(auto_now_add=True)
```

```python
# core/managers.py
class TenantAwareManager(models.Manager):
    def for_tenant(self, tenant):
        return self.get_queryset().filter(tenant=tenant)
```

```python
# core/states.py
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
```

---

## 2. Diseño del Sistema e Integraciones

### Diagrama de Flujo de Componentes

```
Cliente WhatsApp
      │
      ▼
[WhatsApp Cloud API] ──webhook──▶ [Django /webhook/] ──▶ [Redis Queue]
                                                               │
                                        ┌──────────────────────┘
                                        ▼
                              [Celery Worker: process_message]
                                        │
                         ┌──────────────┴──────────────┐
                         ▼                             ▼
                  [Identificar Tenant]        [Cargar ChatSession]
                  por phone_number_id         (estado + historial)
                         │
                         ▼
                  [Agente LangChain + Gemini]
                         │
              ┌──────────┴────────────┐
              ▼                       ▼
       [Tools Django]         [Vision API - OCR]
       (check_product,        (process_receipt)
        create_order,
        get_bank_data)
              │
              ▼
    [Formatear respuesta]
              │
              ▼
    [WhatsApp Cloud API] ──▶ Cliente / Dueño
```

### Componentes Clave

| Componente | Tecnología | Responsabilidad |
|---|---|---|
| Web Server | Django + Gunicorn | Panel admin, endpoints REST, webhooks |
| Task Queue | Celery + Redis | Procesamiento asíncrono de mensajes IA |
| Base de Datos | PostgreSQL | Datos de tenants, pedidos, sesiones |
| Vector Store | ChromaDB (local) / Pinecone (prod) | RAG de personalidad del negocio |
| LLM | Gemini 1.5 Flash/Pro | Interpretación, generación, OCR |
| Orquestador IA | LangChain | Agente con herramientas y memoria |
| Almacenamiento | S3 / Cloudflare R2 | Imágenes de productos y comprobantes |
| Caché | Redis | Rate limiting, deduplicación de webhooks |

---

## 3. Estrategia de Inteligencia Artificial

### Framework: LangChain (Recomendado sobre LlamaIndex y llamadas directas)

**Justificación:**
- LlamaIndex es superior para RAG puro, pero LangChain tiene mejor soporte para **agentes con herramientas** (nuestro caso principal).
- Las **llamadas directas a la API** no escalan: no manejan memoria, herramientas ni estado.
- LangChain provee `AgentExecutor`, `ConversationBufferMemory`, y `Tool` wrappers listos para producción.

### 3.1 Arquitectura del Agente

```python
# ai/agent.py
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain.memory import ConversationBufferWindowMemory
from langchain_core.prompts import ChatPromptTemplate

def build_agent(tenant: Tenant, session: ChatSession) -> AgentExecutor:
    llm = ChatGoogleGenerativeAI(model="gemini-1.5-flash", temperature=0.7)

    # Sistema de personalidad inyectada
    system_prompt = f"""
    Eres el asistente virtual de {tenant.name}. 
    Tu personalidad y tono de comunicación: {tenant.ai_personality_context}
    
    REGLAS CRÍTICAS:
    - Solo puedes ofrecer productos del menú de {tenant.name}.
    - Nunca inventes precios. Siempre usa la herramienta check_product.
    - Si algo no está disponible, ofrece alternativas del menú.
    - Responde siempre en el mismo idioma que el cliente.
    - Sé cálido, natural y conciso. Máximo 3-4 líneas por respuesta.
    
    Horarios: {tenant.business_hours}
    """

    tools = [
        get_menu_tool(tenant),
        check_product_availability_tool(tenant),
        create_order_tool(tenant, session),
        get_bank_data_tool(tenant),
        process_receipt_tool(),
    ]

    memory = ConversationBufferWindowMemory(
        k=15,  # Últimos 15 turnos
        memory_key="chat_history",
        return_messages=True,
        chat_memory=DjangoChatMessageHistory(session)  # Backend personalizado
    )

    prompt = ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        ("placeholder", "{chat_history}"),
        ("human", "{input}"),
        ("placeholder", "{agent_scratchpad}"),
    ])

    agent = create_tool_calling_agent(llm, tools, prompt)
    return AgentExecutor(agent=agent, tools=tools, memory=memory, verbose=True)
```

### 3.2 Herramientas (Tools) del Agente

```python
# ai/tools.py

@tool
def check_product_availability(tenant_id: int, product_query: str) -> dict:
    """Verifica si un producto está disponible y retorna precio actual."""
    products = Product.objects.for_tenant(tenant_id).filter(
        is_available=True,
        name__icontains=product_query
    )
    # También busca por keywords
    return {"available": products.exists(), "products": list(products.values())}

@tool
def get_bank_data(tenant_id: int) -> dict:
    """Retorna los datos bancarios del negocio para transferencias."""
    tenant = Tenant.objects.get(id=tenant_id)
    return tenant.bank_data

@tool
def process_receipt_image(image_url: str) -> dict:
    """Procesa una imagen de comprobante de pago usando Vision IA."""
    import google.generativeai as genai
    model = genai.GenerativeModel('gemini-1.5-pro')
    
    # Descarga imagen y procesa
    response = model.generate_content([
        "Extrae del comprobante: monto total, nombre del emisor, fecha y hora. "
        "Responde SOLO en JSON con keys: amount, sender, datetime, bank.",
        fetch_image(image_url)
    ])
    return parse_json_response(response.text)

@tool  
def create_or_update_order(tenant_id: int, session_id: int, items: list, total: float) -> dict:
    """Crea o actualiza el pedido actual en la base de datos."""
    order, created = Order.objects.update_or_create(
        tenant_id=tenant_id, session_id=session_id,
        payment_status='pending',
        defaults={"items": items, "total": total}
    )
    return {"order_id": order.id, "total": str(order.total)}
```

### 3.3 Personalización de Tono (RAG sobre historial)

```
Flujo de procesamiento del historial subido:

1. Dueño sube CSV/TXT con conversaciones anteriores
2. Celery task: parse_conversation_history()
   └── Extrae pares (cliente_dijo → negocio_respondió)
   └── Genera embeddings con text-embedding-004 de Google
   └── Almacena en ChromaDB con metadata {tenant_id, style_tags}
3. En cada consulta al agente:
   └── RAG retrieval: busca las 3 respuestas más similares del historial
   └── Se inyectan como "ejemplos de tono" en el system prompt
```

---

## 4. Manejo de Webhooks y Máquina de Estados

### 4.1 Endpoint de Webhook (Sin timeouts)

```python
# webhooks/views.py
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse
import json

@csrf_exempt
def whatsapp_webhook(request, phone_number_id):
    """
    CRÍTICO: Este endpoint debe responder en < 5 segundos.
    Toda la lógica pesada se delega a Celery.
    """
    if request.method == 'GET':
        # Verificación inicial de Meta
        return verify_webhook(request)

    if request.method == 'POST':
        payload = json.loads(request.body)
        
        # Deduplicación: evitar procesar el mismo mensaje dos veces
        message_id = extract_message_id(payload)
        if redis_client.get(f"processed:{message_id}"):
            return JsonResponse({"status": "duplicate"}, status=200)
        
        redis_client.setex(f"processed:{message_id}", 300, "1")  # TTL 5 min
        
        # Encolar tarea asíncrona y responder inmediatamente a Meta
        process_whatsapp_message.delay(phone_number_id, payload)
        
        return JsonResponse({"status": "queued"}, status=200)
```

### 4.2 Tarea Celery — Máquina de Estados

```python
# tasks/whatsapp.py
@celery_app.task(bind=True, max_retries=3, default_retry_delay=5)
def process_whatsapp_message(self, phone_number_id: str, payload: dict):
    try:
        tenant = Tenant.objects.get(whatsapp_phone_number_id=phone_number_id)
        message = parse_wa_payload(payload)
        
        session, _ = ChatSession.objects.get_or_create(
            tenant=tenant, customer_phone=message.from_phone
        )

        # ── Máquina de estados ──────────────────────────────────────────
        handler = STATE_HANDLERS.get(session.state, handle_idle)
        handler(tenant, session, message)

    except Exception as exc:
        raise self.retry(exc=exc)


# Mapa de handlers por estado
STATE_HANDLERS = {
    ChatState.IDLE:                       handle_idle,
    ChatState.ORDERING:                   handle_ordering,
    ChatState.AWAITING_PAYMENT_METHOD:    handle_payment_method,
    ChatState.AWAITING_RECEIPT:           handle_receipt_upload,
    ChatState.AWAITING_DELIVERY_DATA:     handle_delivery_data,
    ChatState.AWAITING_OWNER_CONFIRMATION: handle_owner_button_reply,
}
```

### 4.3 Flujo de Estados — Diagrama

```
[IDLE]
  │ Cliente escribe → agente responde
  ▼
[ORDERING] ──────────── IA interpreta pedido, verifica stock
  │ "¿Cómo pagás?"
  ▼
[AWAITING_PAYMENT_METHOD]
  ├── "Efectivo" → [CONFIRMED] ──── mensaje final al cliente
  └── "Transferencia"
        ▼
    [AWAITING_RECEIPT] ──── IA envía datos bancarios
        │ Cliente envía imagen comprobante
        ▼
    [AWAITING_DELIVERY_DATA] ──── OCR extrae datos del comprobante
        │ Cliente envía dirección/retiro
        ▼
    [AWAITING_OWNER_CONFIRMATION] ──── Notificación al dueño con botones
        ├── [Confirmar] → [CONFIRMED] ──── mensaje final al cliente
        └── [Rechazar]  → [CANCELLED]
```

### 4.4 Envío de Botones Interactivos al Dueño

```python
def send_owner_confirmation(tenant, order, ocr_data):
    """Envía al dueño un mensaje con botones para confirmar/rechazar pago."""
    wa_client.send_interactive_buttons(
        to=tenant.owner_whatsapp,
        body=f"🔔 *Nuevo pedido #{order.id}*\n"
             f"Cliente: {order.customer_phone}\n"
             f"Total: ${order.total}\n"
             f"💳 Comprobante:\n"
             f"  • Monto: ${ocr_data['amount']}\n"
             f"  • Emisor: {ocr_data['sender']}\n"
             f"  • Fecha: {ocr_data['datetime']}",
        buttons=[
            {"id": f"confirm_{order.id}", "title": "✅ Confirmar Pago"},
            {"id": f"reject_{order.id}",  "title": "❌ Rechazar"},
        ]
    )
```

---

## 5. Fases de Desarrollo (Roadmap)

### Fase 1 — MVP Backend & Panel Admin (Semanas 1–4)
**Objetivo:** Tener Django funcional con todo el panel de gestión.

- [ ] Setup proyecto Django + PostgreSQL + estructura multi-tenant
- [ ] Implementar `TenantAwareModel` y `TenantAwareManager`
- [ ] Modelos: `Tenant`, `Category`, `Product`, `Order`, `ChatSession`
- [ ] Sistema de autenticación: Login por negocio (custom `User` vinculado a `Tenant`)
- [ ] Panel CRUD: Menú (productos, fotos, descripciones, precios, stock)
- [ ] Panel CRUD: Categorías, horarios, datos bancarios
- [ ] Subida y procesamiento de historial de conversaciones (CSV/TXT)
- [ ] Panel de pedidos: vista, filtros por estado, historial
- [ ] Setup Celery + Redis
- [ ] Tests unitarios de modelos y managers

**Entregable:** Panel admin funcional donde el dueño puede gestionar todo su negocio.

---

### Fase 2 — Integración WhatsApp & Flujo Básico (Semanas 5–7)
**Objetivo:** Recibir y enviar mensajes por WhatsApp de forma confiable.

- [ ] Registro de número en WhatsApp Cloud API (por tenant)
- [ ] Endpoint de webhook con verificación Meta y deduplicación Redis
- [ ] Parser de payloads de WA (texto, imagen, botón interactivo)
- [ ] Celery task: `process_whatsapp_message` con retry logic
- [ ] Respuesta automática inicial (mensaje de bienvenida con menú)
- [ ] Envío de menú en texto formateado desde la BD
- [ ] Envío de botones interactivos básicos
- [ ] Logging completo de mensajes entrantes/salientes
- [ ] Tests de integración con webhooks simulados

**Entregable:** El número de WhatsApp recibe mensajes, responde el menú y registra todo.

---

### Fase 3 — Agente IA & Procesamiento de Pagos (Semanas 8–12)
**Objetivo:** El agente maneja el flujo completo de pedido y pago.

- [ ] Setup LangChain + Gemini (API key por tenant o global)
- [ ] Implementar herramientas: `check_product`, `create_order`, `get_bank_data`
- [ ] `DjangoChatMessageHistory`: backend de memoria persistente en BD
- [ ] Máquina de estados completa con todos los handlers
- [ ] Procesamiento de imagen (OCR): `process_receipt_image` con Gemini Vision
- [ ] Flujo de confirmación al dueño con botones interactivos
- [ ] Handler para respuesta del dueño (confirmar/rechazar)
- [ ] Mensaje final de confirmación al cliente
- [ ] RAG: Indexar historial subido en ChromaDB, inyectar en prompt
- [ ] Sistema de fallback: si la IA falla → mensaje de disculpa + reintento

**Entregable:** Flujo E2E completo funcional: pedido → pago → comprobante → confirmación.

---

### Fase 4 — Refinamiento de Tono & Escalamiento (Semanas 13–16)
**Objetivo:** Producto listo para vender a múltiples clientes.

- [ ] Onboarding guiado para nuevos negocios (wizard en el panel)
- [ ] Refinamiento de prompts por industria (hamburguesería, pizzería, cafetería)
- [ ] Dashboard de métricas: pedidos por día, tasa de conversión, tiempo promedio de respuesta
- [ ] Rate limiting por tenant (evitar abusos)
- [ ] Modo "fuera de horario": respuesta automática de horarios
- [ ] Alertas al dueño: pedido sin confirmar > X minutos
- [ ] Pruebas de carga (Locust) sobre el endpoint de webhook
- [ ] Migración a Pinecone para vector store en producción
- [ ] Documentación de API y guía de onboarding para dueños
- [ ] Plan de pricing y billing (Stripe o MercadoPago para el SaaS)

**Entregable:** Producto multi-tenant estable, escalable y listo para clientes reales.

---

## 6. Desafíos Críticos y Mitigación

| # | Desafío | Impacto | Mitigación |
|---|---|---|---|
| 1 | **Timeout del webhook (5s Meta)** | Alto | Responder inmediatamente a Meta, delegar a Celery. NUNCA hacer IA en el hilo del webhook. |
| 2 | **Alucinaciones de precios** | Crítico | El agente NUNCA tiene precios en su contexto directo. Siempre usa `check_product` tool que lee de BD. Precio = ground truth de Django. |
| 3 | **OCR impreciso en comprobantes** | Alto | Gemini Vision extrae datos + se muestra al dueño para validación humana. El dueño siempre confirma, no se confía ciegamente en el OCR. |
| 4 | **Mensajes duplicados de Meta** | Medio | Redis: `SET processed:{wamid} EX 300`. Si ya existe, devolver 200 sin procesar. |
| 5 | **Pérdida de estado de sesión** | Alto | Estado persistido en PostgreSQL (no en memoria). Celery siempre recarga desde BD. |
| 6 | **Aislamiento entre tenants** | Crítico | `TenantAwareManager.for_tenant()` en TODAS las queries. Tests de aislamiento automatizados. Nunca pasar datos entre tenants en el contexto del agente. |
| 7 | **Latencia LLM (2–5s por respuesta)** | Medio | Usar `gemini-1.5-flash` (más rápido). Streaming donde WhatsApp lo permita. Indicador de "escribiendo" (typing action WA). |
| 8 | **Escalabilidad del vector store** | Medio | ChromaDB en desarrollo, Pinecone en producción. Separar colecciones por `tenant_id`. |
| 9 | **Seguridad del webhook** | Alto | Validar firma HMAC-SHA256 de Meta en cada request. Rechazar todo lo que no venga de Meta. |
| 10 | **Gestión de conversaciones largas** | Medio | `ConversationBufferWindowMemory(k=15)`: solo los últimos 15 turnos. Summarize memory para sesiones muy largas. |

---

## 7. Estructura de Proyecto Django Recomendada

```
project/
├── config/
│   ├── settings/
│   │   ├── base.py
│   │   ├── development.py
│   │   └── production.py
│   ├── urls.py
│   └── celery.py
├── apps/
│   ├── tenants/          # Modelo Tenant, gestión de negocios
│   ├── catalog/          # Product, Category
│   ├── orders/           # Order, estados
│   ├── chat/             # ChatSession, ConversationSample
│   ├── webhooks/         # Endpoint WhatsApp, verificación, parsing
│   ├── ai_agent/         # LangChain agent, tools, memory, OCR
│   └── dashboard/        # Panel admin para dueños (vistas Django)
├── services/
│   ├── whatsapp.py       # Cliente WhatsApp Cloud API
│   ├── vector_store.py   # ChromaDB / Pinecone abstraction
│   └── ocr.py            # Gemini Vision wrapper
├── tasks/
│   ├── whatsapp.py       # Celery tasks de procesamiento
│   └── indexing.py       # Celery tasks de RAG indexing
└── tests/
    ├── test_tenant_isolation.py
    ├── test_webhook_deduplication.py
    └── test_agent_tools.py
```

---

## Decisiones Tecnológicas Finales

### 🗄️ Base de Datos — PostgreSQL
**Elección:** PostgreSQL  
**Alternativas descartadas:** MySQL, SQLite, MongoDB

**¿Por qué PostgreSQL?**
- **JSONB nativo:** Los campos `context`, `items`, `bank_data`, `ocr_extracted_data` y `conversation_history` se almacenan como JSONB, que permite queries indexadas dentro del JSON (`items @> '[{"product_id": 1}]'`). MySQL tiene JSON pero sin el mismo nivel de indexación.
- **Row-Level Security (RLS):** PostgreSQL permite definir políticas de seguridad a nivel de fila, lo que es una capa extra de protección para el aislamiento multi-tenant, además del `TenantAwareManager`.
- **Full-Text Search:** Para buscar productos por nombre o keywords sin necesidad de Elasticsearch en las primeras fases.
- **Transacciones ACID robustas:** Crítico cuando el agente IA crea/modifica pedidos concurrentemente desde múltiples workers de Celery. No podemos tener race conditions en stock o totales de pedidos.
- **Soporte de Django:** El ORM de Django tiene integración de primera clase con PostgreSQL (ArrayField, JSONBField, etc.). No hay equivalente de calidad para MongoDB.
- **Ecosistema de herramientas:** pgAdmin, Supabase, Railway, Neon — todas las plataformas cloud modernas lo soportan nativamente y con planes gratuitos generosos para arrancar.

> **SQLite descartado** porque no soporta concurrencia real (un solo writer a la vez), lo que colapsa con Celery workers múltiples.
> **MongoDB descartado** porque los datos del sistema son relacionales por naturaleza (Tenant → Product → Order → ChatSession) y las garantías ACID son no negociables.

---

### 🏗️ Multi-Tenancy — `tenant_id` Compartido (Row-Level)
**Elección:** Shared Database + columna `tenant_id`  
**Alternativas descartadas:** Esquemas separados por tenant (Schema-per-tenant)

**¿Por qué `tenant_id` compartido?**
- **Una sola migración para todos:** Con esquemas separados, cada vez que agregas un campo nuevo debés ejecutar la migración N veces (una por cada tenant activo). Con `tenant_id`, una sola migración actualiza todos.
- **Pool de conexiones eficiente:** PostgreSQL tiene un límite práctico de conexiones simultáneas (~100–200 en instancias pequeñas). Con esquemas separados necesitás al menos 1 conexión por tenant activo. Con `tenant_id`, todos comparten el mismo pool.
- **Simplicidad operativa:** No hay lógica de "conectarse al esquema correcto" en cada request. El `TenantAwareManager` filtra automáticamente por `tenant_id` en todas las queries.
- **Escalabilidad inicial:** Para 1–200 tenants con volumen moderado, es perfectamente suficiente. El salto a esquemas separados se justifica cuando un tenant tiene millones de filas o requiere compliance estricto (GDPR, datos médicos).
- **Desventaja conocida y mitigada:** El riesgo es mezclar datos entre tenants por bug. Se mitiga con tests de aislamiento automatizados y el manager que filtra por defecto.

---

### 🤖 Orquestador IA — LangChain
**Elección:** LangChain  
**Alternativas descartadas:** LlamaIndex, llamadas directas a la API de Gemini

**¿Por qué LangChain?**
- **Agentes con herramientas es nuestro core:** El sistema no solo genera texto — llama a funciones de Django (`check_product`, `create_order`, `get_bank_data`, `process_receipt`). LangChain fue diseñado exactamente para esto con su `AgentExecutor` y el protocolo `Tool`.
- **Memoria persistente con backend custom:** `ConversationBufferWindowMemory` permite enchufar un backend Django (`DjangoChatMessageHistory`) para persistir el historial en PostgreSQL, no en RAM. Esto es crítico para que la conversación sobreviva reinicios de workers.
- **LlamaIndex descartado:** Es superior para RAG (indexación y búsqueda de documentos), pero débil en agentes con herramientas. Usaríamos ChromaDB directamente para el RAG de personalidad y LangChain para el agente.
- **Llamadas directas descartadas:** Sin framework, habría que reimplementar manualmente: manejo de historial, retry logic, tool calling, parsing de respuestas estructuradas, y streaming. Es reinventar la rueda con riesgo de bugs en producción.

---

### 🧠 LLM — Gemini 2.5 Flash + Pro
**Elección:** Gemini 2.5 Flash (conversación) + Gemini 2.5 Pro (OCR/Vision)  
**Alternativas descartadas:** GPT-4o (OpenAI), Claude 3.5 Sonnet (Anthropic)

> **Nota:** Gemini 1.5 ya no existe como modelo activo. La familia actual es **Gemini 2.5**, disponible en GA desde mediados de 2025.

**Modelos concretos a usar:**
- `gemini-2.5-flash` → conversaciones del agente (alta velocidad, bajo costo, pensamiento integrado)
- `gemini-2.5-pro` → OCR de comprobantes (mayor capacidad de razonamiento multimodal)
- `gemini-2.5-flash-lite` → clasificación de intenciones simples (el más barato, para tareas triviales como detectar si el mensaje es un saludo)

**¿Por qué Gemini 2.5?**
- **Thinking nativo:** Gemini 2.5 Flash tiene capacidades de "razonamiento paso a paso" integradas. Esto mejora significativamente la precisión al interpretar pedidos ambiguos ("poneme 2 de lo mismo que la última vez").
- **Multimodal nativo:** Procesa imágenes de comprobantes directamente en el mismo modelo, sin servicios de OCR externos. Soporta texto, imágenes, audio y video en una sola llamada API.
- **Contexto de 1M tokens:** Permite pasar el menú completo del tenant + historial de conversación + instrucciones de personalidad sin riesgo de truncamiento.
- **Costo/performance:** `gemini-2.5-flash` es notablemente más barato que `gpt-4o` para el volumen de mensajes de un SaaS. En 50 tenants activos con 100 conversaciones diarias cada uno, la diferencia es de cientos de dólares mensuales.
- **Context Caching:** Feature de Gemini 2.5 que permite cachear el contexto del sistema (menú del tenant, instrucciones de personalidad) para no reprocesarlo en cada mensaje — reducción directa de costo y latencia.
- **Google AI Studio gratuito para desarrollo:** Cuota gratuita generosa para iterar sin costo durante las fases 1 y 2.
- **GPT-4o descartado:** Mayor costo por token, sin ventaja técnica diferencial para este caso de uso específico.
- **Claude descartado:** Excelente modelo, pero sin ventaja de costo/velocidad sobre Gemini 2.5 Flash para conversaciones de alta frecuencia.

---

### 📦 Vector Store — Qdrant (self-hosted en VPS)
**Elección:** ChromaDB en desarrollo local → **Qdrant auto-hospedado** en producción  
**Alternativas descartadas:** Pinecone (pago), Weaviate (pesado)

**¿Por qué Qdrant en VPS?**
- **100% gratuito y open source:** Licencia Apache 2.0. Sin límites de vectores, sin costo mensual, corre como contenedor Docker en el mismo VPS del proyecto.
- **Escrito en Rust:** Es el más eficiente en uso de RAM y CPU entre los self-hosted. En un VPS de 4GB RAM puede manejar cómodamente millones de vectores (más que suficiente para cientos de tenants).
- **Docker en un comando:**
  ```bash
  docker run -p 6333:6333 -v $(pwd)/qdrant_storage:/qdrant/storage qdrant/qdrant
  ```
- **Filtrado por metadata:** Soporta filtros por `tenant_id` nativamente en la query de vectores, lo que garantiza aislamiento entre tenants sin lógica adicional:
  ```python
  client.search(
      collection_name="personalities",
      query_vector=embedding,
      query_filter=Filter(must=[FieldCondition(key="tenant_id", match=MatchValue(value=tenant.id))]),
      limit=3
  )
  ```
- **Integrado con LangChain:** `langchain_qdrant.QdrantVectorStore` — misma interfaz que cualquier otro vector store.
- **Pinecone descartado:** Es un servicio pago ($70+/mes en producción). No tiene sentido pagarlo cuando Qdrant hace lo mismo gratis en el propio VPS.
- **Weaviate descartado:** Más pesado en recursos, requiere más RAM y configuración. Qdrant es más simple y eficiente para este caso de uso.
- **ChromaDB en producción descartado:** No está diseñado para alta concurrencia ni para multi-tenancy con filtrado por metadata a escala.

---

### ⚙️ Task Queue — Celery + Redis
**Elección:** Celery + Redis  
**Alternativas descartadas:** Django Q, RQ (Redis Queue)

**¿Por qué Celery?**
- **Retry logic nativo con backoff:** `@task(max_retries=3, default_retry_delay=5)` — esencial para manejar fallos transitorios de la API de Gemini o WhatsApp sin perder mensajes.
- **Madurez y ecosistema:** Celery tiene 10+ años en producción con Django. La combinación Celery + Redis es el estándar de la industria y hay documentación exhaustiva para cada caso de uso.
- **Concurrencia configurable:** Podemos escalar workers horizontalmente sin cambiar código. Cuando el volumen crece, se agrega un worker más al cluster.
- **Flower:** Panel de monitoreo de tareas en tiempo real, esencial para debuggear problemas de webhooks en producción.
- **Django Q descartado:** Menos maduro, menor adopción, y tiene limitaciones en el manejo de tareas con prioridades o routing.
- **RQ descartado:** Más simple que Celery, lo que es bueno, pero carece de retry logic avanzado y scheduling de tareas periódicas (necesitamos `celery beat` para tareas como alertas de pedidos sin confirmar).

---

### 🗃️ Almacenamiento de Archivos — Alcance Real y Decisión

**Aclaración importante sobre el scope:**

> ❓ *"¿Para qué necesito storage si las imágenes del menú se envían como mensaje de WhatsApp?"*

Tenés razón en que **el menú en PDF o texto se envía directamente por WhatsApp** como mensaje automático. Pero el sistema necesita almacenamiento para **3 casos específicos** que no pasan por WhatsApp:

| Caso | Quién lo guarda | Por qué no alcanza con WA |
|---|---|---|
| **Comprobante de pago** (imagen que manda el cliente) | El sistema lo descarga de la URL temporal de Meta y lo guarda | La URL de WA expira en ~24hs. Necesitamos la imagen para mostrársela al dueño en el panel y para auditoría del pedido. |
| **Fotos de productos** (subidas por el dueño en el panel Django) | Django las guarda en disco/storage | Son para mostrar en el panel admin y opcionalmente en mensajes futuros. |
| **Historial de conversaciones CSV/TXT** (subido para RAG) | Django los procesa y guarda | Archivos de texto subidos por el dueño para personalizar el tono del agente. |

**¿Necesitamos un servicio de storage externo (R2, S3)?**

Para la **Fase 1 y 2:** **No.** Con `MEDIA_ROOT` de Django en el propio VPS es suficiente. El volumen de archivos es pequeño y no justifica la complejidad adicional.

Para **Fase 3+ (producción real):** Sí conviene externalizar para no llenar el disco del VPS y tener backups automáticos.

**Elección cuando se necesite:** `Cloudflare R2`
- Sin costo de egress (a diferencia de AWS S3 que cobra ~$0.09/GB de salida)
- API compatible con `boto3` (mismo código, distinto endpoint)
- Tier gratuito: 10GB + 1M operaciones/mes — suficiente para los primeros meses

**Conclusión:** En el MVP, usá `FileField` de Django con almacenamiento local. Migrá a R2 cuando el volumen de comprobantes lo justifique (Fase 4).

---

*Plan generado para equipo de desarrollo. Revisión recomendada antes de sprint planning.*
