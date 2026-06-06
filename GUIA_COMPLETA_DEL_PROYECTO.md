# 🗺️ GUÍA COMPLETA DEL PROYECTO — SaaS Gastronómico con IA + WhatsApp

> **Propósito de este archivo:** Entender para qué sirve **cada carpeta y cada archivo** del proyecto, y saber exactamente dónde tocar cuando necesites configurar el agente de IA, el webhook de WhatsApp, el panel, o cualquier otra cosa.

---

## 📁 ESTRUCTURA RAÍZ: `agentes-ia/`

```
agentes-ia/
├── .env                          ← Variables de entorno RAÍZ (NO la usa Django directamente)
├── .gitignore                    ← Archivos ignorados por Git
├── ngrok.exe                     ← Ejecutable de Ngrok (túnel para exponer localhost a internet)
├── requirements.txt              ← Dependencias Python del proyecto
├── _chat.txt                     ← Archivo de conversación de WhatsApp de prueba (para RAG)
├── skills-lock.json              ← Archivo interno del agente Antigravity (ignorar)
├── plan_saas_gastro_whatsapp.md  ← Plan original de arquitectura del SaaS
├── roadmap_status.md             ← Estado actual de las fases de desarrollo
├── DOCUMENTACION DE CAMBIOS PARA TEST CAMBIAR PARA PROD.md  ← Cambios temporales para TEST
├── GUIA_COMPLETA_DEL_PROYECTO.md ← ¡Este archivo!
├── venv/                         ← Entorno virtual de Python (NO editar nunca)
└── project/                      ← 🔴 CARPETA PRINCIPAL DEL PROYECTO DJANGO
```

### Archivos raíz importantes:

| Archivo | Para qué sirve | ¿Lo edito? |
|---|---|---|
| `.env` | Guarda `GEMINI_API_KEY` y `WHATSAPP_VERIFY_TOKEN`. **OJO:** Django NO lee este archivo, lee el que está en `project/.env` | Solo si quieres un backup |
| requirements.txt | Lista de paquetes Python a instalar. Incluye `channels` y `channels-redis` para soportar WebSockets. | Cuando agregas nueva librería |
| `ngrok.exe` | Se ejecuta con `.\ngrok.exe http 8000` para crear el túnel HTTPS que Meta necesita para el webhook | Cada vez que reinicies pruebas |
| `_chat.txt` | Conversación real de WhatsApp exportada para testear el RAG (indexación de ejemplos) | Es la muestra de prueba |

---

## 📁 `project/` — El Corazón del Proyecto Django

```
project/
├── .env                  ← 🔴 EL ARCHIVO .ENV QUE DJANGO SÍ LEE
├── manage.py             ← Comando principal de Django (runserver, migrate, etc.)
├── db.sqlite3            ← Base de datos local (solo para desarrollo)
├── simulate_message.py   ← Script para simular mensajes de WhatsApp sin usar Meta
├── qdrant_data/          ← Base de datos vectorial local (archivos de Qdrant)
├── static/               ← CSS, JS, imágenes propias del proyecto
├── templates/            ← Plantillas HTML de toda la aplicación
├── tests/                ← Carpeta de pruebas (actualmente vacía o básica)
├── apps/                 ← 🔴 TODAS LAS APLICACIONES DJANGO
└── config/               ← 🔴 CONFIGURACIÓN CENTRAL DE DJANGO Y CELERY
```

---

## 🔴 `project/.env` — Archivo de Variables de Entorno (EL IMPORTANTE)

> **Este es el único `.env` que Django lee.** El de la raíz (`agentes-ia/.env`) es solo referencia.

```env
GEMINI_API_KEY=tu_clave_aqui
WHATSAPP_VERIFY_TOKEN=tu_token_aqui
```

### Variables que puedes agregar aquí para Producción:

```env
# === OBLIGATORIAS ===
GEMINI_API_KEY=AIzaSy...          # Tu clave de Google AI Studio
WHATSAPP_VERIFY_TOKEN=mi_token    # Token inventado por vos, debe coincidir con el que pusiste en Meta

# === OPCIONALES (tienen defaults en base.py) ===
SECRET_KEY=django-insecure-...    # Clave secreta de Django (CAMBIAR en prod!)
DEBUG=True                        # Cambiar a False en producción
ALLOWED_HOSTS=*.tu-dominio.com   # Hosts permitidos

# === BASE DE DATOS (por defecto usa SQLite) ===
DATABASE_URL=postgres://user:pass@localhost:5432/gastro_db   # Para PostgreSQL en prod

# === CELERY + REDIS ===
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/0
```

---

## 📁 `project/config/` — Configuración Central

```
config/
├── __init__.py     ← Le dice a Python que es un paquete; también importa Celery
├── celery.py       ← Configuración de Celery (colas de tareas asíncronas)
├── urls.py         ← Rutas URL raíz del proyecto
├── asgi.py         ← Entrada ASGI para WebSockets y peticiones asíncronas (principal en producción)
├── wsgi.py         ← Entrada WSGI tradicional (síncrona, no soporta WebSockets)
└── settings/
    ├── __init__.py        ← Importa el archivo correcto según el entorno
    ├── base.py            ← ⚙️ Configuración base (compartida entre dev y prod, incluye Daphne y Channels)
    ├── development.py     ← ⚙️ Config específica de DESARROLLO (ngrok, DEBUG=True)
    └── production.py      ← ⚙️ Config de PRODUCCIÓN (cambiar para VPS)
```

### `config/settings/base.py` — ¿Qué configura?

- Todas las apps instaladas (`INSTALLED_APPS`, con `daphne` y `channels` al inicio)
- Base de datos (`DATABASES` → por defecto SQLite, lee `DATABASE_URL` del `.env`)
- Celery (`CELERY_BROKER_URL` → Redis)
- Capas de Canales (`CHANNEL_LAYERS` → Redis, para intercomunicar WebSockets en tiempo real)
- Variables de IA: `GEMINI_API_KEY`
- Variable de WhatsApp: `WHATSAPP_VERIFY_TOKEN`
- Zona horaria: `America/Argentina/Buenos_Aires`
- Idioma: `es-ar`
- Autenticación: redirige a `dashboard:login`

### `config/settings/development.py` — ¿Qué agrega?

- `CSRF_TRUSTED_ORIGINS` con los dominios de ngrok (para que no falle el CSRF con el túnel)
- `DEBUG = True`
- Email en consola (no envía mails reales)

### `config/celery.py` — ¿Para qué sirve?

Configura **Celery**, el sistema que ejecuta tareas en segundo plano (como procesar mensajes de WhatsApp sin bloquear el servidor). Usa Redis como broker.

**Comando para ejecutar el worker:**
```
celery -A config worker -l info -P solo
```
*(El `-P solo` es necesario en Windows)*

### `config/urls.py` — Rutas URL raíz

Registra:
- `/admin/` → Panel de administración de Django
- `/dashboard/` → Panel de control del dueño del negocio
- `/webhook/` → Endpoint que recibe los mensajes de WhatsApp (Meta lo llama aquí)

---

## 📁 `project/apps/` — Las Aplicaciones Django

Cada subcarpeta es una **"app" de Django**, separada por responsabilidad.

```
apps/
├── tenants/      ← Gestión de Negocios (Multi-tenant)
├── catalog/      ← Catálogo de productos (menú)
├── orders/       ← Pedidos de clientes
├── chat/         ← Sesiones de chat y muestras de conversación (RAG)
├── ai_agent/     ← 🤖 CEREBRO DE LA IA (Gemini + Tools)
├── webhooks/     ← Recepción de mensajes de WhatsApp (Meta Cloud API)
└── dashboard/    ← Panel de control web del dueño del negocio
```

---

## 🏢 `apps/tenants/` — Multi-Tenant (Los Negocios)

**¿Para qué sirve?** Define qué es un "negocio" (Tenant) en el sistema. Un Tenant es una pizzería, un restaurant, etc. Todo el sistema está aislado por Tenant.

```
tenants/
├── models.py     ← Modelos de datos
├── admin.py      ← Cómo se muestra en /admin/
├── apps.py       ← Registro de la app en Django
├── management/   ← Comandos personalizados de manage.py
└── migrations/   ← Historial de cambios en la base de datos
```

### `tenants/models.py` — Los 3 modelos:

| Modelo | Para qué sirve |
|---|---|
| `Tenant` | Representa un negocio. Guarda: nombre, WhatsApp Phone Number ID, token de Meta, CBU/alias bancario, horarios, **prompt de personalidad del agente de IA** |
| `TenantAwareModel` | Clase base que todos los modelos heredan. Garantiza que cada dato esté aislado por negocio |
| `User` | Usuario del panel (dueño, empleado). Vinculado a un Tenant |

> [!IMPORTANT]
> **Para configurar el agente de IA:** El campo `ai_personality_context` del modelo `Tenant` es el **System Prompt** que recibe Gemini. Se configura desde el panel en `/dashboard/settings/`.

---

## 🍕 `apps/catalog/` — El Menú

**¿Para qué sirve?** Gestiona las categorías y productos del menú del restaurante.

```
catalog/
├── models.py     ← Modelos Category y Product
├── admin.py      ← Panel /admin/ para gestión
├── apps.py
└── migrations/
```

### `catalog/models.py` — Los modelos:

| Modelo | Campos clave |
|---|---|
| `Category` | Nombre de la categoría (Pizzas, Bebidas, etc.) |
| `Product` | Nombre, precio, descripción, imagen, categoría, `keywords` (palabras clave para búsqueda), `is_available` |

> [!TIP]
> **El campo `keywords` del Producto es clave para el agente.** Cuando Gemini usa la herramienta `buscar_productos`, busca en el nombre, descripción **y en las keywords**. Si un producto no aparece en el chat, agregar keywords ayuda.

---

## 📦 `apps/orders/` — Los Pedidos

**¿Para qué sirve?** Registra cada pedido hecho por un cliente via WhatsApp.

```
orders/
├── models.py     ← Modelo Order y PaymentStatus
├── admin.py
├── tasks.py      ← Tarea Celery para procesar OCR de comprobantes de pago
├── apps.py
└── migrations/
```

### `orders/models.py` — El modelo `Order`:

Guarda: teléfono del cliente, nombre, ítems del carrito (JSON), total, método de pago (`cash`/`transfer`), estado del pago (`pending`/`paid`/`rejected`), tipo de entrega, dirección, URL del comprobante, datos extraídos por OCR.

### `orders/tasks.py` — Tarea `process_ocr_receipt`:

Tarea asíncrona de Celery que procesa el comprobante de pago con Gemini Vision cuando el cliente envía la foto de la transferencia.

---

## 💬 `apps/chat/` — Sesiones de Chat y RAG

**¿Para qué sirve?** Dos cosas importantes:
1. **Mantiene el estado** de cada conversación de WhatsApp (qué eligió el cliente, en qué paso está)
2. **Maneja el RAG**: las muestras de conversación que el dueño sube para entrenar el tono del agente

```
chat/
├── models.py     ← ChatSession (con trigger en `.save()` que empuja eventos WebSockets), ChatState, ConversationSample
├── consumers.py  ← 🔌 Controlador asíncrono para las conexiones WebSocket (ChatConsumer)
├── routing.py    ← 🛣️ Enrutador de WebSockets (`ws/chat/<session_id>/`)
├── tasks.py      ← 🔴 TAREA RAG: indexa las muestras en Qdrant con embeddings de Gemini
├── admin.py
├── apps.py
└── migrations/
```

### `chat/models.py` — Los modelos:

| Modelo | Para qué sirve |
|---|---|
| `ChatSession` | Una conversación activa. Guarda: teléfono del cliente, **estado actual** (IDLE/BROWSING/ORDERING/etc.), **carrito** (JSON en el campo `context`), **historial** de mensajes |
| `ChatState` | Enum de estados posibles de la conversación |
| `ConversationSample` | Una muestra de chat subida por el dueño. Se convierte en vectores para el RAG |

### `chat/tasks.py` — Tarea `index_conversation_sample` (FASE 3 - RAG)

> [!IMPORTANT]
> **Esta es la tarea más compleja del proyecto.** Se dispara cuando el dueño sube un archivo `.txt` de conversación de WhatsApp.

**¿Qué hace paso a paso?**
1. Parsea el texto de WhatsApp (formato `[dd/mm/yy, hh:mm] Nombre: Mensaje`)
2. Detecta el nombre del negocio para separar mensajes del dueño vs. del cliente
3. Genera **pares** (pregunta del cliente → respuesta del negocio)
4. Llama a la API de Gemini (`gemini-embedding-001`) para generar vectores de cada par
5. Guarda los vectores en **Qdrant** (base de datos vectorial local en `project/qdrant_data/`)

**Configuraciones para TEST vs PROD (ver DOCUMENTACION DE CAMBIOS...):**
- `batch_size = 30` y `time.sleep(20)` → para no superar el límite de Gemini Free Tier
- Qdrant en modo local (`path=...`) → para no necesitar Docker
- En Prod: subir el batch a 100, eliminar el sleep, y conectar Qdrant por URL

---

## 🤖 `apps/ai_agent/` — El Cerebro de la IA

**¿Para qué sirve?** Esta es la aplicación más importante. Contiene toda la lógica del agente conversacional.

```
ai_agent/
├── services.py   ← 🔴 TODA LA LÓGICA DEL AGENTE (Gemini + Tools + RAG)
├── models.py     ← Vacío (por ahora sin modelos propios)
└── apps.py
```

### `ai_agent/services.py` — La clase `AIAgentOrchestrator`

> [!IMPORTANT]
> **Si querés configurar o modificar el comportamiento del agente de IA, este es el archivo principal.**

**¿Qué hace?**

| Método | Para qué sirve |
|---|---|
| `__init__` | Inicializa el cliente de Gemini usando `GEMINI_API_KEY` del settings |
| `process_message` | **Punto de entrada principal.** Recibe el mensaje del cliente y decide qué hacer |
| `_call_gemini_agent` | Llama a la API real de Gemini con el prompt del sistema, el historial, y las herramientas disponibles |
| `_call_mock_agent` | Fallback sin API: lógica de palabras clave en español para cuando no hay clave de Gemini |
| `_get_rag_context` | Busca en Qdrant las 3 conversaciones más similares para inyectarlas en el prompt |
| `_get_catalog_summary` | Construye el texto del menú para inyectar en el prompt de Gemini |
| `_send_whatsapp_response` | Envía la respuesta de vuelta al cliente por WhatsApp Cloud API |
| `send_owner_payment_confirmation` | Envía botones interactivos al dueño para aprobar/rechazar comprobantes |

**Herramientas (Tools) que Gemini puede invocar:**

| Tool | Qué hace |
|---|---|
| `buscar_productos(query)` | Busca en el catálogo por nombre, descripción y keywords |
| `agregar_al_carrito(producto_id, cantidad)` | Agrega un producto al carrito de la sesión |
| `ver_carrito()` | Devuelve el contenido actual del carrito |
| `vaciar_carrito()` | Vacía el carrito y vuelve al estado BROWSING |
| `establecer_forma_pago(metodo)` | Registra si el cliente paga con 'cash' o 'transfer' |
| `confirmar_pedido(nombre, tipo_entrega, direccion)` | Crea el pedido en la BD y da instrucciones de pago |

**¿Dónde está el System Prompt del agente?**
En el método `_call_gemini_agent`, la variable `system_instruction`. Este prompt inyecta:
1. El `ai_personality_context` del Tenant (personalidad del negocio)
2. El contexto RAG (ejemplos de conversación similares)
3. El nombre del negocio y CBU
4. El estado actual del chat y el carrito
5. El menú completo
6. Las instrucciones operativas (cuándo usar cada herramienta)

**¿Qué modelo de IA usa?**
- `gemini-3.1-flash-lite` para conversación y tool calling
- `gemini-embedding-001` para generar vectores del RAG

> [!TIP]
> **Para cambiar la personalidad del agente:** Ir al panel `/dashboard/settings/` y editar el campo "Contexto/Personalidad de la IA" del Tenant. No es necesario tocar código.

---

## 📡 `apps/webhooks/` — Recepción de WhatsApp

**¿Para qué sirve?** Recibe los eventos de WhatsApp Cloud API (mensajes de clientes, respuestas del dueño a botones, etc.)

```
webhooks/
├── views.py      ← Endpoint HTTP /webhook/whatsapp/ (GET: verificación, POST: mensajes)
├── tasks.py      ← 🔴 Tarea Celery que procesa cada mensaje de WhatsApp
├── urls.py       ← Define la URL /webhook/whatsapp/
├── models.py     ← Vacío
└── apps.py
```

### `webhooks/views.py` — El endpoint del webhook

Recibe el POST de Meta, lo encola inmediatamente en Celery y responde `200 OK` en menos de 5 segundos (requisito de Meta).

### `webhooks/tasks.py` — La tarea `process_whatsapp_webhook`

> [!IMPORTANT]
> **Este archivo es el "director de orquesta"** cuando llega un mensaje. Sigue este flujo:

```
Mensaje de WhatsApp
       ↓
1. Identifica a qué Tenant (negocio) pertenece por el phone_number_id
       ↓
2. Intercepta si es una respuesta de botón del DUEÑO (aprobar/rechazar pago)
       ↓
3. Obtiene o crea la sesión de chat del cliente
       ↓
4. Extrae el texto/imagen/documento del mensaje
       ↓
5. Llama a AIAgentOrchestrator.process_message()
```

**¿Cómo sabe a qué negocio va el mensaje?**
Usa el `phone_number_id` que viene en el payload de Meta, y lo busca en `Tenant.whatsapp_phone_number_id`.

> [!WARNING]
> Si recibes el error "Tenant with phone_number_id X not found", significa que el Phone Number ID en tu panel de Meta no coincide con el configurado en `/dashboard/settings/`.

---

## 🖥️ `apps/dashboard/` — Panel de Control Web

**¿Para qué sirve?** La interfaz web que usa el dueño del restaurante para gestionar todo.

```
dashboard/
├── views.py         ← Toda la lógica de las páginas del panel
├── urls.py          ← Rutas del panel (/dashboard/...)
├── forms.py         ← Formularios Django (productos, categorías, settings, upload RAG)
├── models.py        ← Vacío
├── templatetags/    ← Tags personalizados de templates
└── apps.py
```

### Páginas disponibles en el dashboard:

| URL | Vista | Qué hace |
|---|---|---|
| `/dashboard/login/` | `login_view` | Login del dueño |
| `/dashboard/` | `dashboard_overview` | Resumen: ventas del día, pedidos pendientes, sesiones recientes |
| `/dashboard/menu/` | `menu_management` | Ver y gestionar el menú (categorías + productos) |
| `/dashboard/settings/` | `business_settings` | ⚙️ **Configurar el negocio y el agente de IA** |
| `/dashboard/orders/` | `order_list` | Lista de pedidos con filtros |
| `/dashboard/orders/<id>/` | `order_detail` | Detalle de un pedido |
| `/dashboard/upload-sample/` | `upload_sample` | Subir archivo .txt de WhatsApp para el RAG |

---

## 🗄️ `project/qdrant_data/` — Base de Datos Vectorial

**¿Para qué sirve?** Almacena los vectores (embeddings) de las conversaciones de ejemplo para el sistema RAG.

> [!WARNING]
> **Esta carpeta es LOCAL y temporal.** En producción, Qdrant debe correr como servidor separado (Docker) para soportar acceso concurrente de múltiples workers de Celery. Ver DOCUMENTACION DE CAMBIOS...

La estructura de colecciones es: `tenant_{id}_rag` (una por negocio).

---

## 🗂️ `project/templates/` — Plantillas HTML

Contiene todos los archivos HTML del panel. Organizados por app:

```
templates/
└── dashboard/
    ├── base.html           ← Plantilla base (navbar, CSS, JS)
    ├── login.html
    ├── overview.html       ← Dashboard principal
    ├── menu.html           ← Gestión del menú
    ├── settings.html       ← Configuración del negocio + upload RAG
    ├── orders.html
    ├── order_detail.html
    ├── product_form.html
    ├── category_form.html
    └── ...
```

---

## 🧪 `project/simulate_message.py` — Simulador de Mensajes

Script de prueba para simular el envío de un mensaje de WhatsApp sin necesidad de usar Meta.

**¿Cómo usarlo?**
```bash
cd project
python simulate_message.py
```
Útil para probar el agente localmente sin ngrok ni Meta.

---

## 🔄 FLUJO COMPLETO DEL SISTEMA

```
[Cliente WhatsApp]
       ↓ Mensaje
[Meta Cloud API]
       ↓ POST a tu ngrok URL
[ngrok → localhost:8000]
       ↓
[webhooks/views.py: whatsapp_webhook()]
       ↓ Encola en Celery
[Redis (broker)]
       ↓ Worker lo toma
[webhooks/tasks.py: process_whatsapp_webhook()]
       ↓ Identifica Tenant
       ↓ Obtiene/crea ChatSession
[ai_agent/services.py: AIAgentOrchestrator]
       ↓ Si hay GEMINI_API_KEY
[Google Gemini API (gemini-3.1-flash-lite)]
       ↓ + RAG de Qdrant (si hay muestras indexadas)
       ↓ Respuesta generada
[WhatsApp Cloud API → Cliente]
```

---

## ⚙️ GUÍA RÁPIDA: ¿Dónde configurar qué?

### Para configurar el AGENTE DE IA:
1. **Personalidad/Tono**: Panel `/dashboard/settings/` → campo "Contexto/Personalidad de la IA"
2. **Clave de Gemini**: `project/.env` → `GEMINI_API_KEY=...`
3. **Modelo de IA usado**: `apps/ai_agent/services.py` → buscar `'gemini-3.1-flash-lite'`
4. **System Prompt completo**: `apps/ai_agent/services.py` → método `_call_gemini_agent()` → variable `system_instruction`
5. **Agregar nuevas herramientas al agente**: `apps/ai_agent/services.py` → agregar método + incluirlo en `tools_list`

### Para configurar WHATSAPP (Meta):
1. **Phone Number ID**: Panel `/dashboard/settings/` → campo "WhatsApp Phone Number ID"
2. **Token de acceso**: Panel `/dashboard/settings/` → campo "Token de Acceso de WhatsApp Cloud API"
3. **Verify Token** (para validar el webhook en Meta): `project/.env` → `WHATSAPP_VERIFY_TOKEN=...`
4. **URL del Webhook en Meta**: `https://TU-NGROK-URL/webhook/whatsapp/`
5. **Número del Dueño** (para recibir botones de confirmación): Panel `/dashboard/settings/` → "WhatsApp del Dueño"

### Para configurar el RAG (entrenamiento de tono):
1. Ir al panel `/dashboard/settings/`
2. Subir un archivo `.txt` exportado de WhatsApp
3. Indicar el nombre exacto del negocio tal como aparece en el chat
4. Celery procesará el archivo y guardará los vectores en `qdrant_data/`
5. El agente usará esos ejemplos automáticamente al responder

### Para configurar DATOS BANCARIOS (CBU para transferencias):
- Panel `/dashboard/settings/` → campos CBU, Alias, Titular

---

## 🚀 COMANDOS PARA LEVANTAR EL PROYECTO (Desarrollo)

```bash
# Terminal 1 — Servidor Django (Iniciará automáticamente en modo ASGI/Daphne)
cd agentes-ia/project
python manage.py runserver

# Terminal 2 — Worker Celery (para tareas asíncronas)
cd agentes-ia/project
celery -A config worker -l info -P solo

# Terminal 3 — Ngrok (túnel para el webhook de Meta)
cd agentes-ia
.\ngrok.exe http 8000
```

El túnel de ngrok te dará una URL pública tipo `https://abc123.ngrok-free.app`. Esta URL va al panel de Meta Developer → Webhook → URL: `https://abc123.ngrok-free.app/webhook/whatsapp/`

---

## 📊 ESTADO ACTUAL DE FASES

| Fase | Estado | Descripción |
|---|---|---|
| **Fase 1** | ✅ Completa | MVP Backend: modelos multi-tenant, panel admin, Celery/Redis |
| **Fase 2** | ✅ Completa | Motor IA + Webhooks: Gemini, validador OCR, botones de Meta, sandbox Argentina |
| **Fase 3** | 🟡 En curso | RAG personalizado: Qdrant + embeddings (la tarea de indexación está lista, el agente ya lo usa) |

---

## ⚠️ COSAS PARA CAMBIAR ANTES DE PRODUCCIÓN

Ver el archivo `DOCUMENTACION DE CAMBIOS PARA TEST CAMBIAR PARA PROD.md` para la lista completa. Resumen:

1. **`apps/chat/tasks.py`**: Eliminar `time.sleep(20)`, subir batch de 30 a 100
2. **`apps/chat/tasks.py`**: No borrar la colección de Qdrant al re-indexar (mantener datos)
3. **`apps/ai_agent/services.py` y `apps/chat/tasks.py`**: Cambiar `QdrantClient(path=...)` a `QdrantClient(url='http://localhost:6333')` para usar servidor Qdrant real
4. **`apps/chat/tasks.py`**: Eliminar el fallback hardcodeado de "Rustico Pizzas Pizza"
5. **`project/.env`**: Cambiar `DEBUG=False`, configurar `SECRET_KEY` real, `DATABASE_URL` de PostgreSQL
6. **`config/settings/production.py`**: Revisar y completar antes de deploy al VPS
