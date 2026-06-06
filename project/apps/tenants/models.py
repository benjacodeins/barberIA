from django.db import models
from django.contrib.auth.models import AbstractUser

class Tenant(models.Model):
    """Representa un negocio gastronómico (cliente del SaaS)."""
    name = models.CharField(max_length=255, verbose_name="Nombre del Negocio")
    slug = models.SlugField(unique=True, verbose_name="Slug (URL)")
    whatsapp_phone_number_id = models.CharField(max_length=50, unique=True, null=True, blank=True, verbose_name="WhatsApp Phone Number ID")
    whatsapp_token = models.TextField(blank=True, verbose_name="Token de Acceso de WhatsApp Cloud API")
    owner_whatsapp = models.CharField(max_length=20, blank=True, verbose_name="WhatsApp del Dueño (notificaciones)")
    is_active = models.BooleanField(default=True, verbose_name="Está Activo")
    business_hours = models.JSONField(default=dict, blank=True, verbose_name="Horarios de Atención") # {"mon": ["09:00","22:00"], ...}
    bank_data = models.JSONField(default=dict, blank=True, verbose_name="Datos Bancarios")       # {"cbu": "...", "alias": "...", "titular": "..."}
    ai_personality_context = models.TextField(blank=True, verbose_name="Contexto/Personalidad de la IA")  # Prompt base inyectado al agente
    welcome_message = models.TextField(blank=True, verbose_name="Mensaje de Bienvenida de WhatsApp", help_text="Mensaje personalizado opcional enviado antes del menú.")
    welcome_image = models.ImageField(upload_to='tenant_flyers/', blank=True, null=True, verbose_name="Imagen/Flyer de Bienvenida")
    onboarding_completed = models.BooleanField(default=False, verbose_name="Onboarding Completado")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Fecha de Creación")

    class Meta:
        verbose_name = "Negocio (Tenant)"
        verbose_name_plural = "Negocios (Tenants)"
        ordering = ['-created_at']

    def __str__(self):
        return self.name

    def is_within_business_hours(self):
        """Verifica si la hora actual está dentro del horario de atención."""
        from django.utils import timezone
        import datetime
        
        if not self.business_hours:
            return True # Si no hay horarios configurados, asumimos que está abierto
            
        now = timezone.localtime()
        day_of_week = now.strftime('%a').lower() # 'mon', 'tue', etc.
        
        hours = self.business_hours.get(day_of_week)
        if not hours:
            return False # No atiende este día
            
        try:
            start_str, end_str = hours
            start_time = datetime.datetime.strptime(start_str, '%H:%M').time()
            end_time = datetime.datetime.strptime(end_str, '%H:%M').time()
            current_time = now.time()
            
            if start_time <= end_time:
                return start_time <= current_time <= end_time
            else: # Manejo de horarios que pasan de la medianoche (ej: 20:00 a 02:00)
                return current_time >= start_time or current_time <= end_time
        except (ValueError, IndexError):
            # Si el formato del JSON está mal, por defecto permitimos para no romper el flujo
            return True


class TenantAwareManager(models.Manager):
    """Manager personalizado para filtrar por tenant."""
    def for_tenant(self, tenant):
        return self.get_queryset().filter(tenant=tenant)


class TenantAwareModel(models.Model):
    """Clase base abstracta para modelos multi-tenant."""
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, verbose_name="Negocio")

    objects = TenantAwareManager()  # Manager personalizado

    class Meta:
        abstract = True


class User(AbstractUser):
    """Modelo de Usuario personalizado vinculado a un Tenant/Negocio."""
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, null=True, blank=True, related_name='users', verbose_name="Negocio")

    class Meta:
        verbose_name = "Usuario"
        verbose_name_plural = "Usuarios"

    def __str__(self):
        if self.tenant:
            return f"{self.username} ({self.tenant.name})"
        return f"{self.username} (Super Admin)"
