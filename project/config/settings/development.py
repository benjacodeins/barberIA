from config.settings.base import *

DEBUG = True

# Development specific settings
# Email backend for testing
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# Forzar a Celery a ejecutar las tareas de manera síncrona en desarrollo.
# Desactivado para usar Redis real!
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TASK_EAGER_PROPAGATES = False

# Permitir orígenes de ngrok para evitar errores de CSRF
CSRF_TRUSTED_ORIGINS = [
    
    'https://*.ngrok-free.dev',
    'https://*.ngrok-free.app',
    'https://*.ngrok.io',
    'http://localhost:8000',
    'http://127.0.0.1:8000',
]
