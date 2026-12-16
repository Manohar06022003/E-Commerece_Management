from decimal import Decimal
import io
import json
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import Address
from ECM_app.templatetags.currency_filters import format_inr
from orders.models import Order, Order_item
from payments.models import Payment
from products.models import Category, Product

User = get_user_model()


class CurrencyFilterTests(TestCase):
    def test_format_inr(self):
        self.assertEqual(format_inr(0), '₹0')
        self.assertEqual(format_inr(2500), '₹2,500')
        self.assertEqual(format_inr(Decimal('1250000.00')), '₹12,50,000')
        self.assertEqual(format_inr(Decimal('1234.50')), '₹1,234.50')
        self.assertEqual(format_inr(-1200), '-₹1,200')


class AdminDashboardTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_user(
            username='admin_user',
            email='admin@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        self.customer1 = User.objects.create_user(
            username='Arun',
            email='arun@example.com',
            password='StrongPassword123!',
            phone_number='9876543210',
        )
        self.customer2 = User.objects.create_user(
            username='Priya',
            email='priya@example.com',
            password='StrongPassword123!',
            phone_number='9876543211',
        )

        self.address1 = Address.objects.create(
            user=self.customer1,
            address_type='HOME',
            door_no='12A',
            street='MG Road',
            city='Chennai',
            state='Tamil Nadu',
            pincode='600001',
            is_default=True,
        )
        self.address2 = Address.objects.create(
            user=self.customer2,
            address_type='WORK',
            door_no='45',
            street='Brigade Road',
            city='Bengaluru',
            state='Karnataka',
            pincode='560001',
            is_default=True,
        )

        self.cat_electronics = Category.objects.create(
            category_name='Electronics',
            category_description='Devices and accessories',
        )
        self.cat_peripherals = Category.objects.create(
            category_name='Peripherals',
            category_description='Input and audio gear',
        )

        self.laptop = Product.objects.create(
            product_name='Laptop',
            product_brand='Dell',
            product_price=Decimal('50000.00'),
            product_stock=25,
            product_category=self.cat_electronics,
        )
        self.headphones = Product.objects.create(
            product_name='Headphones',
            product_brand='Sony',
            product_price=Decimal('2000.00'),
            product_stock=5,  # Low stock (<= 10)
            product_category=self.cat_peripherals,
        )
        self.keyboard = Product.objects.create(
            product_name='Keyboard',
            product_brand='Logitech',
            product_price=Decimal('1500.00'),
            product_stock=0,  # Low / out of stock
            product_category=self.cat_peripherals,
        )
        self.inactive_product = Product.objects.create(
            product_name='Old Mouse',
            product_brand='Generic',
            product_price=Decimal('500.00'),
            product_stock=3,
            is_active=False,
            product_category=self.cat_peripherals,
        )

        self.order_delivered = Order.objects.create(
            user=self.customer1,
            total_amount=Decimal('54000.00'),
            shipping_address=self.address1,
            order_status='DELIVERED',
        )
        self.order_pending = Order.objects.create(
            user=self.customer2,
            total_amount=Decimal('1500.00'),
            shipping_address=self.address2,
            order_status='PENDING',
        )
        self.order_cancelled = Order.objects.create(
            user=self.customer2,
            total_amount=Decimal('2000.00'),
            shipping_address=self.address2,
            order_status='CANCELLED',
        )

        Order_item.objects.create(
            Order=self.order_delivered,
            product=self.laptop,
            quantity=1,
            price=Decimal('50000.00'),
            subtotal=Decimal('50000.00'),
        )
        Order_item.objects.create(
            Order=self.order_delivered,
            product=self.headphones,
            quantity=2,
            price=Decimal('2000.00'),
            subtotal=Decimal('4000.00'),
        )
        Order_item.objects.create(
            Order=self.order_pending,
            product=self.keyboard,
            quantity=1,
            price=Decimal('1500.00'),
            subtotal=Decimal('1500.00'),
        )
        Order_item.objects.create(
            Order=self.order_cancelled,
            product=self.headphones,
            quantity=10,
            price=Decimal('2000.00'),
            subtotal=Decimal('20000.00'),
        )

        Payment.objects.create(
            order=self.order_delivered,
            payment_method='UPI',
            amount=Decimal('54000.00'),
            payment_status='SUCCESS',
            transaction_id='TXN-DEL-1001',
        )
        Payment.objects.create(
            order=self.order_pending,
            payment_method='COD',
            amount=Decimal('1500.00'),
            payment_status='PENDING',
            transaction_id='TXN-PEN-1002',
        )

    def test_access_control_and_dashboard_routing(self):
        response = self.client.get(reverse('admin_dashboard'))
        self.assertRedirects(response, f"{reverse('login_views')}?next={reverse('admin_dashboard')}")

        self.client.force_login(self.customer1)
        customer_resp = self.client.get(reverse('dashboard'))
        self.assertEqual(customer_resp.status_code, 200)
        self.assertTemplateUsed(customer_resp, 'customer_dashboard.html')

        blocked_resp = self.client.get(reverse('admin_dashboard'))
        self.assertRedirects(blocked_resp, reverse('dashboard'))

        self.client.force_login(self.admin_user)
        admin_redirect = self.client.get(reverse('dashboard'))
        self.assertRedirects(admin_redirect, reverse('admin_dashboard'))

    def test_admin_dashboard_database_metrics_and_charts(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(response.status_code, 200)

        metrics = response.context['metrics']
        self.assertEqual(metrics['total_revenue'], Decimal('54000.00'))
        self.assertEqual(metrics['total_orders'], 3)
        self.assertEqual(metrics['total_customers'], 2)
        self.assertEqual(metrics['total_products'], 3)
        self.assertEqual(metrics['pending_orders'], 1)
        self.assertEqual(metrics['low_stock_products'], 2)

        revenue_chart = response.context['revenue_chart_data']
        self.assertIn('daily', revenue_chart)
        self.assertIn('weekly', revenue_chart)
        self.assertIn('monthly', revenue_chart)
        self.assertIn('yearly', revenue_chart)
        self.assertEqual(sum(revenue_chart['daily']['values']), 54000.0)
        self.assertEqual(sum(revenue_chart['monthly']['values']), 54000.0)
        self.assertEqual(sum(revenue_chart['yearly']['values']), 54000.0)

        order_analytics = response.context['order_analytics_data']
        counts_by_label = dict(zip(order_analytics['labels'], order_analytics['values']))
        self.assertEqual(counts_by_label['Pending'], 1)
        self.assertEqual(counts_by_label['Delivered'], 1)
        self.assertEqual(counts_by_label['Cancelled'], 1)

        top_products = response.context['top_products']
        self.assertEqual(top_products[0]['product__product_name'], 'Headphones')
        self.assertEqual(top_products[0]['units_sold'], 2)
        self.assertEqual(top_products[1]['product__product_name'], 'Laptop')

        self.assertContains(response, '₹54,000')
        self.assertContains(response, f'#{self.order_delivered.order_id}')
        self.assertContains(response, reverse('admin_order_detail', args=[self.order_delivered.order_id]))
        self.assertContains(response, 'Chart.js')

    def test_admin_sidebar_management_sections(self):
        self.client.force_login(self.admin_user)

        for url_name in [
            'admin_products',
            'admin_categories',
            'admin_orders',
            'admin_customers',
            'admin_payments',
            'admin_inventory',
            'admin_reports',
            'admin_settings',
        ]:
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200, msg=f'{url_name} did not return 200')

        # Add & delete standalone product (with 2 valid images under temp MEDIA_ROOT)
        def _make_img(filename):
            buf = io.BytesIO()
            Image.new('RGB', (32, 32), (37, 99, 235)).save(buf, format='PNG')
            return SimpleUploadedFile(filename, buf.getvalue(), content_type='image/png')

        with tempfile.TemporaryDirectory() as temp_media:
            with override_settings(MEDIA_ROOT=temp_media):
                create_prod = self.client.post(
                    reverse('admin_products'),
                    {
                        'product_name': 'USB-C Hub',
                        'product_brand': 'Anker',
                        'product_category': self.cat_peripherals.category_id,
                        'product_price': '2499.00',
                        'product_stock': 15,
                        'product_description': 'Multi-port adapter',
                        'is_active': True,
                        'images': [_make_img('hub1.png'), _make_img('hub2.png')],
                        'primary_image': 'new:0',
                    },
                )
                self.assertRedirects(create_prod, reverse('admin_products'))
                created_product = Product.objects.get(product_name='USB-C Hub')

                delete_prod = self.client.post(reverse('admin_product_delete', args=[created_product.product_id]))
                self.assertRedirects(delete_prod, reverse('admin_products'))
                self.assertFalse(Product.objects.filter(product_id=created_product.product_id).exists())

        # Protected product falls back to inactive
        protected_del = self.client.post(reverse('admin_product_delete', args=[self.laptop.product_id]))
        self.assertRedirects(protected_del, reverse('admin_products'))
        self.laptop.refresh_from_db()
        self.assertFalse(self.laptop.is_active)

        # Update order status
        order_detail_url = reverse('admin_order_detail', args=[self.order_pending.order_id])
        status_resp = self.client.post(order_detail_url, {'order_status': 'SHIPPED'})
        self.assertRedirects(status_resp, order_detail_url)
        self.order_pending.refresh_from_db()
        self.assertEqual(self.order_pending.order_status, 'SHIPPED')

        # Update inventory stock
        inv_resp = self.client.post(
            reverse('admin_inventory'),
            {'product_id': self.keyboard.product_id, 'product_stock': 40},
        )
        self.assertRedirects(inv_resp, reverse('admin_inventory'))
        self.keyboard.refresh_from_db()
        self.assertEqual(self.keyboard.product_stock, 40)

        # Update low-stock threshold in settings
        settings_resp = self.client.post(
            reverse('admin_settings'),
            {'action': 'system', 'low_stock_threshold': 2},
        )
        self.assertRedirects(settings_resp, reverse('admin_settings'))
        self.assertEqual(self.client.session['low_stock_threshold'], 2)

        # CSV export
        csv_resp = self.client.get(reverse('admin_reports_export_csv'))
        self.assertEqual(csv_resp.status_code, 200)
        self.assertEqual(csv_resp['Content-Type'], 'text/csv')
        self.assertIn('Arun', csv_resp.content.decode('utf-8'))
