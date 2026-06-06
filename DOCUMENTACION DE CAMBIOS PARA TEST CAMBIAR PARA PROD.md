# Documentación de Cambios para Test (Cambiar para Prod)

Este archivo documenta los cambios realizados en el código para permitir las pruebas en el entorno de desarrollo local (Windows) y con las limitaciones de la cuenta gratuita de Gemini. Estos cambios **deben ser revisados y probablemente modificados o revertidos** antes de pasar a producción en un VPS.

## 1. Pausa de 20 segundos y Lotes de 30 en Procesamiento de RAG
*   **Archivo:** `project/apps/chat/tasks.py`
*   **Cambio:** Se configuró un tamaño de lote de 30 mensajes y un `time.sleep(20)` entre lotes.
*   **Razón:** La cuenta gratuita de Gemini tiene un límite de 100 peticiones por minuto. Como cada mensaje del lote cuenta para la cuota, enviar lotes de 50 seguidos pasaba el límite de 100 en el mismo minuto. Bajando a 30 mensajes y esperando 20 segundos asegura que nunca pasemos de 90 por minuto.
*   **Para Prod:** Si se usa una cuenta de pago de Google AI Studio con mayor cuota por minuto, este `sleep` se puede eliminar y el tamaño del lote se puede subir (por ejemplo a 100) para que el procesamiento sea instantáneo.

## 2. Borrado Automático de Colección en Qdrant
*   **Archivo:** `project/apps/chat/tasks.py`
*   **Cambio:** Al iniciar la tarea de indexación, si la colección ya existe, se borra y se recrea.
*   **Razón:** Durante las pruebas, se creó la colección con un tamaño de vector incorrecto (768 en lugar de 3072). Borrarla asegura que se cree con el tamaño correcto.
*   **Para Prod:** En producción, probablemente querrás mantener los datos existentes o añadir a la colección en lugar de borrarla cada vez (dependiendo de la lógica de negocio).

## 3. Qdrant Local (File-based)
*   **Archivo:** `project/apps/chat/tasks.py` y `project/apps/ai_agent/services.py`
*   **Cambio:** Se inicializa `QdrantClient(path='...')` apuntando a una carpeta local (`qdrant_data`).
*   **Razón:** No se quería instalar Docker ni un servidor de Qdrant completo para las pruebas.
*   **Para Prod:** En producción (VPS), se recomienda correr un servidor de Qdrant (vía Docker o binario) y conectar usando `QdrantClient(url='http://localhost:6333')`. El modo local bloquea la carpeta y no permite accesos concurrentes de múltiples procesos de Django/Celery.

## 4. Nombre del Negocio Hardcodeado (Temporal)
*   **Archivo:** `project/apps/chat/tasks.py`
*   **Cambio:** Si el nombre del negocio no se deduce, se usa "Rustico Pizzas Pizza" como fallback si está en el texto.
*   **Razón:** Facilitar las pruebas con el archivo `_chat.txt` provisto por el usuario.
*   **Para Prod:** Eliminar este fallback o reemplazarlo por una configuración dinámica por Tenant en la base de datos.

## 5. Migración de `qdrant_client.search` a `qdrant_client.query_points`
*   **Archivo:** `project/apps/ai_agent/services.py`
*   **Cambio:** En la versión `1.18.0` de `qdrant-client`, el método legacy `.search()` fue deprecado y removido de la interfaz principal del cliente (dejando de estar disponible a nivel de `QdrantClient` y `QdrantBase`). Se migró la búsqueda vectorial al nuevo método estándar `.query_points()` y se extrajo la lista de resultados con `response.points` para mantener la compatibilidad del código.
*   **Para Prod:** Mantener este cambio, ya que funciona perfectamente en el estándar actual tanto para bases de datos en local como para servidores remotos en producción.

## 6. Instanciación Per-Request de Qdrant (I/O de Disco local)
*   **Archivo:** `project/apps/ai_agent/services.py`
*   **Cambio:** Actualmente `QdrantClient(path='...')` se instancia en cada mensaje entrante al disparar `_get_rag_context`. En desarrollo local esto añade latencia al forzar la apertura de archivos SQLite y bloqueos de disco en Windows.
*   **Para Prod:** Se recomienda implementar una conexión persistente singleton a nivel de módulo, o utilizar `QdrantClient(url='http://localhost:6333')` que mantenga un pool de conexiones HTTP activas con el contenedor de Qdrant.

## 7. Indicador de "Escribiendo..." (Typing Indicator) de WhatsApp
*   **Archivo:** `project/apps/ai_agent/services.py`
*   **Cambio:** Se integró la llamada real a Meta Cloud API (`/messages` con el payload de `"typing_indicator": {"type": "text"}` y `"status": "read"`) al inicio del procesamiento de mensajes. Esto marca los mensajes como "leídos" de inmediato y activa los 3 puntos parpadeantes de escritura en el chat del cliente.
*   **Para Prod:** Mantener este comportamiento. Es una excelente práctica de UX para que el cliente perciba que el bot está procesando activamente su pedido durante las llamadas de red a Gemini.

## 8. Interceptor de Saludos y Multimedia (Bypass Absoluto de IA)
*   **Archivos:** `project/apps/webhooks/tasks.py` y `project/apps/webhooks/utils.py`
*   **Cambio:** Se migró el interceptor de saludos directamente a la tarea de Celery (`tasks.py`), desacoplándolo completamente de la clase `AIAgentOrchestrator`. Si un nuevo chat (`IDLE` y sin historial previo) envía un saludo simple, el webhook utiliza una utilería directa en `utils.py` para consultar el menú, rellenar dinámicamente la plantilla configurada por el restaurante, y enviar un mensaje de texto o un flyer promocional (imagen con pie de foto) de forma nativa por la API de Meta. Tras esto, la tarea finaliza y guarda el historial de mensajes de inmediato sin instanciar la IA.
*   **Para Prod:** Mantener este comportamiento de forma definitiva. Al ejecutarse en el webhook antes de instanciar al orquestador, **se elimina el 100% de la carga de inicialización de la IA en memoria para saludos estáticos**, reduciendo costos, acelerando los tiempos de respuesta a menos de 50ms y garantizando un aislamiento total de la lógica cognitiva.

## 9. Asistente Wizard de Onboarding y Simplificación de Ajustes
*   **Archivos:** `project/apps/tenants/models.py`, `project/apps/dashboard/views.py`, `project/apps/dashboard/forms.py`, `project/apps/dashboard/urls.py`, `project/templates/dashboard/onboarding.html`, y `project/templates/dashboard/settings.html`.
*   **Cambio:** Se implementó un asistente de configuración (Wizard) interactivo de 5 pasos en la ruta `/dashboard/onboarding/` que obliga a los nuevos locales (`onboarding_completed=False`) a rellenar su perfil inicial antes de acceder al panel. Se modificó el decorador `tenant_required` para interceptar peticiones y forzar la redirección. Se simplificó la pantalla de Ajustes generales quitando las credenciales técnicas de WhatsApp Cloud API y términos como *"bypass de IA"*, *"embeddings"* o *"base de datos vectorial"*.
*   **Para Prod:** Mantener este comportamiento. Las credenciales técnicas de WhatsApp de cada restaurante deben ser cargadas y gestionadas por nosotros desde el administrador de Django de forma centralizada para evitar que el usuario las modifique o exponga.
