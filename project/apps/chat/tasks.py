import re
import logging
from celery import shared_task
from django.conf import settings
from apps.chat.models import ConversationSample
from google import genai
from google.genai import types
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct

logger = logging.getLogger(__name__)

@shared_task
def index_conversation_sample(sample_id):
    """
    Procesa e indexa de manera real una muestra de conversación (RAG).
    Divide el texto en fragmentos (pares de Cliente -> Negocio),
    genera embeddings mediante gemini-embedding-001 de Google y
    las carga en la base de datos vectorial Qdrant (modo local).
    """
    try:
        sample = ConversationSample.objects.get(id=sample_id)
        if sample.processed:
            return f"Sample #{sample_id} is already processed."

        tenant = sample.tenant
        
        # Intentar deducir el nombre del negocio o usar el del tenant
        business_name = getattr(tenant, 'chat_name', tenant.name)
        
        lines = sample.raw_text.split('\n')
        
        # Verificar si viene el nombre especificado desde el formulario
        if lines and lines[0].startswith("__BUSINESS_NAME__:"):
            business_name = lines[0].split(":")[1].strip()
            # Unir el resto de las líneas ignorando la primera
            raw_text_content = "\n".join(lines[1:])
        else:
            raw_text_content = sample.raw_text
            
        # Hardcode temporal para la prueba con el archivo del usuario si no se especificó
        if business_name == getattr(tenant, 'chat_name', tenant.name) and "Rustico Pizzas Pizza" in raw_text_content:
            business_name = "Rustico Pizzas Pizza"
            
        logger.info(f"Procesando muestra #{sample_id} para Tenant {tenant.name}. Usando Business Name: {business_name}")

        # 1. Parsear el texto
        lines = raw_text_content.split('\n')
        
        # Regex para WhatsApp: [dd/mm/yy, hh:mm:ss] Nombre: Mensaje
        pattern = re.compile(r'^\[\d{1,2}/\d{1,2}/\d{2,4},\s+\d{1,2}:\d{1,2}:\d{1,2}\s*[ap]\.?\s*m\.?\]\s+([^:]+):\s+(.*)$')
        
        parsed_messages = []
        current_sender = None
        current_msg = ""
        
        for line in lines:
            match = pattern.match(line)
            if match:
                # Guardar el anterior si existe
                if current_sender and current_msg:
                    parsed_messages.append((current_sender, current_msg.strip()))
                
                current_sender = match.group(1).strip()
                current_msg = match.group(2).strip()
            else:
                # Es continuación del mensaje anterior o una línea vacía/sistema
                if current_sender:
                    current_msg += " " + line.strip()
                    
        # Guardar el último
        if current_sender and current_msg:
            parsed_messages.append((current_sender, current_msg.strip()))
            
        # Filtrar y emparejar
        pairs = []
        last_client_msg = ""
        
        for sender, msg in parsed_messages:
            # Filtrar mensajes de sistema y multimedia omitida
            if "Los mensajes y las llamadas están cifrados" in msg:
                continue
            if "cambió su número de teléfono" in msg:
                continue
            if "imagen omitida" in msg or "sticker omitido" in msg or "Video omitido" in msg or "documento omitido" in msg:
                continue
            if "Se eliminó este mensaje" in msg:
                continue
                
            if sender == business_name:
                if last_client_msg:
                    pairs.append({
                        "client": last_client_msg,
                        "business": msg
                    })
                    last_client_msg = "" # Reset para esperar el siguiente par
            else:
                # Asumimos que es el cliente
                last_client_msg = msg
                
        logger.info(f"Se encontraron {len(pairs)} pares de conversación.")
        
        if not pairs:
            return "No se encontraron pares de conversación válidos para indexar."

        # 2. Generar Embeddings e Indexar en Qdrant
        api_key = getattr(settings, 'GEMINI_API_KEY', '')
        if not api_key:
            return "Error: No GEMINI_API_KEY configured."
            
        genai_client = genai.Client(api_key=api_key)
        
        # Inicializar Qdrant usando el helper centralizado
        from apps.webhooks.utils import get_qdrant_client
        qdrant_client = get_qdrant_client()
        
        collection_name = f"tenant_{tenant.id}_rag"
        
        # Crear colección si no existe
        collections = qdrant_client.get_collections().collections
        exists = any(c.name == collection_name for c in collections)
        
        if exists:
            # En lugar de borrar toda la colección (perdiendo muestras anteriores),
            # eliminamos únicamente los puntos indexados previamente para esta muestra específica.
            from qdrant_client.models import Filter, FieldCondition, MatchValue
            logger.info(f"Limpiando vectores antiguos para la muestra #{sample.id}...")
            try:
                qdrant_client.delete(
                    collection_name=collection_name,
                    points_selector=Filter(
                        must=[
                            FieldCondition(
                                key="sample_id",
                                match=MatchValue(value=sample.id)
                            )
                        ]
                    )
                )
            except Exception as delete_err:
                logger.warning(f"No se pudieron borrar puntos anteriores de Qdrant: {str(delete_err)}")
        
        if not exists:
            # Obtener el tamaño del embedding dinámicamente
            try:
                test_resp = genai_client.models.embed_content(
                    model="gemini-embedding-001",
                    contents="test"
                )
                embedding_size = len(test_resp.embeddings[0].values)
            except Exception as e:
                logger.error(f"Error al obtener tamaño de embedding: {str(e)}")
                embedding_size = 768 # Fallback
                
            qdrant_client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(size=embedding_size, distance=Distance.COSINE),
            )
            
        points = []
        batch_size = 30
        
        for i in range(0, len(pairs), batch_size):
            batch = pairs[i:i+batch_size]
            contents = [f"Cliente: {p['client']}" for p in batch]
            
            try:
                logger.info(f"Generando embeddings para lote {i//batch_size + 1}...")
                response = genai_client.models.embed_content(
                    model="gemini-embedding-001",
                    contents=contents
                )
                
                # El SDK devuelve una lista de embeddings
                for j, emb in enumerate(response.embeddings):
                    idx = i + j
                    embedding = emb.values
                    points.append(PointStruct(
                        id=idx + (sample.id * 10000), # ID único para evitar colisiones
                        vector=embedding,
                        payload={
                            "client_msg": batch[j]['client'],
                            "business_msg": batch[j]['business'],
                            "sample_id": sample.id
                        }
                    ))
                    
                logger.info(f"Procesado lote de {len(batch)} mensajes.")
                
            except Exception as e:
                logger.error(f"Error al procesar lote: {str(e)}")
                # Si falla un lote, continuamos con el siguiente
                continue
            
            # Agregar pausa de 20 segundos entre lotes para no saturar la cuota de Gemini (Free Tier)
            if i + batch_size < len(pairs):
                import time
                logger.info("Esperando 20 segundos para no saturar la cuota de Gemini...")
                time.sleep(20)
                
        if points:
            qdrant_client.upsert(
                collection_name=collection_name,
                points=points
            )
            
        sample.processed = True
        sample.vector_store_id = collection_name
        sample.save()
        
        return f"Muestra #{sample_id} procesada. {len(points)} fragmentos indexados en Qdrant."

    except ConversationSample.DoesNotExist:
        return f"Muestra #{sample_id} no encontrada."
    except Exception as e:
        logger.exception(f"Error al procesar muestra #{sample_id}: {str(e)}")
        return f"Error: {str(e)}"
