from django.db import models
from apps.tenants.models import TenantAwareModel

class Category(TenantAwareModel):
    name = models.CharField(max_length=100, verbose_name="Nombre")
    is_active = models.BooleanField(default=True, verbose_name="Activa")
    sort_order = models.PositiveIntegerField(default=0, verbose_name="Orden de Clasificación")

    class Meta:
        verbose_name = "Categoría"
        verbose_name_plural = "Categorías"
        ordering = ['sort_order', 'name']

    def __str__(self):
        return f"{self.name} ({self.tenant.name})"


class Product(TenantAwareModel):
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name='products', verbose_name="Categoría")
    name = models.CharField(max_length=255, verbose_name="Nombre")
    description = models.TextField(blank=True, verbose_name="Descripción")
    price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Precio")
    photo = models.ImageField(upload_to='products/', blank=True, null=True, verbose_name="Foto")
    is_available = models.BooleanField(default=True, verbose_name="Disponible")
    stock = models.IntegerField(null=True, blank=True, verbose_name="Stock (vacío para ilimitado)")  # None = sin límite
    keywords = models.TextField(blank=True, verbose_name="Palabras clave para IA", help_text="Palabras clave separadas por comas que ayudan a la IA a buscar este producto (ej: milas, milanesa)")

    class Meta:
        verbose_name = "Producto"
        verbose_name_plural = "Productos"
        ordering = ['name']

    def __str__(self):
        return f"{self.name} - ${self.price} ({self.tenant.name})"
