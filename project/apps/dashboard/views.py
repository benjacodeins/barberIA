from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Sum, Count, Q
from django.utils import timezone
from django.http import HttpResponseForbidden

from apps.tenants.models import Tenant
from apps.catalog.models import Category, Product
from apps.chat.models import ChatSession, ConversationSample
from apps.orders.models import Order, PaymentStatus
from apps.chat.tasks import index_conversation_sample

from .forms import CategoryForm, ProductForm, TenantSettingsForm, ConversationSampleForm

def tenant_required(view_func):
    @login_required
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.tenant:
            if request.user.is_superuser:
                first_tenant = Tenant.objects.first()
                if first_tenant:
                    request.user.tenant = first_tenant
                    request.user.save()
                else:
                    return render(request, 'dashboard/no_tenant.html', {
                        'error': 'Eres Super Administrador pero no existen Negocios (Tenants) en la base de datos.'
                    })
            else:
                logout(request)
                messages.error(request, "Tu cuenta no está vinculada a ningún negocio activo.")
                return redirect('dashboard:login')
        
        tenant = request.user.tenant
        if tenant and not tenant.onboarding_completed:
            if request.resolver_match.url_name != 'onboarding':
                return redirect('dashboard:onboarding')
                
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard:overview')
        
    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            username = form.cleaned_data.get('username')
            password = form.cleaned_data.get('password')
            user = authenticate(username=username, password=password)
            if user is not None:
                login(request, user)
                messages.success(request, f"¡Bienvenido de nuevo, {user.username}!")
                return redirect('dashboard:overview')
        else:
            messages.error(request, "Usuario o contraseña inválidos.")
    else:
        form = AuthenticationForm()
    return render(request, 'dashboard/login.html', {'form': form})


def logout_view(request):
    logout(request)
    messages.info(request, "Sesión cerrada correctamente.")
    return redirect('dashboard:login')


@tenant_required
def dashboard_overview(request):
    tenant = request.user.tenant
    
    orders = Order.objects.for_tenant(tenant)
    today = timezone.localdate()
    
    # Consolidar consultas SQL de órdenes mediante una sola agregación condicional
    metrics = orders.aggregate(
        total_orders=Count('id'),
        total_sales_overall=Sum('total', filter=Q(payment_status=PaymentStatus.PAID)),
        paid_orders_count=Count('id', filter=Q(payment_status=PaymentStatus.PAID)),
        pending_orders_count=Count('id', filter=Q(payment_status=PaymentStatus.PENDING)),
        total_sales_today=Sum('total', filter=Q(payment_status=PaymentStatus.PAID, created_at__date=today))
    )
    
    total_orders = metrics['total_orders'] or 0
    total_sales_overall = metrics['total_sales_overall'] or 0
    paid_orders_count = metrics['paid_orders_count'] or 0
    pending_orders_count = metrics['pending_orders_count'] or 0
    total_sales_today = metrics['total_sales_today'] or 0
    
    avg_ticket = total_sales_overall / paid_orders_count if paid_orders_count > 0 else 0
    
    total_sessions = ChatSession.objects.for_tenant(tenant).count()
    sessions_with_orders = ChatSession.objects.for_tenant(tenant).filter(orders__isnull=False).distinct().count()
    conversion_rate = (sessions_with_orders / total_sessions * 100) if total_sessions > 0 else 0
    
    from django.db.models.functions import TruncDate
    from datetime import timedelta
    
    seven_days_ago = timezone.now() - timedelta(days=7)
    orders_by_day = (
        orders.filter(created_at__gte=seven_days_ago)
        .annotate(date=TruncDate('created_at'))
        .values('date')
        .annotate(count=Count('id'))
        .order_by('date')
    )
    
    chart_labels = []
    chart_data = []
    for entry in orders_by_day:
        chart_labels.append(entry['date'].strftime('%d/%m'))
        chart_data.append(entry['count'])
    
    recent_orders = orders[:5]
    
    recent_sessions = ChatSession.objects.for_tenant(tenant).order_by('-updated_at')[:5]
    
    context = {
        'tenant': tenant,
        'total_orders': total_orders,
        'total_sales_today': total_sales_today,
        'total_sales_overall': total_sales_overall,
        'pending_orders_count': pending_orders_count,
        'avg_ticket': avg_ticket,
        'conversion_rate': conversion_rate,
        'chart_labels': chart_labels,
        'chart_data': chart_data,
        'recent_orders': recent_orders,
        'recent_sessions': recent_sessions,
    }
    return render(request, 'dashboard/overview.html', context)


@tenant_required
def menu_management(request):
    tenant = request.user.tenant
    categories = Category.objects.for_tenant(tenant)
    products = Product.objects.for_tenant(tenant).select_related('category')
    
    context = {
        'categories': categories,
        'products': products,
    }
    return render(request, 'dashboard/menu.html', context)


@tenant_required
def category_add(request):
    tenant = request.user.tenant
    if request.method == 'POST':
        form = CategoryForm(request.POST)
        if form.is_valid():
            category = form.save(commit=False)
            category.tenant = tenant
            category.save()
            messages.success(request, f"Categoría '{category.name}' agregada con éxito.")
            return redirect('dashboard:menu')
    else:
        form = CategoryForm()
    return render(request, 'dashboard/category_form.html', {'form': form, 'title': 'Agregar Categoría'})


@tenant_required
def category_edit(request, pk):
    tenant = request.user.tenant
    category = get_object_or_404(Category, pk=pk, tenant=tenant)
    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            form.save()
            messages.success(request, f"Categoría '{category.name}' actualizada con éxito.")
            return redirect('dashboard:menu')
    else:
        form = CategoryForm(instance=category)
    return render(request, 'dashboard/category_form.html', {'form': form, 'title': f"Editar Categoría '{category.name}'"})


@tenant_required
def category_delete(request, pk):
    tenant = request.user.tenant
    category = get_object_or_404(Category, pk=pk, tenant=tenant)
    if request.method == 'POST':
        category.delete()
        messages.success(request, "Categoría eliminada correctamente.")
        return redirect('dashboard:menu')
    return render(request, 'dashboard/category_confirm_delete.html', {'category': category})


@tenant_required
def product_add(request):
    tenant = request.user.tenant
    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES, tenant=tenant)
        if form.is_valid():
            product = form.save(commit=False)
            product.tenant = tenant
            product.save()
            messages.success(request, f"Producto '{product.name}' agregado con éxito.")
            return redirect('dashboard:menu')
    else:
        form = ProductForm(tenant=tenant)
    return render(request, 'dashboard/product_form.html', {'form': form, 'title': 'Agregar Producto'})


@tenant_required
def product_edit(request, pk):
    tenant = request.user.tenant
    product = get_object_or_404(Product, pk=pk, tenant=tenant)
    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES, instance=product, tenant=tenant)
        if form.is_valid():
            form.save()
            messages.success(request, f"Producto '{product.name}' actualizado con éxito.")
            return redirect('dashboard:menu')
    else:
        form = ProductForm(instance=product, tenant=tenant)
    return render(request, 'dashboard/product_form.html', {'form': form, 'title': f"Editar Producto '{product.name}'"})


@tenant_required
def product_delete(request, pk):
    tenant = request.user.tenant
    product = get_object_or_404(Product, pk=pk, tenant=tenant)
    if request.method == 'POST':
        product.delete()
        messages.success(request, "Producto eliminado correctamente.")
        return redirect('dashboard:menu')
    return render(request, 'dashboard/product_confirm_delete.html', {'product': product})


@tenant_required
def business_settings(request):
    tenant = request.user.tenant
    if request.method == 'POST':
        form = TenantSettingsForm(request.POST, request.FILES, instance=tenant)
        if form.is_valid():
            form.save()
            messages.success(request, "Configuración del negocio guardada correctamente.")
            return redirect('dashboard:settings')
    else:
        form = TenantSettingsForm(instance=tenant)
    
    samples = ConversationSample.objects.for_tenant(tenant).order_by('-uploaded_at')
    upload_form = ConversationSampleForm()
    
    context = {
        'form': form,
        'samples': samples,
        'upload_form': upload_form,
        'tenant': tenant,
    }
    return render(request, 'dashboard/settings.html', context)


@tenant_required
def upload_sample(request):
    tenant = request.user.tenant
    if request.method == 'POST':
        form = ConversationSampleForm(request.POST, request.FILES)
        if form.is_valid():
            file = request.FILES['file']
            raw_text = file.read().decode('utf-8', errors='ignore')
            
            business_name = form.cleaned_data.get('business_name')
            if business_name:
                raw_text = f"__BUSINESS_NAME__: {business_name}\n" + raw_text
            
            sample = form.save(commit=False)
            sample.tenant = tenant
            sample.raw_text = raw_text
            sample.processed = False
            sample.save()
            
            index_conversation_sample.delay(sample.id)
            
            messages.success(request, "Muestra de conversación subida con éxito. Se está procesando e indexando vectorialmente en segundo plano.")
            
            return redirect('dashboard:settings')
    messages.error(request, "Error al subir la muestra de conversación.")
    return redirect('dashboard:settings')


@tenant_required
def order_list(request):
    tenant = request.user.tenant
    orders = Order.objects.for_tenant(tenant)
    
    status_filter = request.GET.get('status')
    if status_filter:
        orders = orders.filter(payment_status=status_filter)
        
    payment_method_filter = request.GET.get('payment_method')
    if payment_method_filter:
        orders = orders.filter(payment_method=payment_method_filter)
        
    delivery_filter = request.GET.get('delivery')
    if delivery_filter:
        orders = orders.filter(delivery_type=delivery_filter)
        
    context = {
        'orders': orders,
        'status_filter': status_filter,
        'payment_method_filter': payment_method_filter,
        'delivery_filter': delivery_filter,
        'payment_statuses': PaymentStatus.choices,
    }
    return render(request, 'dashboard/orders.html', context)


@tenant_required
def order_detail(request, pk):
    tenant = request.user.tenant
    order = get_object_or_404(Order, pk=pk, tenant=tenant)
    return render(request, 'dashboard/order_detail.html', {'order': order})


@tenant_required
def order_update_status(request, pk):
    tenant = request.user.tenant
    order = get_object_or_404(Order, pk=pk, tenant=tenant)
    if request.method == 'POST':
        payment_status = request.POST.get('payment_status')
        if payment_status in PaymentStatus.values:
            order.payment_status = payment_status
            order.save()
            messages.success(request, f"El estado de pago del pedido #{order.id} se actualizó a '{order.get_payment_status_display()}'.")
            
            # Send webhook responses or messages to whatsapp inside Phase 3
        else:
            messages.error(request, "Estado de pago inválido.")
    return redirect('dashboard:order_detail', pk=order.id)


@tenant_required
def onboarding_wizard(request):
    tenant = request.user.tenant
    
    if tenant.onboarding_completed:
        return redirect('dashboard:overview')
        
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        welcome_message = request.POST.get('welcome_message', '').strip()
        welcome_image = request.FILES.get('welcome_image')
        
        if name:
            tenant.name = name
            from django.utils.text import slugify
            tenant.slug = slugify(name)
            
        if welcome_message:
            tenant.welcome_message = welcome_message
            
        if welcome_image:
            tenant.welcome_image = welcome_image
            
        bank_cbu = request.POST.get('bank_cbu', '').strip()
        bank_alias = request.POST.get('bank_alias', '').strip()
        bank_titular = request.POST.get('bank_titular', '').strip()
        
        tenant.bank_data = {
            'cbu': bank_cbu,
            'alias': bank_alias,
            'titular': bank_titular
        }
        
        business_hours = {}
        for day in ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']:
            enabled = request.POST.get(f'hours_{day}_enabled')
            if enabled:
                start = request.POST.get(f'hours_{day}_start', '09:00')
                end = request.POST.get(f'hours_{day}_end', '22:00')
                business_hours[day] = [start, end]
        tenant.business_hours = business_hours
        
        category_name = request.POST.get('category_name', '').strip()
        if category_name:
            category, _ = Category.objects.get_or_create(
                tenant=tenant,
                name=category_name,
                defaults={'is_active': True, 'sort_order': 0}
            )
            
            for i in range(1, 4):
                prod_name = request.POST.get(f'product_{i}_name', '').strip()
                if prod_name:
                    prod_price = request.POST.get(f'product_{i}_price', '0')
                    prod_desc = request.POST.get(f'product_{i}_description', '').strip()
                    prod_kw = request.POST.get(f'product_{i}_keywords', '').strip()
                    
                    try:
                        price_val = float(prod_price)
                    except ValueError:
                        price_val = 0.0
                        
                    Product.objects.create(
                        tenant=tenant,
                        category=category,
                        name=prod_name,
                        price=price_val,
                        description=prod_desc,
                        keywords=prod_kw,
                        is_available=True
                    )
                    
        ai_tone = request.POST.get('ai_tone', 'friendly')
        if ai_tone == 'friendly':
            tenant.ai_personality_context = (
                "Eres el asistente virtual amigable, servicial y cercano de la pizzería/restaurante. "
                "Usa emojis de comida moderadamente, saluda con calidez y ayuda al cliente a armar su pedido paso a paso. "
                "Al final del pedido, de forma sutil, pregúntale si quiere agregar alguna bebida o postre."
            )
        elif ai_tone == 'formal':
            tenant.ai_personality_context = (
                "Eres el asistente virtual profesional y formal de la pizzería/restaurante. "
                "Mantén un tono de respeto y cortesía impecable. Sé sumamente preciso con los precios, "
                "ingredientes de los platos y las cantidades del carrito. Evita usar demasiados emojis o jerga informal."
            )
        elif ai_tone == 'direct':
            tenant.ai_personality_context = (
                "Eres el asistente virtual rápido y sumamente directo al grano del restaurante. "
                "Tu objetivo es tomar el pedido con la mayor velocidad posible y evitar rodeos conversacionales. "
                "Responde en frases cortas y ayuda al cliente a confirmar su carrito y datos de envío de inmediato."
            )
        elif ai_tone == 'custom':
            custom_context = request.POST.get('ai_personality_custom', '').strip()
            if custom_context:
                tenant.ai_personality_context = custom_context
            else:
                tenant.ai_personality_context = "Eres el asistente virtual del restaurante. Toma los pedidos con amabilidad y responde las dudas del menú."
                
        tenant.onboarding_completed = True
        tenant.save()
        
        messages.success(request, "¡Configuración inicial completada con éxito! Bienvenido al panel principal de tu negocio. 🚀")
        return redirect('dashboard:overview')
        
    context = {
        'tenant': tenant,
        'no_layout': True, # don't render sidebar in base.html
        'days_of_week': [
            ('mon', 'Lunes'),
            ('tue', 'Martes'),
            ('wed', 'Miércoles'),
            ('thu', 'Jueves'),
            ('fri', 'Viernes'),
            ('sat', 'Sábado'),
            ('sun', 'Domingo'),
        ]
    }
    return render(request, 'dashboard/onboarding.html', context)


@tenant_required
def chat_console(request, session_id=None):
    tenant = request.user.tenant
    sessions = ChatSession.objects.for_tenant(tenant).order_by('-updated_at')
    
    active_session = None
    if session_id:
        active_session = get_object_or_404(ChatSession, pk=session_id, tenant=tenant)
    
    context = {
        'sessions': sessions,
        'active_session': active_session,
        'tenant': tenant,
    }
    return render(request, 'dashboard/chats.html', context)


@tenant_required
def get_chat_messages(request, session_id):
    from django.http import JsonResponse
    tenant = request.user.tenant
    session = get_object_or_404(ChatSession, pk=session_id, tenant=tenant)
    return JsonResponse({
        'status': 'success',
        'ai_disabled': session.ai_disabled,
        'conversation_history': session.conversation_history
    })


@tenant_required
def toggle_chat_ai(request, session_id):
    from django.http import JsonResponse
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Método no permitido.'}, status=405)
        
    tenant = request.user.tenant
    session = get_object_or_404(ChatSession, pk=session_id, tenant=tenant)
    session.ai_disabled = not session.ai_disabled
    session.save(update_fields=['ai_disabled'])
    return JsonResponse({
        'status': 'success',
        'ai_disabled': session.ai_disabled,
        'message': f"IA {'desactivada' if session.ai_disabled else 'activada'} correctamente para este chat."
    })


@tenant_required
def send_manual_message(request, session_id):
    from django.http import JsonResponse
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Método no permitido.'}, status=405)
        
    tenant = request.user.tenant
    session = get_object_or_404(ChatSession, pk=session_id, tenant=tenant)
    message_text = request.POST.get('message', '').strip()
    
    if not message_text:
        return JsonResponse({'status': 'error', 'message': 'El mensaje no puede estar vacío.'}, status=400)
        
    try:
        from apps.webhooks.utils import send_whatsapp_message_direct
        
        # Enviar mensaje de WhatsApp usando la API de Meta
        send_whatsapp_message_direct(tenant, session.customer_phone, message_text)
        
        # Registrar el mensaje enviado en el historial de conversación
        session.conversation_history.append({
            "role": "owner",
            "content": message_text,
            "timestamp": timezone.now().isoformat()
        })
        session.save(update_fields=['conversation_history'])
        
        return JsonResponse({
            'status': 'success',
            'message': 'Mensaje enviado correctamente.',
            'chat_message': {
                'role': 'owner',
                'content': message_text,
                'timestamp': timezone.now().isoformat()
            }
        })
    except Exception as ex:
        import logging
        logger = logging.getLogger(__name__)
        logger.exception(f"Error al enviar mensaje manual: {str(ex)}")
        return JsonResponse({'status': 'error', 'message': f"Error al enviar por WhatsApp: {str(ex)}"}, status=500)

