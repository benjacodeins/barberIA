# Instrucciones y Consideraciones para el Servidor en Producción

Este documento detalla los requerimientos, la arquitectura y los pasos para montar el servidor de producción de forma que soporte **WebSockets de alta concurrencia (800+ agentes)** sin problemas de rendimiento.

---

## 1. Arquitectura de Producción

En producción, la arquitectura síncrona tradicional (WSGI / Gunicorn) ya no es suficiente. Utilizaremos una arquitectura asíncrona basada en **ASGI (Asynchronous Server Gateway Interface)** combinada con un proxy inverso (Nginx) y una cola/bus de datos en memoria (Redis).

```
[ Navegadores de Clientes ] <---> [ Nginx (HTTPS/WSS) ]
                                          |
                        +-----------------+-----------------+
                        | (Peticiones HTTP)                 | (WebSockets)
                        v                                   v
             [ Gunicorn/Uvicorn HTTP ]             [ Daphne/Uvicorn WS ]
                 (Puerto 8000)                        (Puerto 8001)
                        |                                   |
                        +-----------------+-----------------+
                                          |
                                          v
                                    [ Django App ]
                                          |
                                   +------+------+
                                   |             |
                                   v             v
                             [ PostgreSQL ]   [ Redis ] <---> [ Celery Workers ]
```

---

## 2. Servidores Web Requeridos

### A. ASGI Server: Daphne o Uvicorn
Para servir WebSockets, se debe ejecutar un servidor compatible con ASGI.
* **Daphne:** Es el servidor oficial del proyecto Django Channels. Es el más estable y fácil de configurar para Channels.
* **Uvicorn:** Un servidor ASGI rapidísimo basado en `uvloop` y `httptools`.

**Comando recomendado para iniciar en producción con Daphne:**
```bash
daphne -b 0.0.0.0 -p 8001 config.asgi:application
```

---

## 3. Configuración del Servidor Redis (Producción)

Dado que Redis gestiona las colas de Celery y las conexiones activas de WebSockets (Channel Layer), debe estar configurado de forma robusta en producción.

### Recomendaciones para Redis en Producción:
1. **Seguridad:** Nunca expongas Redis directamente a Internet. Habilita la autenticación con contraseña en `redis.conf` (`requirepass TU_CONTRASEÑA_SEGURA`) y asócialo solo a la interfaz local (`bind 127.0.0.1` o dentro de una red privada de tu hosting).
2. **Límite de Conexiones:** Ajusta el valor `maxclients` en `redis.conf` a un número suficiente para soportar las conexiones concurrentes de Celery y Django (ej. `maxclients 10000`).
3. **Persistencia:** Activa la persistencia RDB o AOF si deseas que los datos no se pierdan al reiniciar el servidor Redis, aunque para WebSockets los datos son volátiles.
4. **URL de Conexión:** En tu archivo `.env` de producción, configura:
   ```env
   CELERY_BROKER_URL=redis://:contraseña@localhost:6379/0
   ```

---

## 4. Configuración del Servidor Proxy Inverso: Nginx

Nginx actúa como la cara pública de tu servidor. Debe estar configurado para:
1. Servir los archivos estáticos y multimedia directamente (sin pasar por Python).
2. Redirigir el tráfico HTTP normal al servidor web de Django.
3. **Redirigir el tráfico de WebSockets (`/ws/`) al servidor ASGI (Daphne/Uvicorn) agregando cabeceras de actualización (Upgrade).**

### Configuración de ejemplo para Nginx (`/etc/nginx/sites-available/mi_proyecto`):

```nginx
upstream django_http {
    server 127.0.0.1:8000; # Servidor HTTP (ej. Gunicorn o Uvicorn)
}

upstream django_ws {
    server 127.0.0.1:8001; # Servidor ASGI (Daphne) para WebSockets
}

server {
    listen 80;
    server_name tusitio.com;
    return 301 https://$host$request_uri; # Redirección a HTTPS
}

server {
    listen 443 ssl http2;
    server_name tusitio.com;

    # Certificados SSL (Ej: Let's Encrypt)
    ssl_certificate /etc/letsencrypt/live/tusitio.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/tusitio.com/privkey.pem;

    # Archivos Estáticos
    location /static/ {
        alias /var/www/mi_proyecto/staticfiles/;
        expires 30d;
        add_header Cache-Control "public, no-transform";
    }

    # Archivos Multimedia
    location /media/ {
        alias /var/www/mi_proyecto/media/;
        expires 30d;
    }

    # Ruta de WebSockets (Crucial para el Chat en Vivo)
    location /ws/ {
        proxy_pass http://django_ws;
        
        # Cabeceras requeridas para establecer y mantener la conexión WebSocket
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        
        # Pasar metadatos del cliente
        proxy_redirect off;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Host $server_name;
        proxy_set_header X-Forwarded-Proto $scheme;

        # Tiempos de espera altos para evitar desconexiones prematuras
        proxy_read_timeout 86400s;
        proxy_send_timeout 86400s;
    }

    # Peticiones HTTP Normales (Vistas, Panel, Webhooks)
    location / {
        proxy_pass http://django_http;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

---

## 5. Gestión de Procesos en el Servidor (Supervisor / Systemd)

Para asegurar que los servidores sigan corriendo en segundo plano y se reinicien automáticamente si el servidor físico se apaga o hay un error de software, utilizaremos **Supervisor** o **Systemd**.

### Ejemplo de Configuración de Supervisor para Daphne (`/etc/supervisor/conf.d/daphne.conf`):

```ini
[program:daphne]
command=/var/www/mi_proyecto/venv/bin/daphne -b 127.0.0.1 -p 8001 config.asgi:application
directory=/var/www/mi_proyecto/project
user=deploy
autostart=true
autorestart=true
stdout_logfile=/var/log/daphne/daphne.out.log
stderr_logfile=/var/log/daphne/daphne.err.log
environment=DJANGO_SETTINGS_MODULE="config.settings.production"
```

Deberás crear configuraciones similares para:
1. El servidor HTTP (`gunicorn`).
2. El worker de Celery (`celery -A config worker`).
3. El planificador de Celery Beat (`celery -A config beat`).

---

## 6. Ajustes del Sistema Operativo para Alta Concurrencia (800+ usuarios)

Por defecto, Linux limita la cantidad de conexiones de archivos abiertos que un proceso puede tener (generalmente 1,024). Como cada conexión WebSocket abierta cuenta como un "archivo abierto", 800 usuarios activos concurrentes están muy cerca del límite y podrían causar errores de `Too many open files`.

### Incremento de límites en Linux:
1. Abre el archivo `/etc/security/limits.conf`.
2. Añade los límites para el usuario que despliega (ej. `deploy`):
   ```text
   deploy    soft    nofile    65536
   deploy    hard    nofile    65536
   ```
3. Configura Nginx para manejar conexiones concurrentes altas en `/etc/nginx/nginx.conf`:
   ```nginx
   events {
       worker_connections 2048; # Aumentar si hay muchos WebSockets
   }
   ```
