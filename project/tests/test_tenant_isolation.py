from django.test import TestCase
from django.contrib.auth import get_user_model
from apps.tenants.models import Tenant
from apps.catalog.models import Category, Product
from apps.chat.models import ChatSession
from apps.orders.models import Order

User = get_user_model()

class TenantIsolationTestCase(TestCase):
    def setUp(self):
        # Create Tenants
        self.tenant_a = Tenant.objects.create(
            name="Gastro A",
            slug="gastro-a",
            whatsapp_phone_number_id="11111111",
            whatsapp_token="token_a",
            owner_whatsapp="+5491111111111"
        )
        self.tenant_b = Tenant.objects.create(
            name="Gastro B",
            slug="gastro-b",
            whatsapp_phone_number_id="22222222",
            whatsapp_token="token_b",
            owner_whatsapp="+5491122222222"
        )

        # Create Categories
        self.cat_a = Category.objects.create(tenant=self.tenant_a, name="Bebidas", sort_order=1)
        self.cat_b = Category.objects.create(tenant=self.tenant_b, name="Comida", sort_order=1)

        # Create Products
        self.prod_a = Product.objects.create(
            tenant=self.tenant_a,
            category=self.cat_a,
            name="Coca Cola",
            price=150.00
        )
        self.prod_b = Product.objects.create(
            tenant=self.tenant_b,
            category=self.cat_b,
            name="Hamburguesa Completa",
            price=1200.00
        )

    def test_tenant_creation(self):
        """Verify that tenants are created properly and uniquely."""
        self.assertEqual(Tenant.objects.count(), 2)
        self.assertEqual(self.tenant_a.slug, "gastro-a")
        self.assertEqual(self.tenant_b.slug, "gastro-b")

    def test_category_isolation(self):
        """Verify that categories are isolated per tenant using the custom manager."""
        categories_a = Category.objects.for_tenant(self.tenant_a)
        categories_b = Category.objects.for_tenant(self.tenant_b)

        self.assertEqual(categories_a.count(), 1)
        self.assertEqual(categories_a.first().name, "Bebidas")
        self.assertEqual(categories_a.first().tenant, self.tenant_a)

        self.assertEqual(categories_b.count(), 1)
        self.assertEqual(categories_b.first().name, "Comida")
        self.assertEqual(categories_b.first().tenant, self.tenant_b)

    def test_product_isolation(self):
        """Verify that products are isolated per tenant using the custom manager."""
        products_a = Product.objects.for_tenant(self.tenant_a)
        products_b = Product.objects.for_tenant(self.tenant_b)

        self.assertEqual(products_a.count(), 1)
        self.assertEqual(products_a.first().name, "Coca Cola")
        self.assertEqual(products_a.first().tenant, self.tenant_a)

        self.assertEqual(products_b.count(), 1)
        self.assertEqual(products_b.first().name, "Hamburguesa Completa")
        self.assertEqual(products_b.first().tenant, self.tenant_b)

    def test_chat_session_isolation(self):
        """Verify that chat sessions are unique and isolated per tenant."""
        session_a = ChatSession.objects.create(
            tenant=self.tenant_a,
            customer_phone="+5491133333333",
            state="idle"
        )
        session_b = ChatSession.objects.create(
            tenant=self.tenant_b,
            customer_phone="+5491133333333", # Same phone is allowed on different tenants!
            state="ordering"
        )

        sessions_a = ChatSession.objects.for_tenant(self.tenant_a)
        sessions_b = ChatSession.objects.for_tenant(self.tenant_b)

        self.assertEqual(sessions_a.count(), 1)
        self.assertEqual(sessions_a.first().state, "idle")

        self.assertEqual(sessions_b.count(), 1)
        self.assertEqual(sessions_b.first().state, "ordering")

    def test_user_tenant_assignment(self):
        """Verify that custom users are tied to a tenant and superusers can exist without a tenant."""
        user_tenant_a = User.objects.create_user(
            username="dueño_a",
            password="password123",
            tenant=self.tenant_a
        )
        super_user = User.objects.create_superuser(
            username="admin",
            email="admin@saas.com",
            password="adminpassword"
        )

        self.assertEqual(user_tenant_a.tenant, self.tenant_a)
        self.assertIsNone(super_user.tenant)
