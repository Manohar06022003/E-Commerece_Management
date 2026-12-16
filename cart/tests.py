from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import resolve, reverse

from products.models import Category, Product

from .models import Cart, Cart_item
from .services import add_to_cart, build_cart_view, get_cart_item_count
from .views import (
    cart_add_view,
    cart_detail_view,
    cart_remove_view,
    cart_update_view,
)

User = get_user_model()


class CartTests(TestCase):
    def setUp(self):
        self.staff_user = User.objects.create_user(
            username='cart_staff',
            email='cart_staff@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        self.customer1 = User.objects.create_user(
            username='cart_cust1',
            email='cart_cust1@example.com',
            password='StrongPassword123!',
        )
        self.customer2 = User.objects.create_user(
            username='cart_cust2',
            email='cart_cust2@example.com',
            password='StrongPassword123!',
        )

        self.cat_active = Category.objects.create(
            category_name='Mobiles',
            is_active=True,
        )
        self.cat_inactive = Category.objects.create(
            category_name='Archived Cat',
            is_active=False,
        )

        self.phone = Product.objects.create(
            product_name='Ocean Phone X',
            product_brand='Acme',
            product_price=Decimal('29999.00'),
            product_stock=5,
            is_active=True,
            product_category=self.cat_active,
        )
        self.bulk_item = Product.objects.create(
            product_name='USB Cable',
            product_brand='Anker',
            product_price=Decimal('499.00'),
            product_stock=25,
            is_active=True,
            product_category=self.cat_active,
        )
        self.oos_product = Product.objects.create(
            product_name='Sold Out Buds',
            product_brand='Sony',
            product_price=Decimal('3999.00'),
            product_stock=0,
            is_active=True,
            product_category=self.cat_active,
        )
        self.inactive_product = Product.objects.create(
            product_name='Hidden Phone',
            product_brand='Acme',
            product_price=Decimal('19999.00'),
            product_stock=10,
            is_active=False,
            product_category=self.cat_active,
        )
        self.inactive_cat_product = Product.objects.create(
            product_name='Active In Hidden Cat',
            product_brand='Acme',
            product_price=Decimal('9999.00'),
            product_stock=10,
            is_active=True,
            product_category=self.cat_inactive,
        )

    def test_cart_url_resolution(self):
        cases = [
            ('cart_detail', [], '/cart/', cart_detail_view),
            ('cart_add', [self.phone.product_id], f'/cart/add/{self.phone.product_id}/', cart_add_view),
            ('cart_update', [1], '/cart/items/1/update/', cart_update_view),
            ('cart_remove', [1], '/cart/items/1/remove/', cart_remove_view),
        ]
        for name, args, expected_path, expected_view in cases:
            url = reverse(name, args=args)
            self.assertEqual(url, expected_path)
            self.assertEqual(resolve(url).func, expected_view)

    def test_cart_item_db_constraints(self):
        cart = Cart.objects.create(user_id=self.customer1)
        Cart_item.objects.create(cart=cart, cart_product=self.phone, quantity=1)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Cart_item.objects.create(cart=cart, cart_product=self.phone, quantity=2)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Cart_item.objects.create(cart=cart, cart_product=self.bulk_item, quantity=0)

    def test_cart_rbac_and_http_methods(self):
        cart_url = reverse('cart_detail')
        add_url = reverse('cart_add', args=[self.phone.product_id])
        login_url = reverse('login_views')

        # Anonymous user redirected to login with ?next=
        anon_resp = self.client.get(cart_url)
        self.assertRedirects(anon_resp, f'{login_url}?next={cart_url}')

        # Staff user redirected to admin dashboard
        self.client.force_login(self.staff_user)
        staff_get = self.client.get(cart_url)
        self.assertRedirects(staff_get, reverse('admin_dashboard'))
        staff_post = self.client.post(add_url, {'quantity': 1})
        self.assertRedirects(staff_post, reverse('admin_dashboard'))
        self.assertEqual(Cart_item.objects.count(), 0)

        # GET rejected with 405 on all mutation endpoints for authenticated customer
        self.client.force_login(self.customer1)
        self.assertEqual(self.client.get(add_url).status_code, 405)
        self.assertEqual(self.client.get(reverse('cart_update', args=[1])).status_code, 405)
        self.assertEqual(self.client.get(reverse('cart_remove', args=[1])).status_code, 405)

    def test_cart_csrf_enforcement(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.customer1)
        resp = csrf_client.post(
            reverse('cart_add', args=[self.phone.product_id]),
            {'quantity': 1},
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(Cart_item.objects.count(), 0)

    def test_add_merge_update_remove_and_server_side_pricing(self):
        self.client.force_login(self.customer1)
        add_url = reverse('cart_add', args=[self.phone.product_id])

        # Add with tampered price field -> server ignores price completely
        resp = self.client.post(add_url, {'quantity': 2, 'price': '1.00'})
        self.assertRedirects(resp, reverse('cart_detail'))
        self.assertEqual(get_cart_item_count(self.customer1), 2)

        # Duplicate add merges quantity (2 + 2 = 4)
        self.client.post(add_url, {'quantity': 2})
        self.assertEqual(Cart_item.objects.filter(cart__user_id=self.customer1).count(), 1)
        item = Cart_item.objects.get(cart__user_id=self.customer1, cart_product=self.phone)
        self.assertEqual(item.quantity, 4)

        # Cart page computes live server total (4 * 29999 = 119996)
        cart_resp = self.client.get(reverse('cart_detail'))
        self.assertEqual(cart_resp.status_code, 200)
        self.assertEqual(cart_resp.context['grand_total'], Decimal('119996.00'))
        self.assertTrue(cart_resp.context['can_checkout'])
        self.assertContains(cart_resp, '₹1,19,996')

        # Adding 2 more exceeds stock (5) -> rejected, quantity stays 4
        self.client.post(add_url, {'quantity': 2})
        item.refresh_from_db()
        self.assertEqual(item.quantity, 4)

        # Update quantity to 3
        upd_url = reverse('cart_update', args=[item.cart_item_id])
        self.client.post(upd_url, {'quantity': 3})
        item.refresh_from_db()
        self.assertEqual(item.quantity, 3)

        # Update quantity to 0 removes the line
        self.client.post(upd_url, {'quantity': 0})
        self.assertFalse(Cart_item.objects.filter(cart_item_id=item.cart_item_id).exists())

        # Re-add and remove explicitly
        self.client.post(add_url, {'quantity': 1})
        item2 = Cart_item.objects.get(cart__user_id=self.customer1, cart_product=self.phone)
        rm_resp = self.client.post(reverse('cart_remove', args=[item2.cart_item_id]))
        self.assertRedirects(rm_resp, reverse('cart_detail'))
        self.assertEqual(Cart_item.objects.count(), 0)

    def test_add_rejects_oos_inactive_and_over_limit(self):
        self.client.force_login(self.customer1)

        # Out-of-stock rejected
        self.client.post(reverse('cart_add', args=[self.oos_product.product_id]), {'quantity': 1})
        # Inactive product rejected
        self.client.post(reverse('cart_add', args=[self.inactive_product.product_id]), {'quantity': 1})
        # Active product in inactive category rejected
        self.client.post(reverse('cart_add', args=[self.inactive_cat_product.product_id]), {'quantity': 1})
        # Over per-line cap (10) rejected
        self.client.post(reverse('cart_add', args=[self.bulk_item.product_id]), {'quantity': 11})

        self.assertEqual(Cart_item.objects.count(), 0)

    def test_cart_add_safe_next_redirect_prevents_open_redirect(self):
        self.client.force_login(self.customer1)
        detail_url = reverse('shop_product_detail', args=[self.phone.product_id])

        resp_safe = self.client.post(
            reverse('cart_add', args=[self.phone.product_id]),
            {'quantity': 1, 'next': detail_url},
        )
        self.assertRedirects(resp_safe, detail_url)

        resp_evil = self.client.post(
            reverse('cart_add', args=[self.phone.product_id]),
            {'quantity': 1, 'next': 'https://evil.example.com/phish'},
        )
        self.assertRedirects(resp_evil, reverse('cart_detail'))

    def test_cart_idor_protection(self):
        item, _, _ = add_to_cart(self.customer1, self.phone.product_id, 2)

        # Customer 2 cannot update or remove Customer 1's cart item
        self.client.force_login(self.customer2)
        upd_resp = self.client.post(
            reverse('cart_update', args=[item.cart_item_id]),
            {'quantity': 1},
        )
        self.assertEqual(upd_resp.status_code, 404)

        rm_resp = self.client.post(reverse('cart_remove', args=[item.cart_item_id]))
        self.assertEqual(rm_resp.status_code, 404)

        item.refresh_from_db()
        self.assertEqual(item.quantity, 2)

    def test_cart_flags_unavailable_and_insufficient_stock(self):
        add_to_cart(self.customer1, self.phone.product_id, 4)

        # Admin reduces stock below cart quantity -> flagged as insufficient stock
        self.phone.product_stock = 2
        self.phone.save(update_fields=['product_stock'])
        data = build_cart_view(self.customer1)
        self.assertTrue(data['has_blocking_issues'])
        self.assertFalse(data['can_checkout'])
        self.assertTrue(data['lines'][0]['is_insufficient_stock'])

        # Admin deactivates category -> flagged as unavailable
        self.cat_active.is_active = False
        self.cat_active.save(update_fields=['is_active'])
        data_unavail = build_cart_view(self.customer1)
        self.assertTrue(data_unavail['has_blocking_issues'])
        self.assertFalse(data_unavail['can_checkout'])
        self.assertTrue(data_unavail['lines'][0]['is_unavailable'])
