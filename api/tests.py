from decimal import Decimal
import hashlib
import hmac
from io import BytesIO
import tempfile
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from drf_spectacular.generators import SchemaGenerator
from PIL import Image
from rest_framework.test import APIClient, APITestCase
from rest_framework.throttling import ScopedRateThrottle

from accounts.api_views import LoginAPIView
from accounts.models import Address
from cart.models import Cart, Cart_item
from cart.services import add_to_cart
from orders.models import Order, Order_item
from orders.services import create_order_from_cart
from payments.api_views import RazorpayCreateOrderAPIView
from payments.models import Payment
from products.models import Category, Product

User = get_user_model()


class SchemaAndSwaggerTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            username='schema_customer',
            email='schema_customer@example.com',
            password='StrongPassword123!',
        )
        cls.staff = User.objects.create_user(
            username='schema_staff',
            email='schema_staff@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.superuser = User.objects.create_superuser(
            username='schema_super',
            email='schema_super@example.com',
            password='StrongPassword123!',
        )

    def test_schema_and_docs_are_staff_only(self):
        schema_url = reverse('api_schema')
        docs_url = reverse('api_docs')

        # Anonymous blocked
        self.assertEqual(self.client.get(schema_url).status_code, 403)
        self.assertEqual(self.client.get(docs_url).status_code, 403)

        # Customer blocked
        self.client.force_authenticate(user=self.customer)
        self.assertEqual(self.client.get(schema_url).status_code, 403)
        self.assertEqual(self.client.get(docs_url).status_code, 403)

        # Staff allowed
        self.client.force_authenticate(user=self.staff)
        schema_resp = self.client.get(schema_url, HTTP_ACCEPT='application/json')
        self.assertEqual(schema_resp.status_code, 200)
        schema_json = schema_resp.json()
        self.assertEqual(schema_json['info']['title'], 'ECM E-Commerce API')
        self.assertIn('/api/v1/auth/login/', schema_json['paths'])
        self.assertIn('/api/v1/addresses/', schema_json['paths'])
        self.assertIn('/api/v1/products/', schema_json['paths'])
        self.assertIn('/api/v1/cart/', schema_json['paths'])
        self.assertIn('/api/v1/orders/', schema_json['paths'])
        self.assertIn('/api/v1/payments/razorpay/verify/', schema_json['paths'])
        self.assertIn('/api/v1/admin/dashboard/', schema_json['paths'])
        self.assertIn('/api/v1/admin/products/', schema_json['paths'])
        self.assertIn('/api/v1/admin/orders/', schema_json['paths'])
        self.assertIn('/api/v1/admin/payments/', schema_json['paths'])
        self.assertIn('/api/v1/admin/customers/', schema_json['paths'])
        self.assertIn('/api/v1/admin/reports/', schema_json['paths'])

        docs_resp = self.client.get(docs_url)
        self.assertEqual(docs_resp.status_code, 200)
        self.assertIn('swagger-ui', docs_resp.content.decode('utf-8').lower())

        # Superuser allowed
        self.client.force_authenticate(user=self.superuser)
        self.assertEqual(self.client.get(schema_url).status_code, 200)
        self.assertEqual(self.client.get(docs_url).status_code, 200)

    def test_openapi_schema_generates_cleanly(self):
        generator = SchemaGenerator()
        schema = generator.get_schema(request=None, public=True)
        self.assertIsNotNone(schema)
        self.assertIn('openapi', schema)
        self.assertIn('paths', schema)


class AuthProfileAddressAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            username='api_staff_user',
            email='api_staff@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.customer1 = User.objects.create_user(
            username='api_cust1',
            email='ApiCust1@Example.com',
            password='StrongPassword123!',
            phone_number='9876543210',
            first_name='Arun',
            last_name='Kumar',
        )
        cls.customer2 = User.objects.create_user(
            username='api_cust2',
            email='apicust2@example.com',
            password='StrongPassword123!',
            phone_number='9876543211',
        )

    def test_csrf_endpoint_sets_cookie_and_returns_token(self):
        resp = self.client.get(reverse('api_auth_csrf'))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json().get('csrf_token'))
        self.assertIn('csrftoken', resp.cookies)

    def test_signup_login_logout_flow_and_validation(self):
        signup_url = reverse('api_auth_signup')
        login_url = reverse('api_auth_login')
        logout_url = reverse('api_auth_logout')

        # Password mismatch
        bad_resp = self.client.post(
            signup_url,
            {
                'username': 'new_buyer',
                'email': 'NewBuyer@Example.com',
                'phone_number': '9123456789',
                'password': 'StrongPassword123!',
                'password_confirm': 'DifferentPass123!',
            },
            format='json',
        )
        self.assertEqual(bad_resp.status_code, 400)

        # Valid signup logs in and normalizes email
        ok_resp = self.client.post(
            signup_url,
            {
                'username': 'new_buyer',
                'email': 'NewBuyer@Example.com',
                'phone_number': '9123456789',
                'password': 'StrongPassword123!',
                'password_confirm': 'StrongPassword123!',
            },
            format='json',
        )
        self.assertEqual(ok_resp.status_code, 201)
        body = ok_resp.json()
        self.assertEqual(body['email'], 'newbuyer@example.com')
        self.assertFalse(body['is_staff'])
        self.assertNotIn('password', body)

        # Duplicate email rejected
        dup_resp = self.client.post(
            signup_url,
            {
                'username': 'another_buyer',
                'email': 'NEWBUYER@example.com',
                'password': 'StrongPassword123!',
                'password_confirm': 'StrongPassword123!',
            },
            format='json',
        )
        self.assertEqual(dup_resp.status_code, 400)
        self.assertIn('email', dup_resp.json())

        # Logout works when authenticated, blocked when anonymous
        self.assertEqual(self.client.post(logout_url).status_code, 200)
        self.assertEqual(self.client.post(logout_url).status_code, 403)

        # Case-insensitive email login
        login_resp = self.client.post(
            login_url,
            {'email': 'apicust1@example.com', 'password': 'StrongPassword123!'},
            format='json',
        )
        self.assertEqual(login_resp.status_code, 200)
        self.assertEqual(login_resp.json()['username'], 'api_cust1')

        # Wrong password rejected
        wrong_resp = self.client.post(
            login_url,
            {'email': 'apicust1@example.com', 'password': 'WrongPassword!'},
            format='json',
        )
        self.assertEqual(wrong_resp.status_code, 400)

    def test_profile_and_dashboard_rbac_and_update(self):
        me_url = reverse('api_auth_me')
        dash_url = reverse('api_customer_dashboard')

        # Anonymous blocked
        self.assertEqual(self.client.get(me_url).status_code, 403)
        self.assertEqual(self.client.get(dash_url).status_code, 403)

        # Staff blocked (customer-only)
        self.client.force_authenticate(user=self.staff)
        self.assertEqual(self.client.get(me_url).status_code, 403)
        self.assertEqual(self.client.get(dash_url).status_code, 403)

        # Customer allowed
        self.client.force_authenticate(user=self.customer1)
        me_resp = self.client.get(me_url)
        self.assertEqual(me_resp.status_code, 200)
        self.assertEqual(me_resp.json()['username'], 'api_cust1')

        # Update editable fields; read-only fields ignored
        patch_resp = self.client.patch(
            me_url,
            {
                'first_name': 'ArunUpdated',
                'phone_number': '9998887776',
                'is_staff': True,
                'email': 'hacked@example.com',
            },
            format='json',
        )
        self.assertEqual(patch_resp.status_code, 200)
        self.customer1.refresh_from_db()
        self.assertEqual(self.customer1.first_name, 'ArunUpdated')
        self.assertEqual(self.customer1.phone_number, '9998887776')
        self.assertFalse(self.customer1.is_staff)
        self.assertEqual(self.customer1.email, 'ApiCust1@example.com')

        # Invalid phone rejected
        bad_phone = self.client.patch(me_url, {'phone_number': '123'}, format='json')
        self.assertEqual(bad_phone.status_code, 400)

        # Dashboard summary
        dash_resp = self.client.get(dash_url)
        self.assertEqual(dash_resp.status_code, 200)
        dash_data = dash_resp.json()
        self.assertEqual(dash_data['total_orders'], 0)
        self.assertEqual(dash_data['cart_items'], 0)
        self.assertEqual(dash_data['saved_addresses'], 0)

    def test_address_crud_atomic_default_protected_error_and_idor(self):
        list_url = reverse('api_address_list_create')

        # RBAC: anonymous & staff blocked
        self.assertEqual(self.client.get(list_url).status_code, 403)
        self.client.force_authenticate(user=self.staff)
        self.assertEqual(self.client.get(list_url).status_code, 403)

        # Customer 1 creates first address -> auto default
        self.client.force_authenticate(user=self.customer1)
        resp1 = self.client.post(
            list_url,
            {
                'address_type': 'HOME',
                'door_no': '12A',
                'street': 'MG Road',
                'city': 'Chennai',
                'state': 'Tamil Nadu',
                'pincode': '600001',
                'is_default': False,
            },
            format='json',
        )
        self.assertEqual(resp1.status_code, 201)
        addr1_id = resp1.json()['address_id']
        self.assertTrue(resp1.json()['is_default'])

        # Second address with is_default=True demotes first atomically
        resp2 = self.client.post(
            list_url,
            {
                'address_type': 'WORK',
                'door_no': '44B',
                'street': 'OMR',
                'city': 'Chennai',
                'state': 'Tamil Nadu',
                'pincode': '600096',
                'is_default': True,
            },
            format='json',
        )
        self.assertEqual(resp2.status_code, 201)
        addr2_id = resp2.json()['address_id']
        self.assertTrue(resp2.json()['is_default'])
        self.assertFalse(Address.objects.get(pk=addr1_id).is_default)

        # Invalid pincode rejected
        bad_pin = self.client.post(
            list_url,
            {
                'door_no': '1',
                'street': 'Test',
                'city': 'Chennai',
                'state': 'TN',
                'pincode': '12AB',
            },
            format='json',
        )
        self.assertEqual(bad_pin.status_code, 400)
        self.assertIn('pincode', bad_pin.json())

        # Explicit set-default switches back to addr1
        set_def_url = reverse('api_address_set_default', args=[addr1_id])
        self.assertEqual(self.client.post(set_def_url).status_code, 200)
        self.assertTrue(Address.objects.get(pk=addr1_id).is_default)
        self.assertFalse(Address.objects.get(pk=addr2_id).is_default)

        # PATCH updates street
        detail1_url = reverse('api_address_detail', args=[addr1_id])
        patch_resp = self.client.patch(detail1_url, {'street': 'Anna Salai'}, format='json')
        self.assertEqual(patch_resp.status_code, 200)
        self.assertEqual(patch_resp.json()['street'], 'Anna Salai')

        # IDOR: Customer 2 cannot read, patch, set-default, or delete Customer 1's address
        self.client.force_authenticate(user=self.customer2)
        self.assertEqual(self.client.get(detail1_url).status_code, 404)
        self.assertEqual(self.client.patch(detail1_url, {'street': 'Hacked'}, format='json').status_code, 404)
        self.assertEqual(self.client.post(set_def_url).status_code, 404)
        self.assertEqual(self.client.delete(detail1_url).status_code, 404)

        # ProtectedError: address linked to an Order cannot be deleted (returns 400 cleanly)
        self.client.force_authenticate(user=self.customer1)
        Order.objects.create(
            user=self.customer1,
            total_amount=Decimal('999.00'),
            shipping_address_id=addr2_id,
            order_status='PENDING',
        )
        detail2_url = reverse('api_address_detail', args=[addr2_id])
        prot_resp = self.client.delete(detail2_url)
        self.assertEqual(prot_resp.status_code, 400)
        self.assertIn('existing order', prot_resp.json()['detail'])
        self.assertTrue(Address.objects.filter(pk=addr2_id).exists())

        # Deleting default addr1 promotes remaining addr2 to default
        del_resp = self.client.delete(detail1_url)
        self.assertEqual(del_resp.status_code, 204)
        self.assertFalse(Address.objects.filter(pk=addr1_id).exists())
        self.assertTrue(Address.objects.get(pk=addr2_id).is_default)

    def test_csrf_enforced_on_authenticated_mutations(self):
        csrf_client = APIClient(enforce_csrf_checks=True)

        # Fetch CSRF cookie & login with CSRF token
        csrf_resp = csrf_client.get(reverse('api_auth_csrf'))
        token = csrf_resp.json()['csrf_token']

        login_resp = csrf_client.post(
            reverse('api_auth_login'),
            {'email': 'apicust1@example.com', 'password': 'StrongPassword123!'},
            format='json',
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(login_resp.status_code, 200)

        # Re-fetch CSRF token after session rotation on login
        token = csrf_client.get(reverse('api_auth_csrf')).json()['csrf_token']

        # Missing CSRF token -> 403
        no_csrf = csrf_client.patch(
            reverse('api_auth_me'),
            {'first_name': 'Blocked'},
            format='json',
        )
        self.assertEqual(no_csrf.status_code, 403)

        # Valid CSRF token -> 200
        with_csrf = csrf_client.patch(
            reverse('api_auth_me'),
            {'first_name': 'Allowed'},
            format='json',
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(with_csrf.status_code, 200)
        self.assertEqual(with_csrf.json()['first_name'], 'Allowed')

    def test_auth_scoped_throttling_triggers_429(self):
        cache.clear()
        with (
            patch.object(LoginAPIView, 'throttle_classes', [ScopedRateThrottle]),
            patch.object(ScopedRateThrottle, 'THROTTLE_RATES', {'auth': '2/min'}),
        ):
            login_url = reverse('api_auth_login')
            for _ in range(2):
                resp = self.client.post(
                    login_url,
                    {'email': 'apicust1@example.com', 'password': 'WrongPassword'},
                    format='json',
                )
                self.assertEqual(resp.status_code, 400)

            third_resp = self.client.post(
                login_url,
                {'email': 'apicust1@example.com', 'password': 'WrongPassword'},
                format='json',
            )
            self.assertEqual(third_resp.status_code, 429)
        cache.clear()


class PublicCatalogAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            username='cat_api_cust',
            email='cat_api@example.com',
            password='StrongPassword123!',
        )
        cls.address = Address.objects.create(
            user=cls.customer,
            address_type='HOME',
            door_no='7',
            street='First St',
            city='Chennai',
            state='TN',
            pincode='600001',
            is_default=True,
        )
        cls.cat_electronics = Category.objects.create(
            category_name='API Electronics',
            is_active=True,
        )
        cls.cat_hidden = Category.objects.create(
            category_name='API Hidden Category',
            is_active=False,
        )
        cls.prod_keyboard = Product.objects.create(
            product_name='API Mechanical Keyboard',
            product_brand='Keychron',
            product_price=Decimal('7500.00'),
            product_stock=12,
            is_active=True,
            product_category=cls.cat_electronics,
        )
        cls.prod_mouse = Product.objects.create(
            product_name='API Wireless Mouse',
            product_brand='Logitech',
            product_price=Decimal('2500.00'),
            product_stock=0,
            is_active=True,
            product_category=cls.cat_electronics,
        )
        cls.prod_inactive = Product.objects.create(
            product_name='API Discontinued Item',
            product_brand='Legacy',
            product_price=Decimal('1000.00'),
            product_stock=5,
            is_active=False,
            product_category=cls.cat_electronics,
        )
        cls.prod_hidden_cat = Product.objects.create(
            product_name='API Hidden Cat Product',
            product_brand='Secret',
            product_price=Decimal('500.00'),
            product_stock=5,
            is_active=True,
            product_category=cls.cat_hidden,
        )

        # Delivered order makes keyboard a bestseller
        delivered = Order.objects.create(
            user=cls.customer,
            total_amount=Decimal('15000.00'),
            shipping_address=cls.address,
            order_status='DELIVERED',
        )
        Order_item.objects.create(
            Order=delivered,
            product=cls.prod_keyboard,
            quantity=2,
            price=Decimal('7500.00'),
            subtotal=Decimal('15000.00'),
        )
        # Cancelled order should NOT count towards bestsellers
        cancelled = Order.objects.create(
            user=cls.customer,
            total_amount=Decimal('25000.00'),
            shipping_address=cls.address,
            order_status='CANCELLED',
        )
        Order_item.objects.create(
            Order=cancelled,
            product=cls.prod_mouse,
            quantity=10,
            price=Decimal('2500.00'),
            subtotal=Decimal('25000.00'),
        )

    def test_categories_and_category_products_hide_inactive(self):
        cats_resp = self.client.get(reverse('api_category_list'))
        self.assertEqual(cats_resp.status_code, 200)
        cats = cats_resp.json()
        self.assertEqual(len(cats), 1)
        self.assertEqual(cats[0]['category_name'], 'API Electronics')
        self.assertEqual(cats[0]['active_product_count'], 2)

        # Hidden category returns 404
        hidden_resp = self.client.get(
            reverse('api_category_products', args=[self.cat_hidden.category_id])
        )
        self.assertEqual(hidden_resp.status_code, 404)

        # Active category products filterable by stock=in & sort=price_asc
        cat_prods_resp = self.client.get(
            reverse('api_category_products', args=[self.cat_electronics.category_id]),
            {'sort': 'price_asc'},
        )
        self.assertEqual(cat_prods_resp.status_code, 200)
        results = cat_prods_resp.json()['results']
        self.assertEqual([p['product_name'] for p in results], [
            'API Wireless Mouse',
            'API Mechanical Keyboard',
        ])

        in_stock_resp = self.client.get(
            reverse('api_category_products', args=[self.cat_electronics.category_id]),
            {'stock': 'in'},
        )
        self.assertEqual(in_stock_resp.json()['count'], 1)
        self.assertEqual(
            in_stock_resp.json()['results'][0]['product_id'],
            self.prod_keyboard.product_id,
        )

    def test_product_list_search_detail_latest_bestsellers_and_suggest(self):
        list_url = reverse('api_product_list')

        # Public paginated list excludes inactive & hidden-category products
        all_resp = self.client.get(list_url, {'page_size': 1})
        self.assertEqual(all_resp.status_code, 200)
        self.assertEqual(all_resp.json()['count'], 2)
        self.assertEqual(len(all_resp.json()['results']), 1)

        # Search by SKU
        sku_resp = self.client.get(list_url, {'q': self.prod_keyboard.sku})
        self.assertEqual(sku_resp.json()['count'], 1)
        self.assertEqual(
            sku_resp.json()['results'][0]['product_id'],
            self.prod_keyboard.product_id,
        )

        # Product detail includes related products; inactive returns 404
        detail_resp = self.client.get(
            reverse('api_product_detail', args=[self.prod_keyboard.product_id])
        )
        self.assertEqual(detail_resp.status_code, 200)
        detail = detail_resp.json()
        self.assertEqual(detail['sku'], self.prod_keyboard.sku)
        self.assertEqual(len(detail['related_products']), 1)
        self.assertEqual(
            detail['related_products'][0]['product_id'],
            self.prod_mouse.product_id,
        )

        self.assertEqual(
            self.client.get(
                reverse('api_product_detail', args=[self.prod_inactive.product_id])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse('api_product_detail', args=[self.prod_hidden_cat.product_id])
            ).status_code,
            404,
        )

        # Latest & bestsellers
        latest_resp = self.client.get(reverse('api_product_latest'), {'limit': 5})
        self.assertEqual(latest_resp.status_code, 200)
        self.assertEqual(len(latest_resp.json()), 2)

        best_resp = self.client.get(reverse('api_product_bestsellers'))
        self.assertEqual(best_resp.status_code, 200)
        self.assertEqual(
            [p['product_id'] for p in best_resp.json()],
            [self.prod_keyboard.product_id],
        )

        # Search suggest
        suggest_resp = self.client.get(reverse('api_product_suggest'), {'q': 'Keychron'})
        self.assertEqual(suggest_resp.status_code, 200)
        self.assertEqual(len(suggest_resp.json()), 1)
        self.assertEqual(suggest_resp.json()[0]['id'], self.prod_keyboard.product_id)

        # Public catalog endpoints are strictly read-only
        self.assertEqual(self.client.post(list_url, {}).status_code, 405)


class CartAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            username='cart_api_staff',
            email='cart_api_staff@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.customer1 = User.objects.create_user(
            username='cart_api_c1',
            email='cart_api_c1@example.com',
            password='StrongPassword123!',
        )
        cls.customer2 = User.objects.create_user(
            username='cart_api_c2',
            email='cart_api_c2@example.com',
            password='StrongPassword123!',
        )
        cls.category = Category.objects.create(
            category_name='Cart API Category',
            is_active=True,
        )
        cls.product = Product.objects.create(
            product_name='Cart API Headphones',
            product_brand='Sony',
            product_price=Decimal('4999.00'),
            product_stock=5,
            is_active=True,
            product_category=cls.category,
        )
        cls.oos_product = Product.objects.create(
            product_name='Cart API OOS Item',
            product_brand='Sony',
            product_price=Decimal('1999.00'),
            product_stock=0,
            is_active=True,
            product_category=cls.category,
        )

    def test_cart_rbac_blocks_anonymous_and_staff(self):
        cart_url = reverse('api_cart_detail')
        add_url = reverse('api_cart_add')

        self.assertEqual(self.client.get(cart_url).status_code, 403)
        self.assertEqual(self.client.post(add_url, {}, format='json').status_code, 403)

        self.client.force_authenticate(user=self.staff)
        self.assertEqual(self.client.get(cart_url).status_code, 403)
        self.assertEqual(self.client.post(add_url, {}, format='json').status_code, 403)

    def test_cart_add_merge_update_remove_validation_and_idor(self):
        cart_url = reverse('api_cart_detail')
        add_url = reverse('api_cart_add')

        self.client.force_authenticate(user=self.customer1)

        # Empty cart initially
        empty_resp = self.client.get(cart_url)
        self.assertEqual(empty_resp.status_code, 200)
        self.assertEqual(empty_resp.json()['total_items'], 0)
        self.assertFalse(empty_resp.json()['can_checkout'])

        # Add 2 units -> 201
        add_resp = self.client.post(
            add_url,
            {'product_id': self.product.product_id, 'quantity': 2},
            format='json',
        )
        self.assertEqual(add_resp.status_code, 201)
        cart_payload = add_resp.json()['cart']
        self.assertEqual(cart_payload['total_items'], 2)
        self.assertEqual(Decimal(cart_payload['grand_total']), Decimal('9998.00'))
        self.assertTrue(cart_payload['can_checkout'])
        item_id = cart_payload['lines'][0]['cart_item_id']

        # Merge +1 unit -> 200
        merge_resp = self.client.post(
            add_url,
            {'product_id': self.product.product_id, 'quantity': 1},
            format='json',
        )
        self.assertEqual(merge_resp.status_code, 200)
        self.assertEqual(merge_resp.json()['cart']['total_items'], 3)

        # Exceeding stock returns 400 via custom exception handler
        over_resp = self.client.post(
            add_url,
            {'product_id': self.product.product_id, 'quantity': 5},
            format='json',
        )
        self.assertEqual(over_resp.status_code, 400)
        self.assertIn('detail', over_resp.json())

        # Out of stock returns 400
        oos_resp = self.client.post(
            add_url,
            {'product_id': self.oos_product.product_id, 'quantity': 1},
            format='json',
        )
        self.assertEqual(oos_resp.status_code, 400)

        # IDOR: customer2 cannot update or remove customer1's cart item
        item_url = reverse('api_cart_item_detail', args=[item_id])
        self.client.force_authenticate(user=self.customer2)
        self.assertEqual(self.client.patch(item_url, {'quantity': 1}, format='json').status_code, 404)
        self.assertEqual(self.client.delete(item_url).status_code, 404)

        # Customer 1 updates quantity to 4
        self.client.force_authenticate(user=self.customer1)
        upd_resp = self.client.patch(item_url, {'quantity': 4}, format='json')
        self.assertEqual(upd_resp.status_code, 200)
        self.assertEqual(upd_resp.json()['cart']['total_items'], 4)
        self.assertEqual(Decimal(upd_resp.json()['cart']['grand_total']), Decimal('19996.00'))

        # Customer 1 removes item via DELETE
        del_resp = self.client.delete(item_url)
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(del_resp.json()['cart']['total_items'], 0)
        self.assertFalse(Cart_item.objects.filter(pk=item_id).exists())

        # Re-add and remove via PATCH quantity=0
        re_add = self.client.post(
            add_url,
            {'product_id': self.product.product_id, 'quantity': 1},
            format='json',
        )
        new_item_id = re_add.json()['cart']['lines'][0]['cart_item_id']
        zero_resp = self.client.patch(
            reverse('api_cart_item_detail', args=[new_item_id]),
            {'quantity': 0},
            format='json',
        )
        self.assertEqual(zero_resp.status_code, 200)
        self.assertEqual(zero_resp.json()['cart']['total_items'], 0)

    def test_cart_csrf_enforcement(self):
        csrf_client = APIClient(enforce_csrf_checks=True)
        token = csrf_client.get(reverse('api_auth_csrf')).json()['csrf_token']
        csrf_client.post(
            reverse('api_auth_login'),
            {'email': 'cart_api_c1@example.com', 'password': 'StrongPassword123!'},
            format='json',
            HTTP_X_CSRFTOKEN=token,
        )
        token = csrf_client.get(reverse('api_auth_csrf')).json()['csrf_token']

        # Without CSRF token -> 403
        no_csrf = csrf_client.post(
            reverse('api_cart_add'),
            {'product_id': self.product.product_id, 'quantity': 1},
            format='json',
        )
        self.assertEqual(no_csrf.status_code, 403)

        # With CSRF token -> 201
        ok_csrf = csrf_client.post(
            reverse('api_cart_add'),
            {'product_id': self.product.product_id, 'quantity': 1},
            format='json',
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(ok_csrf.status_code, 201)



PHASE2_RAZORPAY_SETTINGS = {
    'RAZORPAY_KEY_ID': 'rzp_test_api_key',
    'RAZORPAY_KEY_SECRET': 'rzp_api_secret_do_not_expose',
    'RAZORPAY_WEBHOOK_SECRET': 'rzp_api_wh_secret',
    'RAZORPAY_CURRENCY': 'INR',
}


def _sign_razorpay(order_id, payment_id, secret=None):
    secret = secret or PHASE2_RAZORPAY_SETTINGS['RAZORPAY_KEY_SECRET']
    msg = f'{order_id}|{payment_id}'.encode('utf-8')
    return hmac.new(secret.encode('utf-8'), msg, hashlib.sha256).hexdigest()


class CustomerOrdersAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            username='ord_api_staff',
            email='ord_api_staff@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.customer1 = User.objects.create_user(
            username='ord_api_c1',
            email='ord_api_c1@example.com',
            password='StrongPassword123!',
            phone_number='9876543210',
        )
        cls.customer2 = User.objects.create_user(
            username='ord_api_c2',
            email='ord_api_c2@example.com',
            password='StrongPassword123!',
            phone_number='9876543211',
        )
        cls.addr1 = Address.objects.create(
            user=cls.customer1,
            address_type='HOME',
            door_no='10A',
            street='Mount Road',
            city='Chennai',
            state='Tamil Nadu',
            pincode='600001',
            is_default=True,
        )
        cls.addr2 = Address.objects.create(
            user=cls.customer2,
            address_type='WORK',
            door_no='22B',
            street='MG Road',
            city='Bengaluru',
            state='Karnataka',
            pincode='560001',
            is_default=True,
        )
        cls.category = Category.objects.create(
            category_name='Order API Category',
            is_active=True,
        )

    def setUp(self):
        self.prod1 = Product.objects.create(
            product_name='Order API Laptop',
            product_brand='Lenovo',
            product_price=Decimal('45000.00'),
            product_stock=5,
            is_active=True,
            product_category=self.category,
        )
        self.prod2 = Product.objects.create(
            product_name='Order API Mouse',
            product_brand='Logitech',
            product_price=Decimal('1500.00'),
            product_stock=4,
            is_active=True,
            product_category=self.category,
        )

    def test_orders_rbac_blocks_anonymous_and_staff(self):
        list_url = reverse('api_order_list_create')
        self.assertEqual(self.client.get(list_url).status_code, 403)
        self.assertEqual(self.client.post(list_url, {}, format='json').status_code, 403)

        self.client.force_authenticate(user=self.staff)
        self.assertEqual(self.client.get(list_url).status_code, 403)
        self.assertEqual(self.client.post(list_url, {}, format='json').status_code, 403)

    def test_checkout_razorpay_and_cod_deduct_stock_clear_cart_and_compute_server_total(self):
        add_to_cart(self.customer1, self.prod1.product_id, quantity=2)
        add_to_cart(self.customer1, self.prod2.product_id, quantity=1)

        self.client.force_authenticate(user=self.customer1)
        list_url = reverse('api_order_list_create')

        # Client tampered total_amount is ignored; server computes 2*45000 + 1*1500 = 91500.00
        resp = self.client.post(
            list_url,
            {
                'address_id': self.addr1.address_id,
                'payment_method': 'RAZORPAY',
                'total_amount': '1.00',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 201)
        data = resp.json()
        self.assertEqual(Decimal(data['total_amount']), Decimal('91500.00'))
        self.assertEqual(data['order_status'], 'PENDING')
        self.assertEqual(len(data['items']), 2)
        self.assertEqual(len(data['payments']), 0)

        self.prod1.refresh_from_db()
        self.prod2.refresh_from_db()
        self.assertEqual(self.prod1.product_stock, 3)
        self.assertEqual(self.prod2.product_stock, 3)
        self.assertEqual(Cart_item.objects.filter(cart__user_id=self.customer1).count(), 0)

        # COD checkout creates a PENDING COD Payment
        add_to_cart(self.customer1, self.prod2.product_id, quantity=2)
        cod_resp = self.client.post(
            list_url,
            {'address_id': self.addr1.address_id, 'payment_method': 'COD'},
            format='json',
        )
        self.assertEqual(cod_resp.status_code, 201)
        cod_data = cod_resp.json()
        self.assertEqual(Decimal(cod_data['total_amount']), Decimal('3000.00'))
        self.assertEqual(len(cod_data['payments']), 1)
        self.assertEqual(cod_data['payments'][0]['payment_method'], 'COD')
        self.assertEqual(cod_data['payments'][0]['payment_status'], 'PENDING')
        self.prod2.refresh_from_db()
        self.assertEqual(self.prod2.product_stock, 1)

    def test_checkout_validation_ownership_and_atomic_rollback(self):
        list_url = reverse('api_order_list_create')
        self.client.force_authenticate(user=self.customer1)

        # Empty cart rejected
        empty_resp = self.client.post(
            list_url,
            {'address_id': self.addr1.address_id, 'payment_method': 'COD'},
            format='json',
        )
        self.assertEqual(empty_resp.status_code, 400)

        # Unowned shipping address rejected (IDOR prevention)
        add_to_cart(self.customer1, self.prod1.product_id, quantity=1)
        bad_addr_resp = self.client.post(
            list_url,
            {'address_id': self.addr2.address_id, 'payment_method': 'COD'},
            format='json',
        )
        self.assertEqual(bad_addr_resp.status_code, 400)
        self.assertEqual(Order.objects.count(), 0)

        # Insufficient stock after stock dropped post-cart-add -> rejected cleanly
        add_to_cart(self.customer1, self.prod2.product_id, quantity=3)
        self.prod2.product_stock = 1
        self.prod2.save(update_fields=['product_stock'])
        short_resp = self.client.post(
            list_url,
            {'address_id': self.addr1.address_id, 'payment_method': 'COD'},
            format='json',
        )
        self.assertEqual(short_resp.status_code, 400)
        self.assertEqual(Order.objects.count(), 0)
        self.prod1.refresh_from_db()
        self.assertEqual(self.prod1.product_stock, 5)

        # Inactive product rejected
        self.prod2.product_stock = 4
        self.prod2.is_active = False
        self.prod2.save(update_fields=['product_stock', 'is_active'])
        inactive_resp = self.client.post(
            list_url,
            {'address_id': self.addr1.address_id, 'payment_method': 'COD'},
            format='json',
        )
        self.assertEqual(inactive_resp.status_code, 400)
        self.assertEqual(Order.objects.count(), 0)

        # Mid-transaction DB failure rolls back stock deduction, Order, Order_items, and cart clear
        self.prod2.is_active = True
        self.prod2.save(update_fields=['is_active'])
        original_save = Product.save
        call_count = {'n': 0}

        def failing_second_save(instance, *args, **kwargs):
            call_count['n'] += 1
            if call_count['n'] == 2:
                raise RuntimeError('Simulated DB crash on 2nd stock update')
            return original_save(instance, *args, **kwargs)

        with patch.object(Product, 'save', autospec=True, side_effect=failing_second_save):
            with self.assertRaises(RuntimeError):
                create_order_from_cart(self.customer1, self.addr1.address_id, 'COD')

        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(Order_item.objects.count(), 0)
        self.prod1.refresh_from_db()
        self.prod2.refresh_from_db()
        self.assertEqual(self.prod1.product_stock, 5)
        self.assertEqual(self.prod2.product_stock, 4)
        self.assertEqual(Cart_item.objects.filter(cart__user_id=self.customer1).count(), 2)

    def test_order_list_detail_idor_cancel_stock_restore_and_paid_guard(self):
        add_to_cart(self.customer1, self.prod1.product_id, quantity=2)
        order = create_order_from_cart(self.customer1, self.addr1.address_id, 'COD')
        self.prod1.refresh_from_db()
        self.assertEqual(self.prod1.product_stock, 3)

        detail_url = reverse('api_order_detail', args=[order.order_id])
        cancel_url = reverse('api_order_cancel', args=[order.order_id])

        # IDOR: customer2 cannot view or cancel customer1's order
        self.client.force_authenticate(user=self.customer2)
        self.assertEqual(self.client.get(detail_url).status_code, 404)
        self.assertEqual(self.client.post(cancel_url).status_code, 404)
        self.assertEqual(self.client.get(reverse('api_order_list_create')).json()['count'], 0)

        # Customer1 can list, filter, and view detail
        self.client.force_authenticate(user=self.customer1)
        list_resp = self.client.get(reverse('api_order_list_create'), {'status': 'PENDING'})
        self.assertEqual(list_resp.status_code, 200)
        self.assertEqual(list_resp.json()['count'], 1)

        detail_resp = self.client.get(detail_url)
        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(detail_resp.json()['order_id'], order.order_id)

        # Cancel unpaid PENDING order -> restores stock & marks PENDING COD payment FAILED
        cancel_resp = self.client.post(cancel_url)
        self.assertEqual(cancel_resp.status_code, 200)
        self.assertEqual(cancel_resp.json()['order_status'], 'CANCELLED')
        self.prod1.refresh_from_db()
        self.assertEqual(self.prod1.product_stock, 5)
        self.assertEqual(order.payments.first().payment_status, 'FAILED')

        # Second cancel blocked (cannot double-restore stock)
        second_cancel = self.client.post(cancel_url)
        self.assertEqual(second_cancel.status_code, 400)
        self.prod1.refresh_from_db()
        self.assertEqual(self.prod1.product_stock, 5)

        # Paid PENDING order CANNOT be cancelled
        add_to_cart(self.customer1, self.prod2.product_id, quantity=1)
        paid_order = create_order_from_cart(self.customer1, self.addr1.address_id, 'RAZORPAY')
        Payment.objects.create(
            order=paid_order,
            payment_method='RAZORPAY',
            amount=paid_order.total_amount,
            payment_status='SUCCESS',
            razorpay_order_id='order_paid_block_cancel',
            razorpay_payment_id='pay_paid_block_cancel',
            transaction_id='pay_paid_block_cancel',
        )
        paid_cancel_resp = self.client.post(
            reverse('api_order_cancel', args=[paid_order.order_id])
        )
        self.assertEqual(paid_cancel_resp.status_code, 400)
        paid_order.refresh_from_db()
        self.assertEqual(paid_order.order_status, 'PENDING')
        self.prod2.refresh_from_db()
        self.assertEqual(self.prod2.product_stock, 3)

    def test_orders_csrf_enforcement(self):
        add_to_cart(self.customer1, self.prod1.product_id, quantity=1)

        csrf_client = APIClient(enforce_csrf_checks=True)
        token = csrf_client.get(reverse('api_auth_csrf')).json()['csrf_token']
        csrf_client.post(
            reverse('api_auth_login'),
            {'email': 'ord_api_c1@example.com', 'password': 'StrongPassword123!'},
            format='json',
            HTTP_X_CSRFTOKEN=token,
        )
        token = csrf_client.get(reverse('api_auth_csrf')).json()['csrf_token']

        list_url = reverse('api_order_list_create')
        # Missing CSRF -> 403
        self.assertEqual(
            csrf_client.post(
                list_url,
                {'address_id': self.addr1.address_id, 'payment_method': 'COD'},
                format='json',
            ).status_code,
            403,
        )

        # With CSRF -> 201
        ok_resp = csrf_client.post(
            list_url,
            {'address_id': self.addr1.address_id, 'payment_method': 'COD'},
            format='json',
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(ok_resp.status_code, 201)
        order_id = ok_resp.json()['order_id']

        # Cancel without CSRF -> 403; with CSRF -> 200
        cancel_url = reverse('api_order_cancel', args=[order_id])
        self.assertEqual(csrf_client.post(cancel_url).status_code, 403)
        self.assertEqual(
            csrf_client.post(cancel_url, HTTP_X_CSRFTOKEN=token).status_code,
            200,
        )


@override_settings(**PHASE2_RAZORPAY_SETTINGS)
class RazorpayPaymentsAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            username='pay_api_staff',
            email='pay_api_staff@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.customer1 = User.objects.create_user(
            username='pay_api_c1',
            email='pay_api_c1@example.com',
            password='StrongPassword123!',
            phone_number='9876543210',
        )
        cls.customer2 = User.objects.create_user(
            username='pay_api_c2',
            email='pay_api_c2@example.com',
            password='StrongPassword123!',
            phone_number='9876543211',
        )
        cls.addr1 = Address.objects.create(
            user=cls.customer1,
            address_type='HOME',
            door_no='5A',
            street='OMR',
            city='Chennai',
            state='Tamil Nadu',
            pincode='600096',
            is_default=True,
        )

    def setUp(self):
        self.order = Order.objects.create(
            user=self.customer1,
            total_amount=Decimal('2499.50'),
            shipping_address=self.addr1,
            order_status='PENDING',
        )

    def test_razorpay_api_rbac_blocks_anonymous_and_staff(self):
        urls = [
            reverse('api_razorpay_create_order', args=[self.order.order_id]),
            reverse('api_razorpay_verify_payment'),
            reverse('api_razorpay_payment_failure'),
        ]
        for url in urls:
            self.assertEqual(self.client.post(url, {}, format='json').status_code, 403)

        self.client.force_authenticate(user=self.staff)
        for url in urls:
            self.assertEqual(self.client.post(url, {}, format='json').status_code, 403)

    def test_razorpay_create_verify_invalid_sig_retry_and_idor(self):
        mock_client = MagicMock()
        mock_client.order.create.side_effect = [
            {'id': 'order_drf_rzp_1'},
            {'id': 'order_drf_rzp_2'},
        ]

        create_url = reverse('api_razorpay_create_order', args=[self.order.order_id])
        verify_url = reverse('api_razorpay_verify_payment')

        with patch('payments.services.get_razorpay_client', return_value=mock_client):
            # IDOR: customer2 cannot initiate payment on customer1's order
            self.client.force_authenticate(user=self.customer2)
            self.assertEqual(self.client.post(create_url).status_code, 404)

            # Customer1 initiates Razorpay order (tampered amount ignored, secret never leaked)
            self.client.force_authenticate(user=self.customer1)
            resp1 = self.client.post(create_url, {'amount': 1, 'currency': 'USD'}, format='json')
            self.assertEqual(resp1.status_code, 200)
            body1 = resp1.json()
            self.assertEqual(body1['razorpay_order_id'], 'order_drf_rzp_1')
            self.assertEqual(body1['amount'], 249950)
            self.assertEqual(body1['currency'], 'INR')
            self.assertNotIn(
                PHASE2_RAZORPAY_SETTINGS['RAZORPAY_KEY_SECRET'].encode('utf-8'),
                resp1.content,
            )

            # Idempotent second create call reuses existing PENDING Razorpay order
            resp_reuse = self.client.post(create_url)
            self.assertEqual(resp_reuse.status_code, 200)
            self.assertEqual(resp_reuse.json()['razorpay_order_id'], 'order_drf_rzp_1')
            self.assertEqual(mock_client.order.create.call_count, 1)

        # IDOR: customer2 cannot verify customer1's payment
        sig1 = _sign_razorpay('order_drf_rzp_1', 'pay_drf_1')
        self.client.force_authenticate(user=self.customer2)
        self.assertEqual(
            self.client.post(
                verify_url,
                {
                    'razorpay_order_id': 'order_drf_rzp_1',
                    'razorpay_payment_id': 'pay_drf_1',
                    'razorpay_signature': sig1,
                },
                format='json',
            ).status_code,
            404,
        )

        # Invalid signature -> 400 AND FAILED status persisted in DB
        self.client.force_authenticate(user=self.customer1)
        bad_verify = self.client.post(
            verify_url,
            {
                'razorpay_order_id': 'order_drf_rzp_1',
                'razorpay_payment_id': 'pay_drf_bad',
                'razorpay_signature': 'f' * 64,
            },
            format='json',
        )
        self.assertEqual(bad_verify.status_code, 400)
        first_payment = Payment.objects.get(razorpay_order_id='order_drf_rzp_1')
        self.assertEqual(first_payment.payment_status, 'FAILED')
        self.order.refresh_from_db()
        self.assertEqual(self.order.order_status, 'PENDING')

        # Retry creates 2nd Razorpay order and valid signature confirms Payment & Order atomically
        with patch('payments.services.get_razorpay_client', return_value=mock_client):
            resp2 = self.client.post(create_url)
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.json()['razorpay_order_id'], 'order_drf_rzp_2')

        sig2 = _sign_razorpay('order_drf_rzp_2', 'pay_drf_ok_2')
        ok_verify = self.client.post(
            verify_url,
            {
                'razorpay_order_id': 'order_drf_rzp_2',
                'razorpay_payment_id': 'pay_drf_ok_2',
                'razorpay_signature': sig2,
            },
            format='json',
        )
        self.assertEqual(ok_verify.status_code, 200)
        self.assertEqual(ok_verify.json()['payment_status'], 'SUCCESS')
        self.assertEqual(ok_verify.json()['order_status'], 'CONFIRMED')
        self.order.refresh_from_db()
        self.assertEqual(self.order.order_status, 'CONFIRMED')

    def test_razorpay_failure_endpoint_idor_and_no_success_downgrade(self):
        payment = Payment.objects.create(
            order=self.order,
            payment_method='RAZORPAY',
            amount=self.order.total_amount,
            payment_status='PENDING',
            razorpay_order_id='order_drf_fail_1',
        )
        failure_url = reverse('api_razorpay_payment_failure')

        # IDOR: customer2 blocked with 404
        self.client.force_authenticate(user=self.customer2)
        self.assertEqual(
            self.client.post(
                failure_url,
                {'razorpay_order_id': 'order_drf_fail_1', 'reason': 'Cancelled'},
                format='json',
            ).status_code,
            404,
        )

        # Customer1 records failure
        self.client.force_authenticate(user=self.customer1)
        resp = self.client.post(
            failure_url,
            {
                'razorpay_order_id': 'order_drf_fail_1',
                'razorpay_payment_id': 'pay_drf_fail_1',
                'reason': 'Payment cancelled by user',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['payment_status'], 'FAILED')
        self.assertEqual(resp.json()['order_status'], 'PENDING')
        payment.refresh_from_db()
        self.assertEqual(payment.payment_status, 'FAILED')

        # Does not downgrade SUCCESS payment
        payment.payment_status = 'SUCCESS'
        payment.save(update_fields=['payment_status'])
        resp_late = self.client.post(
            failure_url,
            {'razorpay_order_id': 'order_drf_fail_1', 'reason': 'Late failure event'},
            format='json',
        )
        self.assertEqual(resp_late.status_code, 200)
        self.assertEqual(resp_late.json()['payment_status'], 'SUCCESS')

    def test_razorpay_api_csrf_error_mapping_and_payment_throttling(self):
        # Unconfigured keys -> 503 via custom_exception_handler
        self.client.force_authenticate(user=self.customer1)
        create_url = reverse('api_razorpay_create_order', args=[self.order.order_id])
        with override_settings(RAZORPAY_KEY_ID='', RAZORPAY_KEY_SECRET=''):
            self.assertEqual(self.client.post(create_url).status_code, 503)

        # CSRF enforced on payment endpoints
        csrf_client = APIClient(enforce_csrf_checks=True)
        token = csrf_client.get(reverse('api_auth_csrf')).json()['csrf_token']
        csrf_client.post(
            reverse('api_auth_login'),
            {'email': 'pay_api_c1@example.com', 'password': 'StrongPassword123!'},
            format='json',
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(csrf_client.post(create_url).status_code, 403)
        self.assertEqual(
            csrf_client.post(reverse('api_razorpay_verify_payment'), {}, format='json').status_code,
            403,
        )
        self.assertEqual(
            csrf_client.post(reverse('api_razorpay_payment_failure'), {}, format='json').status_code,
            403,
        )

        # Payment scoped throttle triggers 429
        cache.clear()
        mock_client = MagicMock()
        mock_client.order.create.return_value = {'id': 'order_drf_throttle'}
        with (
            patch('payments.services.get_razorpay_client', return_value=mock_client),
            patch.object(RazorpayCreateOrderAPIView, 'throttle_classes', [ScopedRateThrottle]),
            patch.object(ScopedRateThrottle, 'THROTTLE_RATES', {'payment': '2/min'}),
        ):
            self.assertEqual(self.client.post(create_url).status_code, 200)
            self.assertEqual(self.client.post(create_url).status_code, 200)
            self.assertEqual(self.client.post(create_url).status_code, 429)
        cache.clear()



def _make_test_png(name='sample.png', color=(40, 120, 200)):
    buf = BytesIO()
    img = Image.new('RGB', (40, 40), color=color)
    img.save(buf, format='PNG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')


class AdminDashboardSettingsReportsAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            username='adm_dash_staff',
            email='adm_dash_staff@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.superuser = User.objects.create_superuser(
            username='adm_dash_super',
            email='adm_dash_super@example.com',
            password='StrongPassword123!',
        )
        cls.customer = User.objects.create_user(
            username='adm_dash_cust',
            email='adm_dash_cust@example.com',
            password='StrongPassword123!',
        )
        cls.addr = Address.objects.create(
            user=cls.customer,
            address_type='HOME',
            door_no='1A',
            street='Main Rd',
            city='Chennai',
            state='TN',
            pincode='600001',
            is_default=True,
        )
        cls.category = Category.objects.create(category_name='Admin Dash Cat', is_active=True)
        cls.product = Product.objects.create(
            product_name='Admin Dash Monitor',
            product_brand='Dell',
            product_price=Decimal('12000.00'),
            product_stock=3,
            is_active=True,
            product_category=cls.category,
        )
        cls.order = Order.objects.create(
            user=cls.customer,
            total_amount=Decimal('24000.00'),
            shipping_address=cls.addr,
            order_status='DELIVERED',
        )
        Order_item.objects.create(
            Order=cls.order,
            product=cls.product,
            quantity=2,
            price=Decimal('12000.00'),
            subtotal=Decimal('24000.00'),
        )
        cls.payment = Payment.objects.create(
            order=cls.order,
            payment_method='RAZORPAY',
            amount=Decimal('24000.00'),
            payment_status='SUCCESS',
            transaction_id='pay_dash_1001',
        )

    def test_dashboard_settings_reports_rbac_matrix(self):
        urls = [
            reverse('api_admin_dashboard'),
            reverse('api_admin_settings'),
            reverse('api_admin_reports'),
            reverse('api_admin_reports_export_csv'),
        ]
        # Anonymous blocked
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403)

        # Customer blocked
        self.client.force_authenticate(user=self.customer)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403)

        # Staff & superuser allowed
        for admin_user in (self.staff, self.superuser):
            self.client.force_authenticate(user=admin_user)
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_dashboard_settings_and_reports_payloads_and_csv(self):
        self.client.force_authenticate(user=self.staff)

        # Dashboard metrics
        dash_resp = self.client.get(reverse('api_admin_dashboard'))
        self.assertEqual(dash_resp.status_code, 200)
        dash = dash_resp.json()
        self.assertEqual(Decimal(dash['metrics']['total_revenue']), Decimal('24000.00'))
        self.assertEqual(dash['metrics']['total_orders'], 1)
        self.assertEqual(dash['metrics']['low_stock_products'], 1)
        self.assertEqual(len(dash['top_products']), 1)
        self.assertEqual(dash['top_products'][0]['product_name'], 'Admin Dash Monitor')

        # Settings GET & PATCH (updates threshold & profile)
        settings_url = reverse('api_admin_settings')
        patch_resp = self.client.patch(
            settings_url,
            {'phone_number': '9887766554', 'low_stock_threshold': 2},
            format='json',
        )
        self.assertEqual(patch_resp.status_code, 200)
        self.assertEqual(patch_resp.json()['low_stock_threshold'], 2)
        self.assertEqual(patch_resp.json()['profile']['phone_number'], '9887766554')

        # Dashboard reflects updated session threshold (stock=3 is now > threshold=2)
        dash_after = self.client.get(reverse('api_admin_dashboard')).json()
        self.assertEqual(dash_after['low_stock_threshold'], 2)
        self.assertEqual(dash_after['metrics']['low_stock_products'], 0)

        # Invalid settings rejected
        self.assertEqual(
            self.client.patch(settings_url, {'low_stock_threshold': -5}, format='json').status_code,
            400,
        )

        # Reports JSON
        rep_resp = self.client.get(reverse('api_admin_reports'))
        self.assertEqual(rep_resp.status_code, 200)
        rep = rep_resp.json()
        self.assertEqual(Decimal(rep['total_revenue']), Decimal('24000.00'))
        self.assertEqual(Decimal(rep['avg_order_value']), Decimal('24000.00'))
        self.assertEqual(rep['category_sales'][0]['category_name'], 'Admin Dash Cat')
        self.assertEqual(rep['payment_breakdown'][0]['payment_method'], 'RAZORPAY')

        # CSV export
        csv_resp = self.client.get(reverse('api_admin_reports_export_csv'))
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn('text/csv', csv_resp['Content-Type'])
        csv_text = csv_resp.content.decode('utf-8')
        self.assertIn('Order ID,Customer,Email,Amount,Status,City,Created At', csv_text)
        self.assertIn('adm_dash_cust', csv_text)
        self.assertIn('24000.00', csv_text)


class AdminCatalogInventoryAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            username='adm_cat_staff',
            email='adm_cat_staff@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.customer = User.objects.create_user(
            username='adm_cat_cust',
            email='adm_cat_cust@example.com',
            password='StrongPassword123!',
        )
        cls.addr = Address.objects.create(
            user=cls.customer,
            address_type='HOME',
            door_no='9B',
            street='Ring Rd',
            city='Chennai',
            state='TN',
            pincode='600001',
            is_default=True,
        )

    def test_admin_catalog_inventory_rbac_blocks_non_staff(self):
        urls = [
            reverse('api_admin_product_list_create'),
            reverse('api_admin_category_list_create'),
            reverse('api_admin_inventory_list'),
        ]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403)

        self.client.force_authenticate(user=self.customer)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_multipart_product_images_category_and_inventory_crud(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                self.client.force_authenticate(user=self.staff)

                # Category create (multipart with image)
                cat_list_url = reverse('api_admin_category_list_create')
                cat_resp = self.client.post(
                    cat_list_url,
                    {
                        'category_name': 'Admin API Audio',
                        'category_description': 'Headphones and speakers',
                        'category_image': _make_test_png('cat.png'),
                        'is_active': True,
                    },
                    format='multipart',
                )
                self.assertEqual(cat_resp.status_code, 201)
                cat_id = cat_resp.json()['category_id']
                self.assertTrue(cat_resp.json()['image_url'])

                # Category update with remove_image=True
                cat_detail_url = reverse('api_admin_category_detail', args=[cat_id])
                cat_patch = self.client.patch(
                    cat_detail_url,
                    {'category_description': 'Updated Audio', 'remove_image': True},
                    format='json',
                )
                self.assertEqual(cat_patch.status_code, 200)
                self.assertIsNone(cat_patch.json()['image_url'])

                # Product create with only 1 image -> 400 and no orphan product created
                prod_list_url = reverse('api_admin_product_list_create')
                bad_prod = self.client.post(
                    prod_list_url,
                    {
                        'product_name': 'Admin API Speaker',
                        'product_brand': 'JBL',
                        'product_category': cat_id,
                        'product_price': '3999.00',
                        'product_stock': 8,
                        'images': [_make_test_png('only1.png')],
                    },
                    format='multipart',
                )
                self.assertEqual(bad_prod.status_code, 400)
                self.assertEqual(Product.objects.count(), 0)

                # Product create with 2 images & primary_image_choice='new:1'
                ok_prod = self.client.post(
                    prod_list_url,
                    {
                        'product_name': 'Admin API Speaker',
                        'product_brand': 'JBL',
                        'product_category': cat_id,
                        'product_price': '3999.00',
                        'product_stock': 8,
                        'images': [
                            _make_test_png('img1.png', (10, 20, 30)),
                            _make_test_png('img2.png', (200, 30, 40)),
                        ],
                        'primary_image_choice': 'new:1',
                    },
                    format='multipart',
                )
                self.assertEqual(ok_prod.status_code, 201)
                prod_data = ok_prod.json()
                prod_id = prod_data['product_id']
                self.assertEqual(len(prod_data['images']), 2)
                self.assertTrue(prod_data['images'][0]['is_primary'])

                # PATCH multipart adds 3rd image + updates price
                prod_detail_url = reverse('api_admin_product_detail', args=[prod_id])
                patch_prod = self.client.patch(
                    prod_detail_url,
                    {
                        'product_price': '4299.00',
                        'images': [_make_test_png('img3.png', (50, 200, 50))],
                    },
                    format='multipart',
                )
                self.assertEqual(patch_prod.status_code, 200)
                self.assertEqual(Decimal(patch_prod.json()['product_price']), Decimal('4299.00'))
                images = patch_prod.json()['images']
                self.assertEqual(len(images), 3)

                # Set-primary switches primary image atomically
                non_primary_id = next(img['id'] for img in images if not img['is_primary'])
                set_prim_resp = self.client.post(
                    reverse('api_admin_product_image_set_primary', args=[prod_id, non_primary_id])
                )
                self.assertEqual(set_prim_resp.status_code, 200)
                prim_ids = [
                    img['id'] for img in set_prim_resp.json()['images'] if img['is_primary']
                ]
                self.assertEqual(prim_ids, [non_primary_id])

                # Delete 1 image (3 -> 2 succeeds); deleting another (2 -> 1) blocked with 400
                del_img_resp = self.client.delete(
                    reverse('api_admin_product_image_delete', args=[prod_id, non_primary_id])
                )
                self.assertEqual(del_img_resp.status_code, 200)
                remaining = del_img_resp.json()['images']
                self.assertEqual(len(remaining), 2)
                self.assertEqual(sum(1 for img in remaining if img['is_primary']), 1)

                blocked_del = self.client.delete(
                    reverse('api_admin_product_image_delete', args=[prod_id, remaining[0]['id']])
                )
                self.assertEqual(blocked_del.status_code, 400)

                # Inventory list & stock update
                inv_resp = self.client.get(reverse('api_admin_inventory_list'), {'stock': 'low'})
                self.assertEqual(inv_resp.status_code, 200)
                self.assertEqual(inv_resp.json()['counts']['low_stock'], 1)

                stock_url = reverse('api_admin_inventory_update_stock', args=[prod_id])
                self.assertEqual(
                    self.client.patch(stock_url, {'product_stock': -1}, format='json').status_code,
                    400,
                )
                upd_stock = self.client.patch(stock_url, {'product_stock': 25}, format='json')
                self.assertEqual(upd_stock.status_code, 200)
                self.assertEqual(upd_stock.json()['product_stock'], 25)

                # Protected category deactivate on delete (since product belongs to it)
                prot_cat_del = self.client.delete(cat_detail_url)
                self.assertEqual(prot_cat_del.status_code, 200)
                self.assertFalse(prot_cat_del.json()['deleted'])
                self.assertFalse(Category.objects.get(pk=cat_id).is_active)

                # Reference product in an Order -> DELETE soft-deactivates instead of crashing
                order = Order.objects.create(
                    user=self.customer,
                    total_amount=Decimal('4299.00'),
                    shipping_address=self.addr,
                    order_status='PENDING',
                )
                Order_item.objects.create(
                    Order=order,
                    product_id=prod_id,
                    quantity=1,
                    price=Decimal('4299.00'),
                    subtotal=Decimal('4299.00'),
                )
                prot_prod_del = self.client.delete(prod_detail_url)
                self.assertEqual(prot_prod_del.status_code, 200)
                self.assertFalse(prot_prod_del.json()['deleted'])
                self.assertFalse(Product.objects.get(pk=prod_id).is_active)


class AdminOrdersPaymentsCustomersAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            username='adm_ops_staff',
            email='adm_ops_staff@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.customer = User.objects.create_user(
            username='adm_ops_cust',
            email='adm_ops_cust@example.com',
            password='StrongPassword123!',
            phone_number='9876543210',
        )
        cls.addr = Address.objects.create(
            user=cls.customer,
            address_type='HOME',
            door_no='3C',
            street='ECR',
            city='Chennai',
            state='TN',
            pincode='600041',
            is_default=True,
        )

    def setUp(self):
        self.order = Order.objects.create(
            user=self.customer,
            total_amount=Decimal('5500.00'),
            shipping_address=self.addr,
            order_status='PENDING',
        )
        self.payment = Payment.objects.create(
            order=self.order,
            payment_method='RAZORPAY',
            amount=Decimal('5500.00'),
            payment_status='PENDING',
            razorpay_order_id='order_adm_ops_1',
        )

    def test_admin_orders_payments_customers_rbac_blocks_non_staff(self):
        urls = [
            reverse('api_admin_order_list'),
            reverse('api_admin_order_detail', args=[self.order.order_id]),
            reverse('api_admin_payment_list'),
            reverse('api_admin_customer_list'),
        ]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403)

        self.client.force_authenticate(user=self.customer)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(
            self.client.patch(
                reverse('api_admin_payment_detail', args=[self.payment.payment_id]),
                {'payment_status': 'SUCCESS'},
                format='json',
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('api_admin_customer_toggle_active', args=[self.customer.user_id])
            ).status_code,
            403,
        )

    def test_admin_orders_payments_and_customers_crud_and_csrf(self):
        self.client.force_authenticate(user=self.staff)

        # Admin Orders list, detail & status update
        ord_list = self.client.get(reverse('api_admin_order_list'), {'status': 'PENDING'})
        self.assertEqual(ord_list.status_code, 200)
        self.assertEqual(ord_list.json()['count'], 1)

        ord_detail_url = reverse('api_admin_order_detail', args=[self.order.order_id])
        self.assertEqual(
            self.client.patch(ord_detail_url, {'order_status': 'BOGUS'}, format='json').status_code,
            400,
        )
        ord_patch = self.client.patch(ord_detail_url, {'order_status': 'SHIPPED'}, format='json')
        self.assertEqual(ord_patch.status_code, 200)
        self.assertEqual(ord_patch.json()['order_status'], 'SHIPPED')

        # Admin Payments list with summary & status update
        pay_list = self.client.get(reverse('api_admin_payment_list'), {'method': 'RAZORPAY'})
        self.assertEqual(pay_list.status_code, 200)
        self.assertEqual(pay_list.json()['count'], 1)
        self.assertEqual(Decimal(pay_list.json()['summary']['total_pending']), Decimal('5500.00'))

        pay_detail_url = reverse('api_admin_payment_detail', args=[self.payment.payment_id])
        self.assertEqual(
            self.client.patch(pay_detail_url, {'payment_status': 'INVALID'}, format='json').status_code,
            400,
        )
        pay_patch = self.client.patch(pay_detail_url, {'payment_status': 'success'}, format='json')
        self.assertEqual(pay_patch.status_code, 200)
        self.assertEqual(pay_patch.json()['payment_status'], 'SUCCESS')

        # Admin Customers list & toggle-active (cannot toggle staff)
        cust_list = self.client.get(reverse('api_admin_customer_list'), {'q': 'adm_ops_cust'})
        self.assertEqual(cust_list.status_code, 200)
        self.assertEqual(cust_list.json()['count'], 1)
        self.assertEqual(cust_list.json()['results'][0]['order_count'], 1)
        self.assertEqual(
            Decimal(cust_list.json()['results'][0]['total_spent']),
            Decimal('5500.00'),
        )

        # Cannot toggle staff account (returns 404)
        self.assertEqual(
            self.client.post(
                reverse('api_admin_customer_toggle_active', args=[self.staff.user_id])
            ).status_code,
            404,
        )

        # Toggle customer active -> False -> True
        toggle_url = reverse('api_admin_customer_toggle_active', args=[self.customer.user_id])
        tog1 = self.client.post(toggle_url)
        self.assertEqual(tog1.status_code, 200)
        self.assertFalse(tog1.json()['customer']['is_active'])
        tog2 = self.client.post(toggle_url)
        self.assertEqual(tog2.status_code, 200)
        self.assertTrue(tog2.json()['customer']['is_active'])

        # CSRF enforced on admin mutations
        csrf_client = APIClient(enforce_csrf_checks=True)
        token = csrf_client.get(reverse('api_auth_csrf')).json()['csrf_token']
        csrf_client.post(
            reverse('api_auth_login'),
            {'email': 'adm_ops_staff@example.com', 'password': 'StrongPassword123!'},
            format='json',
            HTTP_X_CSRFTOKEN=token,
        )
        token = csrf_client.get(reverse('api_auth_csrf')).json()['csrf_token']

        # Missing CSRF -> 403
        self.assertEqual(
            csrf_client.patch(ord_detail_url, {'order_status': 'DELIVERED'}, format='json').status_code,
            403,
        )
        self.assertEqual(
            csrf_client.patch(pay_detail_url, {'payment_status': 'REFUNDED'}, format='json').status_code,
            403,
        )
        self.assertEqual(csrf_client.post(toggle_url).status_code, 403)

        # Valid CSRF -> 200
        self.assertEqual(
            csrf_client.patch(
                ord_detail_url,
                {'order_status': 'DELIVERED'},
                format='json',
                HTTP_X_CSRFTOKEN=token,
            ).status_code,
            200,
        )
