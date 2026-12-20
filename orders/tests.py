from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.http import HttpResponse
from django.test import TestCase, override_settings
from django.urls import path, resolve, reverse

from accounts.models import Address
from ECM_project import urls as project_urls
from payments.models import Payment
from products.models import Category, Product

from .forms import OrderStatusForm
from .models import Order, Order_item
from .services import get_filtered_orders, get_order_detail_context_data
from .views import admin_order_detail_view, admin_orders_view

User = get_user_model()


def _dummy_view(request):
    return HttpResponse('ok')


urlpatterns = [
    *project_urls.urlpatterns,
    path('test-login/', _dummy_view, name='login_views'),
    path('test-dashboard/', _dummy_view, name='dashboard'),
]


class OrdersAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = User.objects.create_user(
            username='orders_admin',
            email='orders_admin@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.super_user = User.objects.create_superuser(
            username='orders_super',
            email='orders_super@example.com',
            password='StrongPassword123!',
        )
        cls.customer1 = User.objects.create_user(
            username='ArunKumar',
            email='arun.kumar@example.com',
            password='StrongPassword123!',
            phone_number='9876543210',
        )
        cls.customer2 = User.objects.create_user(
            username='PriyaSharma',
            email='priya.sharma@example.com',
            password='StrongPassword123!',
            phone_number=None,
        )

        cls.address1 = Address.objects.create(
            user=cls.customer1,
            address_type='HOME',
            door_no='12A',
            street='MG Road',
            city='Chennai',
            state='Tamil Nadu',
            pincode='600001',
            is_default=True,
        )
        cls.address2 = Address.objects.create(
            user=cls.customer2,
            address_type='WORK',
            door_no='45B',
            street='Brigade Road',
            city='Bengaluru',
            state='Karnataka',
            pincode='560001',
            is_default=True,
        )

        cls.category = Category.objects.create(
            category_name='Electronics',
            category_description='Computers and audio gear',
        )
        cls.laptop = Product.objects.create(
            product_name='Ultrabook Pro',
            product_brand='Dell',
            product_price=Decimal('50000.00'),
            product_stock=15,
            product_category=cls.category,
        )
        cls.headphones = Product.objects.create(
            product_name='Studio Headphones',
            product_brand='Sony',
            product_price=Decimal('2000.00'),
            product_stock=10,
            product_category=cls.category,
        )

    def setUp(self):

        self.order_delivered = Order.objects.create(
            user=self.customer1,
            total_amount=Decimal('54000.00'),
            shipping_address=self.address1,
            order_status='DELIVERED',
        )
        self.order_pending = Order.objects.create(
            user=self.customer2,
            total_amount=Decimal('2000.00'),
            shipping_address=self.address2,
            order_status='PENDING',
        )
        self.order_cancelled = Order.objects.create(
            user=self.customer2,
            total_amount=Decimal('5000.00'),
            shipping_address=self.address2,
            order_status='CANCELLED',
        )

        self.item_laptop = Order_item.objects.create(
            Order=self.order_delivered,
            product=self.laptop,
            quantity=1,
            price=Decimal('50000.00'),
            subtotal=Decimal('50000.00'),
        )
        self.item_headphones = Order_item.objects.create(
            Order=self.order_delivered,
            product=self.headphones,
            quantity=2,
            price=Decimal('2000.00'),
            subtotal=Decimal('4000.00'),
        )

        self.payment_failed = Payment.objects.create(
            order=self.order_delivered,
            payment_method='CARD',
            amount=Decimal('54000.00'),
            payment_status='FAILED',
            transaction_id='TXN-FAIL-1000',
        )
        self.payment_success = Payment.objects.create(
            order=self.order_delivered,
            payment_method='UPI',
            amount=Decimal('54000.00'),
            payment_status='SUCCESS',
            transaction_id='TXN-OK-1001',
        )

    def test_url_resolution_preserves_paths_and_views(self):
        cases = [
            ('admin_orders', [], '/admin-dashboard/orders/', admin_orders_view),
            (
                'admin_order_detail',
                [self.order_delivered.order_id],
                f'/admin-dashboard/orders/{self.order_delivered.order_id}/',
                admin_order_detail_view,
            ),
        ]
        for name, args, expected_path, expected_view in cases:
            url = reverse(name, args=args)
            self.assertEqual(url, expected_path)
            self.assertEqual(resolve(url).func, expected_view)

    def test_order_status_form_validation(self):
        for status_code, _ in Order.ORDER_STATUS:
            form = OrderStatusForm(data={'order_status': status_code})
            self.assertTrue(form.is_valid(), msg=f'Status {status_code} should be valid')

        invalid_form = OrderStatusForm(data={'order_status': 'INVALID_STATUS'})
        self.assertFalse(invalid_form.is_valid())
        self.assertIn('order_status', invalid_form.errors)

        empty_form = OrderStatusForm(data={'order_status': ''})
        self.assertFalse(empty_form.is_valid())
        self.assertIn('order_status', empty_form.errors)

        self.assertEqual(
            OrderStatusForm().fields['order_status'].widget.attrs.get('class'),
            'form-select',
        )

    def test_order_status_filtering(self):
        orders_qs, normalized = get_filtered_orders(status_filter='PENDING')
        self.assertEqual(normalized, 'PENDING')
        self.assertEqual(list(orders_qs), [self.order_pending])

        all_qs, invalid_normalized = get_filtered_orders(status_filter='NOT_A_STATUS')
        self.assertEqual(invalid_normalized, '')
        self.assertEqual(all_qs.count(), 3)

        self.client.force_login(self.admin_user)

        resp_all = self.client.get(reverse('admin_orders'))
        self.assertEqual(resp_all.status_code, 200)
        self.assertTemplateUsed(resp_all, 'admin/orders.html')
        self.assertEqual(resp_all.context['active_menu'], 'orders')
        self.assertEqual(resp_all.context['status_filter'], '')
        self.assertEqual(resp_all.context['orders'].count(), 3)

        resp_pending = self.client.get(reverse('admin_orders'), {'status': 'pending'})
        self.assertEqual(resp_pending.status_code, 200)
        self.assertEqual(resp_pending.context['status_filter'], 'PENDING')
        self.assertEqual(list(resp_pending.context['orders']), [self.order_pending])

        resp_invalid = self.client.get(reverse('admin_orders'), {'status': 'bogus'})
        self.assertEqual(resp_invalid.status_code, 200)
        self.assertEqual(resp_invalid.context['status_filter'], '')
        self.assertEqual(resp_invalid.context['orders'].count(), 3)

    def test_order_search(self):
        self.client.force_login(self.admin_user)

        # Search by customer username
        resp_user = self.client.get(reverse('admin_orders'), {'q': 'arunkumar'})
        self.assertEqual(list(resp_user.context['orders']), [self.order_delivered])

        # Search by customer email
        resp_email = self.client.get(reverse('admin_orders'), {'q': 'priya.sharma@example.com'})
        self.assertEqual(
            set(resp_email.context['orders'].values_list('order_id', flat=True)),
            {self.order_pending.order_id, self.order_cancelled.order_id},
        )

        # Search by shipping city
        resp_city = self.client.get(reverse('admin_orders'), {'q': 'Chennai'})
        self.assertEqual(list(resp_city.context['orders']), [self.order_delivered])

        # Search by order ID with and without leading '#'
        resp_id = self.client.get(reverse('admin_orders'), {'q': str(self.order_pending.order_id)})
        self.assertEqual(list(resp_id.context['orders']), [self.order_pending])

        resp_hash_id = self.client.get(reverse('admin_orders'), {'q': f'#{self.order_cancelled.order_id}'})
        self.assertEqual(list(resp_hash_id.context['orders']), [self.order_cancelled])

        # Combined status + search query
        resp_combined = self.client.get(
            reverse('admin_orders'),
            {'status': 'CANCELLED', 'q': 'Bengaluru'},
        )
        self.assertEqual(list(resp_combined.context['orders']), [self.order_cancelled])

        # No matches empty state
        resp_none = self.client.get(reverse('admin_orders'), {'q': 'NonExistentQuery999'})
        self.assertEqual(resp_none.context['orders'].count(), 0)
        self.assertContains(resp_none, 'No orders found matching the selected filters.')

    def test_order_detail_context(self):
        items, payments = get_order_detail_context_data(self.order_delivered)
        self.assertEqual(items.count(), 2)
        self.assertEqual(payments.count(), 2)

        self.client.force_login(self.admin_user)
        url = reverse('admin_order_detail', args=[self.order_delivered.order_id])
        resp = self.client.get(url)

        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'admin/order_detail.html')
        self.assertEqual(resp.context['active_menu'], 'orders')
        self.assertEqual(resp.context['page_title'], f'Order #{self.order_delivered.order_id}')
        self.assertIn(self.customer1.username, resp.context['page_subtitle'])
        self.assertEqual(resp.context['order'], self.order_delivered)
        self.assertEqual(resp.context['items'].count(), 2)
        self.assertEqual(resp.context['payments'].count(), 2)
        self.assertIsInstance(resp.context['form'], OrderStatusForm)
        self.assertEqual(resp.context['form'].instance, self.order_delivered)

        # Missing order returns 404
        missing_resp = self.client.get(reverse('admin_order_detail', args=[999999]))
        self.assertEqual(missing_resp.status_code, 404)

    @override_settings(ROOT_URLCONF=__name__)
    def test_admin_only_access_restrictions(self):
        orders_url = reverse('admin_orders')
        detail_url = reverse('admin_order_detail', args=[self.order_pending.order_id])
        login_url = reverse('login_views')
        dashboard_url = reverse('dashboard')

        # Anonymous user is redirected to login
        anon_orders = self.client.get(orders_url)
        self.assertRedirects(anon_orders, f'{login_url}?next={orders_url}')

        anon_detail = self.client.get(detail_url)
        self.assertRedirects(anon_detail, f'{login_url}?next={detail_url}')

        anon_post = self.client.post(detail_url, {'order_status': 'DELIVERED'})
        self.assertRedirects(anon_post, f'{login_url}?next={detail_url}')
        self.order_pending.refresh_from_db()
        self.assertEqual(self.order_pending.order_status, 'PENDING')

        # Non-staff customer is redirected to dashboard and cannot update status
        self.client.force_login(self.customer1)
        cust_orders = self.client.get(orders_url, follow=True)
        self.assertRedirects(cust_orders, dashboard_url)
        messages_list = [str(m) for m in get_messages(cust_orders.wsgi_request)]
        self.assertIn('Administrator access is required to view that page.', messages_list)

        cust_detail = self.client.get(detail_url)
        self.assertRedirects(cust_detail, dashboard_url)

        cust_post = self.client.post(detail_url, {'order_status': 'DELIVERED'})
        self.assertRedirects(cust_post, dashboard_url)
        self.order_pending.refresh_from_db()
        self.assertEqual(self.order_pending.order_status, 'PENDING')

        # Staff user is permitted
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(orders_url).status_code, 200)
        self.assertEqual(self.client.get(detail_url).status_code, 200)

        # Superuser is permitted
        self.client.force_login(self.super_user)
        self.assertEqual(self.client.get(orders_url).status_code, 200)
        self.assertEqual(self.client.get(detail_url).status_code, 200)

    def test_order_status_updates(self):
        self.client.force_login(self.admin_user)
        detail_url = reverse('admin_order_detail', args=[self.order_pending.order_id])

        # Valid status transition
        resp = self.client.post(detail_url, {'order_status': 'SHIPPED'}, follow=True)
        self.assertRedirects(resp, detail_url)
        self.order_pending.refresh_from_db()
        self.assertEqual(self.order_pending.order_status, 'SHIPPED')
        messages_list = [str(m) for m in resp.context['messages']]
        self.assertIn(
            f'Order #{self.order_pending.order_id} status updated to Shipped.',
            messages_list,
        )

        # Invalid status submission does not update DB
        bad_resp = self.client.post(detail_url, {'order_status': 'NOT_VALID'})
        self.assertEqual(bad_resp.status_code, 200)
        self.assertTemplateUsed(bad_resp, 'admin/order_detail.html')
        self.assertFalse(bad_resp.context['form'].is_valid())
        self.order_pending.refresh_from_db()
        self.assertEqual(self.order_pending.order_status, 'SHIPPED')

    def test_customer_shipping_and_payment_information_rendered(self):
        self.client.force_login(self.admin_user)

        # Orders list view displays customer, shipping city/state, amount, and detail link
        list_resp = self.client.get(reverse('admin_orders'))
        self.assertContains(list_resp, f'#{self.order_delivered.order_id}')
        self.assertContains(list_resp, 'ArunKumar')
        self.assertContains(list_resp, 'arun.kumar@example.com')
        self.assertContains(list_resp, 'Chennai, Tamil Nadu')
        self.assertContains(list_resp, '₹54,000')
        self.assertContains(
            list_resp,
            reverse('admin_order_detail', args=[self.order_delivered.order_id]),
        )

        # Order detail view displays items, customer info, shipping address, and payments
        detail_resp = self.client.get(
            reverse('admin_order_detail', args=[self.order_delivered.order_id])
        )
        # Items
        self.assertContains(detail_resp, 'Ultrabook Pro')
        self.assertContains(detail_resp, 'Studio Headphones')
        self.assertContains(detail_resp, 'Electronics')
        self.assertContains(detail_resp, 'Dell')
        self.assertContains(detail_resp, 'Sony')
        self.assertContains(detail_resp, '₹50,000')
        self.assertContains(detail_resp, '₹4,000')
        self.assertContains(detail_resp, '₹54,000')

        # Customer info
        self.assertContains(detail_resp, 'ArunKumar')
        self.assertContains(detail_resp, 'arun.kumar@example.com')
        self.assertContains(detail_resp, '9876543210')

        # Shipping address
        self.assertContains(detail_resp, 'HOME')
        self.assertContains(detail_resp, '12A, MG Road')
        self.assertContains(detail_resp, 'Chennai, Tamil Nadu')
        self.assertContains(detail_resp, 'PIN: 600001')

        # Payment transactions
        self.assertContains(detail_resp, f'#{self.payment_success.payment_id}')
        self.assertContains(detail_resp, 'UPI')
        self.assertContains(detail_resp, 'TXN-OK-1001')
        self.assertContains(detail_resp, 'Success')
        self.assertContains(detail_resp, f'#{self.payment_failed.payment_id}')
        self.assertContains(detail_resp, 'Card')
        self.assertContains(detail_resp, 'TXN-FAIL-1000')
        self.assertContains(detail_resp, 'Failed')

        # Order without items, payments, or customer phone number renders fallbacks cleanly
        empty_detail_resp = self.client.get(
            reverse('admin_order_detail', args=[self.order_pending.order_id])
        )
        self.assertContains(empty_detail_resp, 'No line items recorded for this order.')
        self.assertContains(empty_detail_resp, 'No payment records associated with this order yet.')
        self.assertContains(empty_detail_resp, 'No phone number')
        self.assertContains(empty_detail_resp, 'WORK')
        self.assertContains(empty_detail_resp, '45B, Brigade Road')
        self.assertContains(empty_detail_resp, 'Bengaluru, Karnataka')
        self.assertContains(empty_detail_resp, 'PIN: 560001')



class CustomerCheckoutAndOrdersViewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            username='cust_ord_staff',
            email='cust_ord_staff@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.customer1 = User.objects.create_user(
            username='cust_ord_c1',
            email='cust_ord_c1@example.com',
            password='StrongPassword123!',
            phone_number='9876543210',
        )
        cls.customer2 = User.objects.create_user(
            username='cust_ord_c2',
            email='cust_ord_c2@example.com',
            password='StrongPassword123!',
            phone_number='9876543211',
        )
        cls.addr1 = Address.objects.create(
            user=cls.customer1,
            address_type='HOME',
            door_no='12A',
            street='MG Road',
            city='Chennai',
            state='Tamil Nadu',
            pincode='600001',
            is_default=True,
        )
        cls.category = Category.objects.create(
            category_name='Customer Order Cat',
            is_active=True,
        )

    def setUp(self):
        self.product = Product.objects.create(
            product_name='Customer Checkout Keyboard',
            product_brand='Keychron',
            product_price=Decimal('6500.00'),
            product_stock=5,
            is_active=True,
            product_category=self.category,
        )

    def test_customer_orders_and_checkout_rbac(self):
        login_url = reverse('login_views')
        admin_dash = reverse('admin_dashboard')
        for url in (reverse('customer_orders'), reverse('customer_checkout')):
            self.assertRedirects(self.client.get(url), f'{login_url}?next={url}')

        self.client.force_login(self.staff)
        for url in (reverse('customer_orders'), reverse('customer_checkout')):
            self.assertRedirects(self.client.get(url), admin_dash, fetch_redirect_response=False)

    def test_checkout_redirects_on_empty_or_blocked_cart(self):
        from cart.services import add_to_cart

        checkout_url = reverse('customer_checkout')
        cart_url = reverse('cart_detail')
        self.client.force_login(self.customer1)

        # Empty cart redirects to cart
        self.assertRedirects(self.client.get(checkout_url), cart_url)

        # Cart with insufficient stock redirects to cart
        add_to_cart(self.customer1, self.product.product_id, quantity=3)
        self.product.product_stock = 1
        self.product.save(update_fields=['product_stock'])
        self.assertRedirects(self.client.get(checkout_url), cart_url)

    @override_settings(
        RAZORPAY_KEY_ID='rzp_test_html_key',
        RAZORPAY_KEY_SECRET='super_secret_never_in_html',
    )
    def test_checkout_cod_inline_address_orders_list_detail_cancel_and_idor(self):
        from cart.models import Cart_item
        from cart.services import add_to_cart

        add_to_cart(self.customer1, self.product.product_id, quantity=2)
        self.client.force_login(self.customer1)

        # Cart page now enables Proceed to Checkout link
        cart_resp = self.client.get(reverse('cart_detail'))
        self.assertContains(cart_resp, reverse('customer_checkout'))
        self.assertContains(cart_resp, 'Proceed to Checkout')

        # GET checkout renders live summary, Razorpay script, and NEVER exposes secret
        checkout_url = reverse('customer_checkout')
        chk_resp = self.client.get(checkout_url)
        self.assertEqual(chk_resp.status_code, 200)
        self.assertTemplateUsed(chk_resp, 'customer/orders/checkout.html')
        self.assertContains(chk_resp, 'https://checkout.razorpay.com/v1/checkout.js')
        self.assertContains(chk_resp, '₹13,000')
        self.assertNotIn(b'super_secret_never_in_html', chk_resp.content)

        # Inline quick-add address works from checkout page
        inline_resp = self.client.post(
            checkout_url,
            {
                'action': 'add_address',
                'address_type': 'WORK',
                'door_no': '99C',
                'street': 'IT Corridor',
                'city': 'Chennai',
                'state': 'Tamil Nadu',
                'pincode': '600119',
                'is_default': 'on',
            },
        )
        self.assertRedirects(inline_resp, checkout_url)
        new_addr = Address.objects.get(user=self.customer1, door_no='99C')

        # COD checkout places order, deducts stock, creates PENDING COD Payment, clears cart
        cod_resp = self.client.post(
            checkout_url,
            {'address_id': new_addr.address_id, 'payment_method': 'COD'},
            follow=True,
        )
        order = Order.objects.get(user=self.customer1)
        detail_url = reverse('customer_order_detail', args=[order.order_id])
        self.assertRedirects(cod_resp, detail_url)
        self.assertTemplateUsed(cod_resp, 'customer/orders/order_detail.html')
        self.assertEqual(order.total_amount, Decimal('13000.00'))
        self.assertEqual(order.order_status, 'PENDING')
        self.assertEqual(order.payments.filter(payment_method='COD', payment_status='PENDING').count(), 1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.product_stock, 3)
        self.assertEqual(Cart_item.objects.filter(cart__user_id=self.customer1).count(), 0)
        self.assertContains(cod_resp, 'Pay Now with Razorpay')
        self.assertContains(cod_resp, 'Cancel Order')
        self.assertNotIn(b'super_secret_never_in_html', cod_resp.content)

        # Dashboard KPI strip & recent order link wired
        dash_resp = self.client.get(reverse('dashboard'))
        self.assertContains(dash_resp, 'Total Orders')
        self.assertContains(dash_resp, 'Saved Addresses')
        self.assertContains(dash_resp, detail_url)

        # My Orders list & status filter
        orders_url = reverse('customer_orders')
        list_resp = self.client.get(orders_url, {'status': 'PENDING'})
        self.assertEqual(list_resp.status_code, 200)
        self.assertTemplateUsed(list_resp, 'customer/orders/order_list.html')
        self.assertContains(list_resp, f'#{order.order_id}')

        # IDOR: customer2 gets 404 on detail & cancel, and sees 0 orders in My Orders
        cancel_url = reverse('customer_order_cancel', args=[order.order_id])
        self.client.force_login(self.customer2)
        self.assertEqual(self.client.get(detail_url).status_code, 404)
        self.assertEqual(self.client.post(cancel_url).status_code, 404)
        c2_orders = self.client.get(orders_url)
        self.assertNotContains(c2_orders, f'#{order.order_id}')

        # Customer1 cancel GET returns 405; POST cancels order & restores stock
        self.client.force_login(self.customer1)
        self.assertEqual(self.client.get(cancel_url).status_code, 405)
        cancel_resp = self.client.post(cancel_url, follow=True)
        self.assertRedirects(cancel_resp, detail_url)
        order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(order.order_status, 'CANCELLED')
        self.assertEqual(self.product.product_stock, 5)
        self.assertNotContains(cancel_resp, 'Cancel Order')
        self.assertNotContains(cancel_resp, 'Pay Now with Razorpay')
