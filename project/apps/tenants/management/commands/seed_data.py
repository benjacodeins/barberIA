from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from apps.tenants.models import Tenant
from apps.catalog.models import Category, Product
from apps.chat.models import ChatSession
from apps.orders.models import Order, PaymentStatus

User = get_user_model()

class Command(BaseCommand):
    help = 'Seeds default tenant, category, product, and user data for quick testing.'

    def handle(self, *args, **options):
        self.stdout.write('Seeding data...')
        
        # 1. Create or get default Tenant
        tenant, created = Tenant.objects.get_or_create(
            slug='la-farola',
            defaults={
                'name': 'La Farola de Palermo',
                'whatsapp_phone_number_id': '1092837482910',
                'whatsapp_token': 'meta_token_val_abc123xyz',
                'owner_whatsapp': '+5491167891234',
                'is_active': True,
                'business_hours': {
                    'mon': ['10:00', '23:00'],
                    'tue': ['10:00', '23:00'],
                    'wed': ['10:00', '23:00'],
                    'thu': ['10:00', '23:00'],
                    'fri': ['10:00', '00:00'],
                    'sat': ['10:00', '01:00'],
                    'sun': ['11:00', '23:00'],
                },
                'bank_data': {
                    'cbu': '0000003100000000123456',
                    'alias': 'la.farola.palermo',
                    'titular': 'Alberto Farola S.A.',
                },
                'ai_personality_context': (
                    'Eres el asistente virtual amable y servicial de La Farola de Palermo. '
                    'Tu objetivo es guiar al cliente por el menú, responder preguntas cortas, '
                    'tomar el pedido de manera eficiente y coordinar el pago/entrega. '
                    'Usa emojis de platos y comida. Mantén las respuestas breves y legibles en WhatsApp.'
                )
            }
        )
        if created:
            self.stdout.write(self.style.SUCCESS(f"Tenant '{tenant.name}' creado."))
        else:
            self.stdout.write(f"Tenant '{tenant.name}' ya existía.")

        # 2. Create Categories
        categories_data = [
            {'name': 'Hamburguesas', 'sort_order': 1},
            {'name': 'Pizzas', 'sort_order': 2},
            {'name': 'Minutas', 'sort_order': 3},
            {'name': 'Bebidas', 'sort_order': 4},
        ]
        
        cats = {}
        for cat_data in categories_data:
            cat, c = Category.objects.get_or_create(
                tenant=tenant,
                name=cat_data['name'],
                defaults={'sort_order': cat_data['sort_order'], 'is_active': True}
            )
            cats[cat_data['name']] = cat
            if c:
                self.stdout.write(f"Categoría '{cat.name}' creada.")

        # 3. Create Products
        products_data = [
            {
                'category': cats['Hamburguesas'],
                'name': 'Doble Bacon Cheese Burger',
                'description': 'Doble medallón de carne, doble queso cheddar, bacon crujiente y salsa especial de la casa.',
                'price': 4200.00,
                'stock': 50,
                'keywords': 'hamburguesa, burger, bacon, tocino, cheddar, queso'
            },
            {
                'category': cats['Hamburguesas'],
                'name': 'Crispy Chicken Burger',
                'description': 'Pechuga de pollo súper crujiente rebozada, lechuga capuchina, alioli de ajo asado y pepinillos.',
                'price': 3800.00,
                'stock': 30,
                'keywords': 'pollo, chicken, burger, crispy, lechuga'
            },
            {
                'category': cats['Pizzas'],
                'name': 'Pizza Fugazzeta Rellena',
                'description': 'Nuestra especialidad. Rellena de abundante muzzarella, cebolla caramelizada y orégano fresco.',
                'price': 5800.00,
                'stock': 20,
                'keywords': 'pizza, fugazzeta, rellena, cebolla, muzza'
            },
            {
                'category': cats['Minutas'],
                'name': 'Milanesa a la Napolitana',
                'description': 'Milanesa de ternera gigante con salsa de tomate pomodoro, jamón cocido y queso gratinado. Acompañada de papas fritas.',
                'price': 4800.00,
                'stock': None, # Unlimited
                'keywords': 'milanesa, mila, napo, napolitana, ternera, papas'
            },
            {
                'category': cats['Bebidas'],
                'name': 'Coca Cola 500ml',
                'description': 'Botella descartable fría.',
                'price': 900.00,
                'stock': 100,
                'keywords': 'coca, gaseosa, bebida, cola'
            },
            {
                'category': cats['Bebidas'],
                'name': 'Cerveza Stella Artois 750ml',
                'description': 'Cerveza rubia bien helada.',
                'price': 1800.00,
                'stock': 60,
                'keywords': 'cerveza, birra, stella, rubia, alcohol'
            },
        ]
        
        for prod_data in products_data:
            prod, c = Product.objects.get_or_create(
                tenant=tenant,
                name=prod_data['name'],
                defaults={
                    'category': prod_data['category'],
                    'description': prod_data['description'],
                    'price': prod_data['price'],
                    'is_available': True,
                    'stock': prod_data['stock'],
                    'keywords': prod_data['keywords']
                }
            )
            if c:
                self.stdout.write(f"Producto '{prod.name}' creado.")

        # 4. Create default User
        username = 'admin'
        password = 'admin'
        if not User.objects.filter(username=username).exists():
            user = User.objects.create_user(
                username=username,
                password=password,
                tenant=tenant,
                is_staff=True,
                is_superuser=True
            )
            self.stdout.write(self.style.SUCCESS(f"Usuario '{username}' creado con contraseña '{password}'."))
        else:
            self.stdout.write(f"Usuario '{username}' ya existía.")

        # 5. Create some sample Orders
        if not Order.objects.filter(tenant=tenant).exists():
            # Create a completed chat session for the order
            session = ChatSession.objects.create(
                tenant=tenant,
                customer_phone='+5491122334455',
                state='confirmed'
            )
            
            order = Order.objects.create(
                tenant=tenant,
                session=session,
                customer_phone='+5491122334455',
                customer_name='Benjamín Agente',
                items=[
                    {'product_id': 1, 'name': 'Doble Bacon Cheese Burger', 'qty': 2, 'price': 4200.00},
                    {'product_id': 5, 'name': 'Coca Cola 500ml', 'qty': 2, 'price': 900.00}
                ],
                total=10200.00,
                payment_method='transfer',
                payment_status=PaymentStatus.PENDING,
                delivery_type='delivery',
                delivery_address='Av. Santa Fe 3456, Palermo, CABA',
                notes='Sin cebolla en las hamburguesas por favor.'
            )
            self.stdout.write(self.style.SUCCESS(f"Pedido de prueba #{order.id} creado."))
            
        self.stdout.write(self.style.SUCCESS('Seeding completado con éxito.'))
