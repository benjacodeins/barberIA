from django.db import models
from apps.tenants.models import TenantAwareModel
from apps.chat.models import ChatSession

class PaymentStatus(models.TextChoices):
    PENDING = 'pending', 'Pendiente'
    PAID = 'paid', 'Pagado'
    REJECTED = 'rejected', 'Rechazado'


class Order(TenantAwareModel):
    """Representa un pedido de comida realizado por un cliente."""
    session = models.ForeignKey(
        ChatSession, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='orders',
        verbose_name="Sesión de Chat"
    )
    customer_phone = models.CharField(max_length=20, verbose_name="Teléfono del Cliente")
    customer_name = models.CharField(max_length=255, blank=True, verbose_name="Nombre del Cliente")
    items = models.JSONField(verbose_name="Ítems del Pedido")           # [{"product_id": 1, "name": "...", "qty": 2, "price": 500}]
    total = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Total")
    payment_method = models.CharField(
        max_length=30, 
        choices=[('transfer','Transferencia'),('cash','Efectivo')],
        verbose_name="Método de Pago"
    )
    payment_status = models.CharField(
        max_length=30, 
        choices=PaymentStatus.choices, 
        default=PaymentStatus.PENDING,
        verbose_name="Estado de Pago"
    )
    delivery_type = models.CharField(
        max_length=20, 
        choices=[('delivery','Delivery'),('pickup','Retiro')],
        verbose_name="Tipo de Entrega"
    )
    delivery_address = models.TextField(blank=True, verbose_name="Dirección de Envío")
    receipt_image_url = models.URLField(blank=True, verbose_name="URL del Comprobante")
    ocr_extracted_data = models.JSONField(null=True, blank=True, verbose_name="Datos Extraídos de OCR")  # Datos extraídos del comprobante
    owner_confirmation_wamid = models.CharField(max_length=100, blank=True, verbose_name="ID de Mensaje del Dueño")  # ID msg enviado al dueño
    notes = models.TextField(blank=True, verbose_name="Notas del Pedido")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Creado el")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Actualizado el")

    class Meta:
        verbose_name = "Pedido"
        verbose_name_plural = "Pedidos"
        ordering = ['-created_at']

    def __str__(self):
        return f"Pedido #{self.id} - {self.customer_phone} - ${self.total} ({self.tenant.name})"
