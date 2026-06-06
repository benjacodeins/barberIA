from django.contrib import admin
from .models import Order

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'tenant', 'customer_phone', 'total', 'payment_status', 'delivery_type', 'created_at')
    list_filter = ('tenant', 'payment_status', 'delivery_type', 'created_at')
    search_fields = ('customer_phone', 'customer_name', 'tenant__name')
    ordering = ('-created_at',)
    
    # Podríamos agregar fieldsets o inlines si quisiéramos ver más detalle,
    # pero por ahora esto es suficiente para activarlo.
