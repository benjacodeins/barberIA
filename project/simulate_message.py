import requests
import json
import sys

# URL del webhook local
url = "http://127.0.0.1:8000/webhooks/whatsapp/"
headers = {"Content-Type": "application/json"}

# Permitir personalizar el mensaje pasando argumentos (ej: python simulate_message.py "quiero una hamburguesa")
message_content = "Hola, quiero ver el menú"
if len(sys.argv) > 1:
    message_content = " ".join(sys.argv[1:])

# Payload simulado de Meta (WhatsApp Cloud API)
payload = {
    "entry": [{
        "id": "8932749823749",
        "changes": [{
            "value": {
                "messaging_product": "whatsapp",
                "metadata": {
                    "display_phone_number": "5491167891234",
                    "phone_number_id": "1161336113722606"
                },
                "contacts": [{
                    "profile": {
                        "name": "Benjamín Agente"
                    },
                    "wa_id": "5491122334455"
                }],
                "messages": [{
                    "from": "5491122334455",  # Teléfono del cliente
                    "id": "wamid.HBgNNTQ5MTE2Nzg5MTIzNBQVAkIAEhg",
                    "timestamp": "1715978184",
                    "type": "text",
                    "text": {
                        "body": message_content
                    }
                }]
            },
            "field": "messages"
        }]
    }]
}

print(f"🚀 Enviando mensaje simulado a tu Webhook: '{message_content}'")
try:
    response = requests.post(url, headers=headers, data=json.dumps(payload))
    print(f"🟢 Webhook respondió con Status Code: {response.status_code}")
    print(f"📝 Respuesta: {response.text}")
    print("\n👉 ¡REVISA la terminal donde tienes corriendo 'python manage.py runserver'!")
    print("Verás impreso un recuadro de log titulado '--- [ENVÍO WHATSAPP SIMULADO] ---' con la respuesta de la IA/Mock.")
except requests.exceptions.ConnectionError:
    print("❌ ERROR: No se pudo conectar al servidor local en http://127.0.0.1:8000/.")
    print("Asegúrate de tener corriendo el servidor con 'python project/manage.py runserver'.")
