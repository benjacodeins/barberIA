import json
import logging
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.conf import settings
from .tasks import process_whatsapp_webhook

logger = logging.getLogger(__name__)

@csrf_exempt
def whatsapp_webhook(request):
    """
    Webhook principal de WhatsApp Cloud API.
    GET: Validación del webhook por Meta (challenge).
    POST: Recepción de eventos y mensajes en tiempo real.
    """
    if request.method == 'GET':
        mode = request.GET.get('hub.mode')
        token = request.GET.get('hub.verify_token')
        challenge = request.GET.get('hub.challenge')

        if mode == 'subscribe' and token == settings.WHATSAPP_VERIFY_TOKEN:
            logger.info("Webhook de WhatsApp verificado exitosamente.")
            return HttpResponse(challenge, content_type='text/plain', status=200)
        else:
            logger.warning("Fallo en la verificación del Webhook de WhatsApp. Token inválido.")
            return HttpResponse("Forbidden", status=403)

    elif request.method == 'POST':
        try:
            payload = json.loads(request.body.decode('utf-8'))
            print("📥 [WEBHOOK] Evento POST recibido de Meta Cloud API.")
            logger.info(f"Evento de webhook recibido: {json.dumps(payload, indent=2)}")

            # Encolar el procesamiento de manera asíncrona usando Celery
            # Esto evita que excedamos el tiempo límite de 5 segundos de Meta.
            base_url = request.build_absolute_uri('/')
            process_whatsapp_webhook.delay(payload, base_url=base_url)

            return HttpResponse("EVENT_RECEIVED", status=200)
        except json.JSONDecodeError:
            print("❌ [WEBHOOK ERROR] No se pudo decodificar el cuerpo JSON.")
            logger.error("Error al decodificar el cuerpo JSON del Webhook.")
            return HttpResponse("Invalid JSON", status=400)
        except Exception as e:
            print(f"❌ [WEBHOOK ERROR] Inesperado: {str(e)}")
            logger.error(f"Error inesperado en Webhook POST: {str(e)}")
            return HttpResponse("Internal Error", status=200) # Siempre respondemos 200 a Meta para evitar retries infinitos

    return HttpResponse("Method Not Allowed", status=405)
