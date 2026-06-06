# 🚀 Documentación de Fase 4: Refinamiento & Escalamiento

En este archivo se documentarán todos los cambios, decisiones y avances realizados durante la Fase 4 del proyecto.

## Objetivos de la Fase 4
1. **Modo "Fuera de Horario":** Respuesta automática educada cuando el cliente escribe fuera de los horarios del negocio.
2. **Dashboard de Métricas:** Panel visual para los dueños con pedidos por día, conversión y tiempos.
3. **Alertas al Dueño:** Notificación si un pedido queda sin confirmar por más de X minutos.
4. **Rate Limiting:** Evitar abusos de usuarios que manden demasiados mensajes seguidos.

---

## 📝 Registro de Cambios

### [2026-05-18] Implementación de Modo "Fuera de Horario"
- Creado este archivo de documentación.
- Agregado el método `is_within_business_hours()` al modelo `Tenant` en `project/apps/tenants/models.py`. Soporta horarios que pasan de la medianoche.
- Agregada la verificación de horarios en `process_message` de `project/apps/ai_agent/services.py`. Si el local está cerrado, responde con los horarios y no llama a Gemini (ahorrando tokens).

### [2026-05-18] Implementación de Dashboard de Métricas
- Actualizada la vista `dashboard_overview` en `project/apps/dashboard/views.py` para calcular la tasa de conversión (sesiones con pedidos vs total sesiones), ticket promedio y agrupar pedidos por día para los últimos 7 días.
- Modificado el template `overview.html` para incluir 2 nuevas tarjetas (Conversión y Ticket Promedio) y un gráfico de barras usando **Chart.js** para visualizar la tendencia de pedidos.

### [2026-05-18] Implementación de Alertas al Dueño
- Creada la tarea `alert_pending_orders` en `project/apps/orders/tasks.py`. Esta tarea busca sesiones en estado `AWAITING_OWNER_CONFIRMATION` que lleven más de 15 minutos sin actualizarse y re-envía los botones de confirmación al dueño como recordatorio.
- *Nota:* Para que esta tarea se ejecute periódicamente, se debe configurar Celery Beat con un cronograma (ej: cada 5 minutos).

### [2026-05-18] Implementación de Rate Limiting
- Agregada lógica de control de flujo en `process_whatsapp_webhook` en `project/apps/webhooks/tasks.py` usando el sistema de cache de Django.
- Se limita a un máximo de 5 mensajes por minuto por cliente. Al superar el límite, se ignora el mensaje y se envía una advertencia al cliente (solo la primera vez).

### [2026-05-19] Implementación de Asistente de Onboarding y Simplificación de Ajustes
- **Onboarding Completo:** Añadido el campo `onboarding_completed` (Boolean, default `False`) en el modelo `Tenant` en `project/apps/tenants/models.py`.
- **Redirección de Seguridad:** Modificado el decorador `@tenant_required` en `project/apps/dashboard/views.py` para obligar a todos los negocios con onboarding pendiente a completar el asistente antes de poder visualizar el panel de pedidos o el menú comercial.
- **Backend del Asistente:** Creada la vista `onboarding_wizard` en `project/apps/dashboard/views.py` que procesa la identidad básica del local, CBU/alias de cobro, horarios por día de la semana, catálogo y productos iniciales, y setea la personalidad base del bot en la base de datos.
- **Frontend Interactiva:** Diseñada la interfaz premium en `project/templates/dashboard/onboarding.html` usando efectos glassmorphic oscuros, barra de progreso secuencial y validación por JavaScript paso a paso.
- **Ajustes de Cliente Simplificados:** Removidos los campos de credenciales de Meta Developer de la vista del cliente en `forms.py` y `settings.html`. Se limpió toda jerga técnica (*"embeddings"*, *"RAG"*, *"bypass de IA"*) para entregar un panel intuitivo para el dueño del restaurante.

### [2026-05-20] Migración a WebSockets (ASGI + Django Channels + Redis) para Alta Escalabilidad
- **Reemplazo de Polling:** Se eliminó por completo el sistema de Short Polling en el frontend para evitar peticiones redundantes.
- **Configuración de ASGI:** Se modificaron `config/asgi.py` y `config/settings/base.py` para registrar Daphne y Channels, utilizando el servidor Redis existente como Channel Layer (`CHANNEL_LAYERS`).
- **Controlador y Enrutamiento:** Creados `consumers.py` y `routing.py` en `apps/chat/` para gestionar conexiones WebSocket asíncronas para cada sesión de chat activa.
- **Centralización en el Modelo:** Modificada la función `.save()` del modelo `ChatSession` para transmitir notificaciones automáticamente a los hilos de WebSocket correspondientes en cada actualización (mensajes nuevos de WhatsApp, respuestas de IA, takeover toggles de CRM, cambios de estado).
- **Guía de Despliegue:** Creado el archivo `INSTRUCCIONES_SERVIDOR.md` con las especificaciones técnicas para configurar Nginx, Daphne, Redis y límites de descriptores del sistema operativo para producción de alta concurrencia (800+ usuarios).

