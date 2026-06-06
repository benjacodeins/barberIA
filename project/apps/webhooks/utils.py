import logging
import requests
from apps.catalog.models import Product

logger = logging.getLogger(__name__)

def get_catalog_summary_conversational(tenant) -> str:
    """Devuelve un string del menú bien formateado para clientes humanos de WhatsApp."""
    products = Product.objects.for_tenant(tenant).filter(is_available=True).select_related('category')
    
    # Agrupar productos por categoría
    from collections import defaultdict
    menu_by_category = defaultdict(list)
    for p in products:
        cat_name = p.category.name if p.category else "Variedades"
        menu_by_category[cat_name].append(p)
        
    lines = []
    for category, items in menu_by_category.items():
        lines.append(f"\n*⭐ {category.upper()}*")
        for item in items:
            desc = f" ({item.description})" if item.description else ""
            lines.append(f"• *{item.name}* - ${item.price:.2f}{desc}")
            
    return "\n".join(lines)

def clean_whatsapp_number(phone_raw) -> str:
    """
    Limpia y normaliza el número de teléfono para Meta Cloud API.
    Soporta la lógica de Sandbox de Argentina (Jujuy 388).
    """
    to_phone = phone_raw.replace("+", "").replace(" ", "").strip()
    # FIX ARGENTINA SANDBOX (Jujuy 388):
    if to_phone.startswith("549388"):
        suffix = to_phone[6:]
        if suffix == "4455963":
            to_phone = "5438815" + suffix
        elif suffix == "5814711":
            to_phone = "54388" + suffix
        else:
            to_phone = "54388" + suffix
    return to_phone

def send_whatsapp_message_direct(tenant, customer_phone, text, image_url=None):
    """
    Envía un mensaje de texto o imagen con caption directamente a WhatsApp Cloud API
    sin instanciar el orquestador de IA. Soporta la lógica de Sandbox de Argentina (Jujuy 388).
    """
    phone_number_id = tenant.whatsapp_phone_number_id
    token = tenant.whatsapp_token

    # Limpiar número utilizando el helper centralizado
    to_phone = clean_whatsapp_number(customer_phone)

    if not phone_number_id or not token or token.startswith("meta_token_val"):
        print(f"⚠️ [ENVÍO DIRECTO OMITIDO] Credenciales de prueba/semilla para '{tenant.slug}'.")
        logger.warning(f"⚠️ Envío omitido por credenciales de prueba para '{tenant.slug}'.")
        return False

    url = f"https://graph.facebook.com/v18.0/{phone_number_id}/messages"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }

    if image_url:
        payload = {
            "messaging_product": "whatsapp",
            "to": to_phone,
            "type": "image",
            "image": {
                "link": image_url,
                "caption": text
            }
        }
        msg_type = "imagen"
    else:
        payload = {
            "messaging_product": "whatsapp",
            "to": to_phone,
            "type": "text",
            "text": {
                "body": text
            }
        }
        msg_type = "texto"

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=10)
        if response.status_code in [200, 201, 204]:
            print(f"🟢 [META DIRECT RESPONSE] {msg_type.upper()} Status: {response.status_code}")
            logger.info(f"Envío directo de {msg_type} exitoso: {response.status_code}")
            return True
        else:
            print(f"🔴 [META DIRECT ERROR] Status: {response.status_code} | Detalle: {response.text}")
            logger.error(f"Error de Meta en envío directo de {msg_type}: {response.text}")
            return False
    except Exception as e:
        print(f"❌ [META DIRECT EXCEPTION]: {str(e)}")
        logger.error(f"Excepción al enviar WhatsApp directo: {str(e)}")
        return False


_qdrant_client = None

def get_qdrant_client():
    """
    Retorna una instancia única (singleton por proceso) de QdrantClient.
    Configura de forma transparente si conecta a un servidor HTTP/S remoto,
    un servidor local (Docker) o si recurre al motor embebido en disco.
    """
    global _qdrant_client
    if _qdrant_client is None:
        from qdrant_client import QdrantClient
        from django.conf import settings
        import os

        # Leer configuraciones de settings de forma flexible
        qdrant_url = getattr(settings, 'QDRANT_URL', None)
        qdrant_host = getattr(settings, 'QDRANT_HOST', None)
        qdrant_port = getattr(settings, 'QDRANT_PORT', 6333)
        qdrant_path = getattr(settings, 'QDRANT_PATH', os.path.join(settings.BASE_DIR, 'qdrant_data'))

        if qdrant_url:
            logger.info(f"Conectando a Qdrant vía URL: {qdrant_url}")
            _qdrant_client = QdrantClient(url=qdrant_url)
        elif qdrant_host:
            logger.info(f"Conectando a Qdrant vía Host: {qdrant_host}:{qdrant_port}")
            _qdrant_client = QdrantClient(host=qdrant_host, port=qdrant_port)
        else:
            logger.info(f"Usando Qdrant local embebido en ruta: {qdrant_path}")
            # Asegurar que el directorio de datos existe
            os.makedirs(qdrant_path, exist_ok=True)
            _qdrant_client = QdrantClient(path=qdrant_path)
            
    return _qdrant_client
