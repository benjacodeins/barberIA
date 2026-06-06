from apps.orders.models import Order, PaymentStatus

def pending_orders_processor(request):
    """
    Inyecta globalmente la cantidad de pedidos pendientes en el contexto de todas las plantillas.
    Esto permite que el indicador visual en la barra lateral y cabecera móvil funcione en todo el panel.
    """
    if request.user.is_authenticated and hasattr(request.user, 'tenant') and request.user.tenant:
        count = Order.objects.for_tenant(request.user.tenant).filter(
            payment_status=PaymentStatus.PENDING
        ).count()
        return {'pending_orders_count': count}
    return {'pending_orders_count': 0}
