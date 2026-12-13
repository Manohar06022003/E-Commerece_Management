from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.http import HttpResponse
from django.test import TestCase, override_settings
from django.urls import path, resolve, reverse

from accounts.models import Address
from ECM_project import urls as project_urls
from orders.models import Order

from .forms import PaymentStatusForm
from .models import Payment
from .services import (
    get_filtered_payments,
    get_payment_summary,
    update_payment_status,
)
from .views import admin_payments_view

User = get_user_model()


def _dummy_view(request):
    return HttpResponse('ok')


urlpatterns = [
    *project_urls.urlpatterns,
    path('test-login/', _dummy_view, name='login_views'),
    path('test-dashboard/', _dummy_view, name='dashboard'),
]


class PaymentsAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = User.objects.create_user(
            username='payments_admin',
            email='payments_admin@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.super_user = User.objects.create_superuser(
            username='payments_super',
            email='payments_super@example.com',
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
            phone_number='9876543211',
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

    def setUp(self):
        self.order1 = Order.objects.create(
            user=self.customer1,
            total_amount=Decimal('54000.00'),
            shipping_address=self.address1,
            order_status='DELIVERED',
        )
        self.order2 = Order.objects.create(
            user=self.customer2,
            total_amount=Decimal('2500.00'),
            shipping_address=self.address2,
            order_status='PENDING',
        )
        self.order3 = Order.objects.create(
            user=self.customer2,
            total_amount=Decimal('1800.00'),
            shipping_address=self.address2,
            order_status='CANCELLED',
        )

        self.payment_success = Payment.objects.create(
            order=self.order1,
            payment_method='UPI',
            amount=Decimal('54000.00'),
            payment_status='SUCCESS',
            transaction_id='TXN-UPI-1001',
        )
        self.payment_pending = Payment.objects.create(
            order=self.order2,
            payment_method='COD',
            amount=Decimal('2500.00'),
            payment_status='PENDING',
            transaction_id=None,
        )
        self.payment_failed = Payment.objects.create(
            order=self.order2,
            payment_method='CARD',
            amount=Decimal('2500.00'),
            payment_status='FAILED',
            transaction_id='TXN-CARD-1003',
        )
        self.payment_refunded = Payment.objects.create(
            order=self.order3,
            payment_method='NET_BANKING',
            amount=Decimal('1800.00'),
            payment_status='REFUNDED',
            transaction_id='TXN-NB-1004',
        )

    def test_url_resolution_preserves_path_name_and_view(self):
        url = reverse('admin_payments')
        self.assertEqual(url, '/admin-dashboard/payments/')
        self.assertEqual(resolve(url).func, admin_payments_view)

    def test_payment_status_form_validation(self):
        for status_code, _ in Payment.PAYMENT_STATUS:
            form = PaymentStatusForm(data={'payment_status': status_code})
            self.assertTrue(form.is_valid(), msg=f'Status {status_code} should be valid')

        invalid_form = PaymentStatusForm(data={'payment_status': 'INVALID_STATUS'})
        self.assertFalse(invalid_form.is_valid())
        self.assertIn('payment_status', invalid_form.errors)

        empty_form = PaymentStatusForm(data={'payment_status': ''})
        self.assertFalse(empty_form.is_valid())
        self.assertIn('payment_status', empty_form.errors)

        self.assertEqual(
            PaymentStatusForm().fields['payment_status'].widget.attrs.get('class'),
            'form-select form-select-sm',
        )

    def test_payment_status_filtering(self):
        qs, norm_status, norm_method = get_filtered_payments(status_filter='pending')
        self.assertEqual(norm_status, 'PENDING')
        self.assertEqual(norm_method, '')
        self.assertEqual(list(qs), [self.payment_pending])

        all_qs, bad_status, _ = get_filtered_payments(status_filter='NOT_A_STATUS')
        self.assertEqual(bad_status, '')
        self.assertEqual(all_qs.count(), 4)

        self.client.force_login(self.admin_user)

        resp_all = self.client.get(reverse('admin_payments'))
        self.assertEqual(resp_all.status_code, 200)
        self.assertTemplateUsed(resp_all, 'admin/payments.html')
        self.assertEqual(resp_all.context['active_menu'], 'payments')
        self.assertEqual(resp_all.context['status_filter'], '')
        self.assertEqual(resp_all.context['method_filter'], '')
        self.assertEqual(resp_all.context['payments'].count(), 4)

        resp_success = self.client.get(reverse('admin_payments'), {'status': 'success'})
        self.assertEqual(resp_success.status_code, 200)
        self.assertEqual(resp_success.context['status_filter'], 'SUCCESS')
        self.assertEqual(list(resp_success.context['payments']), [self.payment_success])

        resp_invalid = self.client.get(reverse('admin_payments'), {'status': 'bogus'})
        self.assertEqual(resp_invalid.status_code, 200)
        self.assertEqual(resp_invalid.context['status_filter'], '')
        self.assertEqual(resp_invalid.context['payments'].count(), 4)

    def test_payment_method_filtering(self):
        qs, norm_status, norm_method = get_filtered_payments(method_filter='card')
        self.assertEqual(norm_status, '')
        self.assertEqual(norm_method, 'CARD')
        self.assertEqual(list(qs), [self.payment_failed])

        all_qs, _, bad_method = get_filtered_payments(method_filter='CRYPTO')
        self.assertEqual(bad_method, '')
        self.assertEqual(all_qs.count(), 4)

        self.client.force_login(self.admin_user)

        resp_upi = self.client.get(reverse('admin_payments'), {'method': 'upi'})
        self.assertEqual(resp_upi.status_code, 200)
        self.assertEqual(resp_upi.context['method_filter'], 'UPI')
        self.assertEqual(list(resp_upi.context['payments']), [self.payment_success])

        resp_nb = self.client.get(reverse('admin_payments'), {'method': 'NET_BANKING'})
        self.assertEqual(resp_nb.status_code, 200)
        self.assertEqual(resp_nb.context['method_filter'], 'NET_BANKING')
        self.assertEqual(list(resp_nb.context['payments']), [self.payment_refunded])

        resp_invalid = self.client.get(reverse('admin_payments'), {'method': 'invalid_method'})
        self.assertEqual(resp_invalid.status_code, 200)
        self.assertEqual(resp_invalid.context['method_filter'], '')
        self.assertEqual(resp_invalid.context['payments'].count(), 4)

        # Combined status + method filter
        resp_combined = self.client.get(
            reverse('admin_payments'),
            {'status': 'FAILED', 'method': 'CARD'},
        )
        self.assertEqual(list(resp_combined.context['payments']), [self.payment_failed])

        resp_mismatch = self.client.get(
            reverse('admin_payments'),
            {'status': 'SUCCESS', 'method': 'CARD'},
        )
        self.assertEqual(resp_mismatch.context['payments'].count(), 0)

    def test_payment_search(self):
        self.client.force_login(self.admin_user)

        # Search by transaction ID (partial, case-insensitive)
        resp_txn = self.client.get(reverse('admin_payments'), {'q': 'txn-card-1003'})
        self.assertEqual(list(resp_txn.context['payments']), [self.payment_failed])

        # Search by customer username
        resp_user = self.client.get(reverse('admin_payments'), {'q': 'arunkumar'})
        self.assertEqual(list(resp_user.context['payments']), [self.payment_success])

        # Search by customer email
        resp_email = self.client.get(reverse('admin_payments'), {'q': 'priya.sharma@example.com'})
        self.assertEqual(
            set(resp_email.context['payments'].values_list('payment_id', flat=True)),
            {
                self.payment_pending.payment_id,
                self.payment_failed.payment_id,
                self.payment_refunded.payment_id,
            },
        )

        # Search by payment ID with and without '#'
        resp_pay_id = self.client.get(
            reverse('admin_payments'),
            {'q': str(self.payment_refunded.payment_id)},
        )
        self.assertIn(self.payment_refunded, list(resp_pay_id.context['payments']))

        resp_hash_pay_id = self.client.get(
            reverse('admin_payments'),
            {'q': f'#{self.payment_refunded.payment_id}'},
        )
        self.assertIn(self.payment_refunded, list(resp_hash_pay_id.context['payments']))

        # Search by order ID with and without '#'
        resp_order_id = self.client.get(
            reverse('admin_payments'),
            {'q': str(self.order2.order_id)},
        )
        self.assertEqual(
            set(resp_order_id.context['payments'].values_list('payment_id', flat=True)),
            {self.payment_pending.payment_id, self.payment_failed.payment_id},
        )

        resp_hash_order_id = self.client.get(
            reverse('admin_payments'),
            {'q': f'#{self.order1.order_id}'},
        )
        self.assertIn(self.payment_success, list(resp_hash_order_id.context['payments']))

        # Combined status + method + search query
        resp_all_filters = self.client.get(
            reverse('admin_payments'),
            {'status': 'PENDING', 'method': 'COD', 'q': 'PriyaSharma'},
        )
        self.assertEqual(list(resp_all_filters.context['payments']), [self.payment_pending])

        # Empty search result
        resp_none = self.client.get(reverse('admin_payments'), {'q': 'NonExistentTxn999'})
        self.assertEqual(resp_none.context['payments'].count(), 0)
        self.assertContains(resp_none, 'No payment transactions recorded yet.')

    def test_payment_summary_calculations(self):
        summary = get_payment_summary()
        self.assertEqual(summary['total_success'], Decimal('54000.00'))
        self.assertEqual(summary['total_pending'], Decimal('2500.00'))
        self.assertEqual(summary['success_count'], 1)
        self.assertEqual(summary['failed_count'], 1)

        # Summary stays global even when list view is filtered
        self.client.force_login(self.admin_user)
        resp = self.client.get(reverse('admin_payments'), {'status': 'FAILED'})
        self.assertEqual(resp.context['summary']['total_success'], Decimal('54000.00'))
        self.assertEqual(resp.context['summary']['total_pending'], Decimal('2500.00'))
        self.assertEqual(resp.context['summary']['success_count'], 1)
        self.assertEqual(resp.context['summary']['failed_count'], 1)

        # Empty table summary handles None sums cleanly
        Payment.objects.all().delete()
        empty_summary = get_payment_summary()
        self.assertIsNone(empty_summary['total_success'])
        self.assertIsNone(empty_summary['total_pending'])
        self.assertEqual(empty_summary['success_count'], 0)
        self.assertEqual(empty_summary['failed_count'], 0)

        empty_resp = self.client.get(reverse('admin_payments'))
        self.assertEqual(empty_resp.status_code, 200)
        self.assertContains(empty_resp, 'No payment transactions recorded yet.')

    def test_payment_status_updates(self):
        # Direct service helper test
        updated = update_payment_status(self.payment_failed, 'REFUNDED')
        self.payment_failed.refresh_from_db()
        self.assertEqual(updated.payment_status, 'REFUNDED')
        self.assertEqual(self.payment_failed.payment_status, 'REFUNDED')

        self.client.force_login(self.admin_user)
        payments_url = reverse('admin_payments')

        # Valid status update via POST
        resp = self.client.post(
            payments_url,
            {
                'payment_id': self.payment_pending.payment_id,
                'payment_status': 'SUCCESS',
            },
            follow=True,
        )
        self.assertRedirects(resp, payments_url)
        self.payment_pending.refresh_from_db()
        self.assertEqual(self.payment_pending.payment_status, 'SUCCESS')
        messages_list = [str(m) for m in resp.context['messages']]
        self.assertIn(
            f'Payment #{self.payment_pending.payment_id} updated to Success.',
            messages_list,
        )

        # Lowercase status is normalized and accepted
        resp_lower = self.client.post(
            payments_url,
            {
                'payment_id': self.payment_pending.payment_id,
                'payment_status': 'refunded',
            },
            follow=True,
        )
        self.assertRedirects(resp_lower, payments_url)
        self.payment_pending.refresh_from_db()
        self.assertEqual(self.payment_pending.payment_status, 'REFUNDED')

        # Invalid status does not modify database
        bad_resp = self.client.post(
            payments_url,
            {
                'payment_id': self.payment_pending.payment_id,
                'payment_status': 'INVALID_STATE',
            },
        )
        self.assertEqual(bad_resp.status_code, 200)
        self.assertTemplateUsed(bad_resp, 'admin/payments.html')
        self.payment_pending.refresh_from_db()
        self.assertEqual(self.payment_pending.payment_status, 'REFUNDED')

    def test_invalid_payment_ids(self):
        self.client.force_login(self.admin_user)
        payments_url = reverse('admin_payments')

        # Nonexistent numeric payment ID returns 404
        missing_resp = self.client.post(
            payments_url,
            {'payment_id': '999999', 'payment_status': 'SUCCESS'},
        )
        self.assertEqual(missing_resp.status_code, 404)

        # Non-numeric payment ID is safely ignored without crashing
        non_numeric_resp = self.client.post(
            payments_url,
            {'payment_id': 'not-an-id', 'payment_status': 'SUCCESS'},
        )
        self.assertEqual(non_numeric_resp.status_code, 200)
        self.payment_pending.refresh_from_db()
        self.assertEqual(self.payment_pending.payment_status, 'PENDING')

        # Missing/empty payment ID is safely ignored
        empty_id_resp = self.client.post(
            payments_url,
            {'payment_id': '', 'payment_status': 'SUCCESS'},
        )
        self.assertEqual(empty_id_resp.status_code, 200)
        self.payment_pending.refresh_from_db()
        self.assertEqual(self.payment_pending.payment_status, 'PENDING')

    @override_settings(ROOT_URLCONF=__name__)
    def test_admin_only_access_restrictions(self):
        payments_url = reverse('admin_payments')
        login_url = reverse('login_views')
        dashboard_url = reverse('dashboard')

        # Anonymous user is redirected to login on GET and POST
        anon_get = self.client.get(payments_url)
        self.assertRedirects(anon_get, f'{login_url}?next={payments_url}')

        anon_post = self.client.post(
            payments_url,
            {'payment_id': self.payment_pending.payment_id, 'payment_status': 'SUCCESS'},
        )
        self.assertRedirects(anon_post, f'{login_url}?next={payments_url}')
        self.payment_pending.refresh_from_db()
        self.assertEqual(self.payment_pending.payment_status, 'PENDING')

        # Normal customer is redirected to dashboard with error message and cannot update status
        self.client.force_login(self.customer1)
        cust_get = self.client.get(payments_url, follow=True)
        self.assertRedirects(cust_get, dashboard_url)
        messages_list = [str(m) for m in get_messages(cust_get.wsgi_request)]
        self.assertIn('Administrator access is required to view that page.', messages_list)

        cust_post = self.client.post(
            payments_url,
            {'payment_id': self.payment_pending.payment_id, 'payment_status': 'SUCCESS'},
        )
        self.assertRedirects(cust_post, dashboard_url)
        self.payment_pending.refresh_from_db()
        self.assertEqual(self.payment_pending.payment_status, 'PENDING')

        # Staff user is permitted GET and POST
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(payments_url).status_code, 200)
        staff_post = self.client.post(
            payments_url,
            {'payment_id': self.payment_pending.payment_id, 'payment_status': 'SUCCESS'},
        )
        self.assertRedirects(staff_post, payments_url)
        self.payment_pending.refresh_from_db()
        self.assertEqual(self.payment_pending.payment_status, 'SUCCESS')

        # Superuser is permitted GET and POST
        self.client.force_login(self.super_user)
        self.assertEqual(self.client.get(payments_url).status_code, 200)
        super_post = self.client.post(
            payments_url,
            {'payment_id': self.payment_pending.payment_id, 'payment_status': 'PENDING'},
        )
        self.assertRedirects(super_post, payments_url)
        self.payment_pending.refresh_from_db()
        self.assertEqual(self.payment_pending.payment_status, 'PENDING')

    def test_payment_template_rendering(self):
        self.client.force_login(self.admin_user)
        resp = self.client.get(reverse('admin_payments'))

        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'admin/payments.html')
        self.assertContains(resp, 'Payment Transactions')
        self.assertContains(resp, '4 records')

        # KPI summary cards rendered with INR formatting
        self.assertContains(resp, '₹54,000')
        self.assertContains(resp, '₹2,500')

        # Payment rows, order detail links, methods, transaction IDs, and fallback dash
        self.assertContains(resp, f'#{self.payment_success.payment_id}')
        self.assertContains(resp, reverse('admin_order_detail', args=[self.order1.order_id]))
        self.assertContains(resp, 'ArunKumar')
        self.assertContains(resp, 'UPI')
        self.assertContains(resp, 'TXN-UPI-1001')
        self.assertContains(resp, 'Cash on Delivery')
        self.assertContains(resp, '—')
        self.assertContains(resp, 'Card')
        self.assertContains(resp, 'Net Banking')
        self.assertContains(resp, 'Refunded')
