from decimal import Decimal
import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.test import Client, TestCase, override_settings
from django.urls import path, resolve, reverse

from accounts.models import Address
from ECM_project import urls as project_urls
from orders.models import Order

from .forms import PaymentStatusForm
from .models import Payment
from .services import (
    PaymentConfigurationError,
    PaymentGatewayError,
    PaymentVerificationError,
    create_razorpay_order,
    get_filtered_payments,
    get_payment_summary,
    get_razorpay_client,
    handle_razorpay_payment_failure,
    handle_razorpay_webhook,
    rupees_to_paise,
    update_payment_status,
    verify_razorpay_payment,
)
from .views import (
    admin_payments_view,
    razorpay_create_order_view,
    razorpay_payment_failure_view,
    razorpay_verify_payment_view,
    razorpay_webhook_view,
)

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



TEST_RAZORPAY_SETTINGS = {
    'RAZORPAY_KEY_ID': 'rzp_test_mock_key_id',
    'RAZORPAY_KEY_SECRET': 'super_secret_mock_key_value',
    'RAZORPAY_WEBHOOK_SECRET': 'super_secret_webhook_value',
    'RAZORPAY_CURRENCY': 'INR',
}


def _make_payment_signature(razorpay_order_id, razorpay_payment_id, secret=None):
    secret = secret or TEST_RAZORPAY_SETTINGS['RAZORPAY_KEY_SECRET']
    msg = f'{razorpay_order_id}|{razorpay_payment_id}'.encode('utf-8')
    return hmac.new(secret.encode('utf-8'), msg, hashlib.sha256).hexdigest()


def _make_webhook_signature(raw_body, secret=None):
    secret = secret or TEST_RAZORPAY_SETTINGS['RAZORPAY_WEBHOOK_SECRET']
    if isinstance(raw_body, str):
        raw_body = raw_body.encode('utf-8')
    return hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()


@override_settings(**TEST_RAZORPAY_SETTINGS)
class RazorpayServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer1 = User.objects.create_user(
            username='rzp_customer1',
            email='rzp1@example.com',
            password='StrongPassword123!',
            phone_number='9876543210',
            first_name='Arun',
            last_name='Kumar',
        )
        cls.customer2 = User.objects.create_user(
            username='rzp_customer2',
            email='rzp2@example.com',
            password='StrongPassword123!',
            phone_number='9876543211',
        )
        cls.address1 = Address.objects.create(
            user=cls.customer1,
            address_type='HOME',
            door_no='10A',
            street='Anna Salai',
            city='Chennai',
            state='Tamil Nadu',
            pincode='600002',
            is_default=True,
        )
        cls.address2 = Address.objects.create(
            user=cls.customer2,
            address_type='WORK',
            door_no='22B',
            street='MG Road',
            city='Bengaluru',
            state='Karnataka',
            pincode='560001',
            is_default=True,
        )

    def setUp(self):
        self.pending_order = Order.objects.create(
            user=self.customer1,
            total_amount=Decimal('2500.50'),
            shipping_address=self.address1,
            order_status='PENDING',
        )
        self.other_order = Order.objects.create(
            user=self.customer2,
            total_amount=Decimal('1999.00'),
            shipping_address=self.address2,
            order_status='PENDING',
        )

    def test_rupees_to_paise_conversion_and_validation(self):
        self.assertEqual(rupees_to_paise(Decimal('19.99')), 1999)
        self.assertEqual(rupees_to_paise(Decimal('54000.00')), 5400000)
        self.assertEqual(rupees_to_paise(Decimal('0.01')), 1)
        self.assertEqual(rupees_to_paise(Decimal('2500.50')), 250050)

        for bad_amount in (None, Decimal('0.00'), Decimal('-10.00'), 'not-a-number'):
            with self.assertRaises(ValidationError):
                rupees_to_paise(bad_amount)

    @override_settings(RAZORPAY_KEY_ID='', RAZORPAY_KEY_SECRET='')
    def test_get_razorpay_client_requires_configuration(self):
        with self.assertRaises(PaymentConfigurationError):
            get_razorpay_client()

    @patch('payments.services.get_razorpay_client')
    def test_create_razorpay_order_uses_server_amount_and_creates_pending_payment(
        self, mock_get_client
    ):
        mock_client = MagicMock()
        mock_client.order.create.return_value = {'id': 'order_rzp_1001', 'amount': 250050}
        mock_get_client.return_value = mock_client

        payload = create_razorpay_order(self.customer1, self.pending_order.order_id)

        mock_client.order.create.assert_called_once_with(
            data={
                'amount': 250050,
                'currency': 'INR',
                'receipt': f'order_{self.pending_order.order_id}',
                'notes': {
                    'order_id': str(self.pending_order.order_id),
                    'user_id': str(self.customer1.pk),
                },
            }
        )
        self.assertEqual(payload['razorpay_order_id'], 'order_rzp_1001')
        self.assertEqual(payload['amount'], 250050)
        self.assertEqual(payload['currency'], 'INR')
        self.assertEqual(payload['key_id'], TEST_RAZORPAY_SETTINGS['RAZORPAY_KEY_ID'])
        self.assertNotIn(TEST_RAZORPAY_SETTINGS['RAZORPAY_KEY_SECRET'], json.dumps(payload))

        payment = Payment.objects.get(razorpay_order_id='order_rzp_1001')
        self.assertEqual(payment.order_id, self.pending_order.order_id)
        self.assertEqual(payment.payment_method, 'RAZORPAY')
        self.assertEqual(payment.payment_status, 'PENDING')
        self.assertEqual(payment.amount, Decimal('2500.50'))
        self.assertIsNone(payment.transaction_id)

    @patch('payments.services.get_razorpay_client')
    def test_create_razorpay_order_idempotently_reuses_existing_pending_payment(
        self, mock_get_client
    ):
        mock_client = MagicMock()
        mock_client.order.create.return_value = {'id': 'order_rzp_reuse'}
        mock_get_client.return_value = mock_client

        first = create_razorpay_order(self.customer1, self.pending_order.order_id)
        second = create_razorpay_order(self.customer1, self.pending_order.order_id)

        self.assertEqual(mock_client.order.create.call_count, 1)
        self.assertEqual(first['razorpay_order_id'], second['razorpay_order_id'])
        self.assertEqual(first['payment_id'], second['payment_id'])
        self.assertEqual(Payment.objects.filter(order=self.pending_order).count(), 1)

    @patch('payments.services.get_razorpay_client')
    def test_create_razorpay_order_blocks_unowned_paid_and_non_pending_orders(
        self, mock_get_client
    ):
        # Non-owner gets 404
        with self.assertRaises(Http404):
            create_razorpay_order(self.customer2, self.pending_order.order_id)

        # Cancelled order blocked
        cancelled_order = Order.objects.create(
            user=self.customer1,
            total_amount=Decimal('500.00'),
            shipping_address=self.address1,
            order_status='CANCELLED',
        )
        with self.assertRaises(ValidationError):
            create_razorpay_order(self.customer1, cancelled_order.order_id)

        # Already-paid order blocked
        Payment.objects.create(
            order=self.pending_order,
            payment_method='RAZORPAY',
            amount=self.pending_order.total_amount,
            payment_status='SUCCESS',
            razorpay_order_id='order_already_paid',
            razorpay_payment_id='pay_already_paid',
            transaction_id='pay_already_paid',
        )
        with self.assertRaises(ValidationError):
            create_razorpay_order(self.customer1, self.pending_order.order_id)

        mock_get_client.assert_not_called()

    @patch('payments.services.get_razorpay_client')
    def test_create_razorpay_order_allows_retry_after_failed_attempt(self, mock_get_client):
        Payment.objects.create(
            order=self.pending_order,
            payment_method='RAZORPAY',
            amount=self.pending_order.total_amount,
            payment_status='FAILED',
            razorpay_order_id='order_failed_1',
            failure_reason='Bank declined',
        )
        mock_client = MagicMock()
        mock_client.order.create.return_value = {'id': 'order_retry_2'}
        mock_get_client.return_value = mock_client

        payload = create_razorpay_order(self.customer1, self.pending_order.order_id)
        self.assertEqual(payload['razorpay_order_id'], 'order_retry_2')
        self.assertEqual(Payment.objects.filter(order=self.pending_order).count(), 2)

    @patch('payments.services.get_razorpay_client')
    def test_create_razorpay_order_gateway_error_creates_no_orphan_payment(self, mock_get_client):
        mock_client = MagicMock()
        mock_client.order.create.side_effect = RuntimeError('Gateway timeout')
        mock_get_client.return_value = mock_client

        with self.assertRaises(PaymentGatewayError):
            create_razorpay_order(self.customer1, self.pending_order.order_id)

        self.assertEqual(Payment.objects.filter(order=self.pending_order).count(), 0)

    def test_verify_razorpay_payment_valid_signature_updates_payment_and_order_atomically(self):
        payment = Payment.objects.create(
            order=self.pending_order,
            payment_method='RAZORPAY',
            amount=self.pending_order.total_amount,
            payment_status='PENDING',
            razorpay_order_id='order_valid_1',
        )
        sig = _make_payment_signature('order_valid_1', 'pay_valid_1')

        verified = verify_razorpay_payment(
            user=self.customer1,
            razorpay_order_id='order_valid_1',
            razorpay_payment_id='pay_valid_1',
            razorpay_signature=sig,
        )

        payment.refresh_from_db()
        self.pending_order.refresh_from_db()
        self.assertEqual(verified.pk, payment.pk)
        self.assertEqual(payment.payment_status, 'SUCCESS')
        self.assertEqual(payment.razorpay_payment_id, 'pay_valid_1')
        self.assertEqual(payment.transaction_id, 'pay_valid_1')
        self.assertEqual(payment.razorpay_signature, sig)
        self.assertIsNone(payment.failure_reason)
        self.assertEqual(self.pending_order.order_status, 'CONFIRMED')

    def test_verify_razorpay_payment_invalid_signature_persists_failed_status_before_raising(self):
        payment = Payment.objects.create(
            order=self.pending_order,
            payment_method='RAZORPAY',
            amount=self.pending_order.total_amount,
            payment_status='PENDING',
            razorpay_order_id='order_tampered_1',
        )

        with self.assertRaises(PaymentVerificationError):
            verify_razorpay_payment(
                user=self.customer1,
                razorpay_order_id='order_tampered_1',
                razorpay_payment_id='pay_tampered_1',
                razorpay_signature='0' * 64,
            )

        # FAILED state MUST survive in the database (not rolled back by transaction.atomic)
        payment.refresh_from_db()
        self.pending_order.refresh_from_db()
        self.assertEqual(payment.payment_status, 'FAILED')
        self.assertEqual(payment.failure_reason, 'Signature verification failed.')
        self.assertIsNone(payment.razorpay_payment_id)
        self.assertIsNone(payment.transaction_id)
        self.assertEqual(self.pending_order.order_status, 'PENDING')

    def test_verify_razorpay_payment_idempotency_and_guards(self):
        payment = Payment.objects.create(
            order=self.pending_order,
            payment_method='RAZORPAY',
            amount=self.pending_order.total_amount,
            payment_status='PENDING',
            razorpay_order_id='order_idem_1',
        )
        sig = _make_payment_signature('order_idem_1', 'pay_idem_1')

        # Non-owner gets 404
        with self.assertRaises(Http404):
            verify_razorpay_payment(self.customer2, 'order_idem_1', 'pay_idem_1', sig)

        # Missing fields rejected
        with self.assertRaises(ValidationError):
            verify_razorpay_payment(self.customer1, 'order_idem_1', '', sig)

        # First verification succeeds
        verify_razorpay_payment(self.customer1, 'order_idem_1', 'pay_idem_1', sig)

        # Replay with same payment ID is idempotent
        replayed = verify_razorpay_payment(self.customer1, 'order_idem_1', 'pay_idem_1', sig)
        self.assertEqual(replayed.payment_status, 'SUCCESS')

        # Replay with a different payment ID is rejected
        other_sig = _make_payment_signature('order_idem_1', 'pay_different_2')
        with self.assertRaises(ValidationError):
            verify_razorpay_payment(self.customer1, 'order_idem_1', 'pay_different_2', other_sig)

    def test_verify_razorpay_payment_rolls_back_atomically_on_db_error(self):
        payment = Payment.objects.create(
            order=self.pending_order,
            payment_method='RAZORPAY',
            amount=self.pending_order.total_amount,
            payment_status='PENDING',
            razorpay_order_id='order_atomic_1',
        )
        sig = _make_payment_signature('order_atomic_1', 'pay_atomic_1')

        with patch.object(Order, 'save', side_effect=RuntimeError('Simulated DB crash')):
            with self.assertRaises(RuntimeError):
                verify_razorpay_payment(self.customer1, 'order_atomic_1', 'pay_atomic_1', sig)

        payment.refresh_from_db()
        self.pending_order.refresh_from_db()
        self.assertEqual(payment.payment_status, 'PENDING')
        self.assertIsNone(payment.razorpay_payment_id)
        self.assertEqual(self.pending_order.order_status, 'PENDING')

    def test_handle_razorpay_payment_failure_and_no_downgrade_of_success(self):
        payment = Payment.objects.create(
            order=self.pending_order,
            payment_method='RAZORPAY',
            amount=self.pending_order.total_amount,
            payment_status='PENDING',
            razorpay_order_id='order_fail_1',
        )

        # Non-owner blocked
        with self.assertRaises(Http404):
            handle_razorpay_payment_failure(self.customer2, 'order_fail_1', reason='Cancelled')

        failed = handle_razorpay_payment_failure(
            self.customer1,
            'order_fail_1',
            razorpay_payment_id='pay_fail_1',
            reason='Insufficient funds',
        )
        failed.refresh_from_db()
        self.pending_order.refresh_from_db()
        self.assertEqual(failed.payment_status, 'FAILED')
        self.assertEqual(failed.razorpay_payment_id, 'pay_fail_1')
        self.assertEqual(failed.transaction_id, 'pay_fail_1')
        self.assertEqual(failed.failure_reason, 'Insufficient funds')
        self.assertEqual(self.pending_order.order_status, 'PENDING')

        # Already-SUCCESS payment must never be downgraded
        success_payment = Payment.objects.create(
            order=self.other_order,
            payment_method='RAZORPAY',
            amount=self.other_order.total_amount,
            payment_status='SUCCESS',
            razorpay_order_id='order_success_lock',
            razorpay_payment_id='pay_success_lock',
            transaction_id='pay_success_lock',
        )
        result = handle_razorpay_payment_failure(
            self.customer2,
            'order_success_lock',
            reason='Late modal dismiss',
        )
        success_payment.refresh_from_db()
        self.assertEqual(result.payment_status, 'SUCCESS')
        self.assertEqual(success_payment.payment_status, 'SUCCESS')

    def test_admin_search_and_filter_support_razorpay_fields(self):
        rzp_payment = Payment.objects.create(
            order=self.pending_order,
            payment_method='RAZORPAY',
            amount=self.pending_order.total_amount,
            payment_status='SUCCESS',
            razorpay_order_id='order_search_999',
            razorpay_payment_id='pay_search_888',
            transaction_id='pay_search_888',
        )

        by_method, _, norm_method = get_filtered_payments(method_filter='razorpay')
        self.assertEqual(norm_method, 'RAZORPAY')
        self.assertEqual(list(by_method), [rzp_payment])

        by_rzp_order, _, _ = get_filtered_payments(search_query='order_search_999')
        self.assertEqual(list(by_rzp_order), [rzp_payment])

        by_rzp_pay, _, _ = get_filtered_payments(search_query='pay_search_888')
        self.assertEqual(list(by_rzp_pay), [rzp_payment])


@override_settings(**TEST_RAZORPAY_SETTINGS)
class RazorpayViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff_user = User.objects.create_user(
            username='rzp_view_staff',
            email='rzp_staff@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.customer1 = User.objects.create_user(
            username='rzp_view_cust1',
            email='rzp_vc1@example.com',
            password='StrongPassword123!',
            phone_number='9876543210',
        )
        cls.customer2 = User.objects.create_user(
            username='rzp_view_cust2',
            email='rzp_vc2@example.com',
            password='StrongPassword123!',
            phone_number='9876543211',
        )
        cls.address1 = Address.objects.create(
            user=cls.customer1,
            address_type='HOME',
            door_no='1A',
            street='Mount Road',
            city='Chennai',
            state='Tamil Nadu',
            pincode='600001',
            is_default=True,
        )

    def setUp(self):
        self.order = Order.objects.create(
            user=self.customer1,
            total_amount=Decimal('1500.00'),
            shipping_address=self.address1,
            order_status='PENDING',
        )

    def test_razorpay_url_resolution(self):
        create_url = reverse('razorpay_create_order', args=[self.order.order_id])
        verify_url = reverse('razorpay_verify_payment')
        failure_url = reverse('razorpay_payment_failure')
        webhook_url = reverse('razorpay_webhook')

        self.assertEqual(create_url, f'/payments/razorpay/create/{self.order.order_id}/')
        self.assertEqual(verify_url, '/payments/razorpay/verify/')
        self.assertEqual(failure_url, '/payments/razorpay/failure/')
        self.assertEqual(webhook_url, '/payments/razorpay/webhook/')

        self.assertEqual(resolve(create_url).func, razorpay_create_order_view)
        self.assertEqual(resolve(verify_url).func, razorpay_verify_payment_view)
        self.assertEqual(resolve(failure_url).func, razorpay_payment_failure_view)
        self.assertEqual(resolve(webhook_url).func, razorpay_webhook_view)

    def test_access_control_and_post_only_enforcement(self):
        create_url = reverse('razorpay_create_order', args=[self.order.order_id])
        verify_url = reverse('razorpay_verify_payment')
        failure_url = reverse('razorpay_payment_failure')
        login_url = reverse('login_views')
        admin_dash_url = reverse('admin_dashboard')

        # Anonymous redirected to login
        for url in (create_url, verify_url, failure_url):
            resp = self.client.post(url)
            self.assertRedirects(resp, f'{login_url}?next={url}')

        # Staff redirected to admin dashboard
        self.client.force_login(self.staff_user)
        for url in (create_url, verify_url, failure_url):
            resp = self.client.post(url)
            self.assertRedirects(resp, admin_dash_url, fetch_redirect_response=False)

        # Authenticated customer GET is rejected with 405
        self.client.force_login(self.customer1)
        for url in (create_url, verify_url, failure_url):
            self.assertEqual(self.client.get(url).status_code, 405)

    def test_csrf_enforced_on_customer_endpoints(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.customer1)

        for url in (
            reverse('razorpay_create_order', args=[self.order.order_id]),
            reverse('razorpay_verify_payment'),
            reverse('razorpay_payment_failure'),
        ):
            resp = csrf_client.post(url, data=json.dumps({}), content_type='application/json')
            self.assertEqual(resp.status_code, 403)

    @patch('payments.services.get_razorpay_client')
    def test_create_order_view_ignores_client_amount_and_never_exposes_secret(
        self, mock_get_client
    ):
        mock_client = MagicMock()
        mock_client.order.create.return_value = {'id': 'order_view_1'}
        mock_get_client.return_value = mock_client

        self.client.force_login(self.customer1)
        resp = self.client.post(
            reverse('razorpay_create_order', args=[self.order.order_id]),
            data=json.dumps({'amount': 1, 'currency': 'USD'}),
            content_type='application/json',
        )

        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body['status'], 'ok')
        self.assertEqual(body['razorpay_order_id'], 'order_view_1')
        self.assertEqual(body['amount'], 150000)
        self.assertEqual(body['currency'], 'INR')
        self.assertEqual(body['key_id'], TEST_RAZORPAY_SETTINGS['RAZORPAY_KEY_ID'])
        self.assertNotIn(TEST_RAZORPAY_SETTINGS['RAZORPAY_KEY_SECRET'].encode('utf-8'), resp.content)

        # Other customer gets 404
        self.client.force_login(self.customer2)
        other_resp = self.client.post(reverse('razorpay_create_order', args=[self.order.order_id]))
        self.assertEqual(other_resp.status_code, 404)

    def test_verify_payment_view_valid_invalid_and_malformed_requests(self):
        payment = Payment.objects.create(
            order=self.order,
            payment_method='RAZORPAY',
            amount=self.order.total_amount,
            payment_status='PENDING',
            razorpay_order_id='order_view_verify_1',
        )
        verify_url = reverse('razorpay_verify_payment')
        self.client.force_login(self.customer1)

        # Malformed JSON returns 400
        bad_json_resp = self.client.post(
            verify_url,
            data='{not valid json',
            content_type='application/json',
        )
        self.assertEqual(bad_json_resp.status_code, 400)

        # Invalid signature returns 400 and persists FAILED status
        bad_sig_resp = self.client.post(
            verify_url,
            data=json.dumps({
                'razorpay_order_id': 'order_view_verify_1',
                'razorpay_payment_id': 'pay_view_bad',
                'razorpay_signature': 'bad_sig',
            }),
            content_type='application/json',
        )
        self.assertEqual(bad_sig_resp.status_code, 400)
        payment.refresh_from_db()
        self.assertEqual(payment.payment_status, 'FAILED')

        # Fresh retry payment verified cleanly via form POST
        retry_payment = Payment.objects.create(
            order=self.order,
            payment_method='RAZORPAY',
            amount=self.order.total_amount,
            payment_status='PENDING',
            razorpay_order_id='order_view_verify_2',
        )
        valid_sig = _make_payment_signature('order_view_verify_2', 'pay_view_ok')
        ok_resp = self.client.post(
            verify_url,
            {
                'razorpay_order_id': 'order_view_verify_2',
                'razorpay_payment_id': 'pay_view_ok',
                'razorpay_signature': valid_sig,
            },
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(ok_resp.json()['payment_status'], 'SUCCESS')
        self.assertEqual(ok_resp.json()['order_status'], 'CONFIRMED')
        retry_payment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(retry_payment.payment_status, 'SUCCESS')
        self.assertEqual(self.order.order_status, 'CONFIRMED')

    def test_failure_view_records_failure_and_enforces_ownership(self):
        payment = Payment.objects.create(
            order=self.order,
            payment_method='RAZORPAY',
            amount=self.order.total_amount,
            payment_status='PENDING',
            razorpay_order_id='order_view_fail_1',
        )
        failure_url = reverse('razorpay_payment_failure')

        # Non-owner gets 404
        self.client.force_login(self.customer2)
        other_resp = self.client.post(
            failure_url,
            data=json.dumps({'razorpay_order_id': 'order_view_fail_1', 'reason': 'Cancelled'}),
            content_type='application/json',
        )
        self.assertEqual(other_resp.status_code, 404)

        # Owner records failure
        self.client.force_login(self.customer1)
        resp = self.client.post(
            failure_url,
            data=json.dumps({
                'razorpay_order_id': 'order_view_fail_1',
                'razorpay_payment_id': 'pay_view_fail_1',
                'reason': 'User dismissed modal',
            }),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['payment_status'], 'FAILED')
        self.assertEqual(resp.json()['order_status'], 'PENDING')
        payment.refresh_from_db()
        self.assertEqual(payment.payment_status, 'FAILED')
        self.assertEqual(payment.failure_reason, 'User dismissed modal')


@override_settings(**TEST_RAZORPAY_SETTINGS)
class RazorpayWebhookTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            username='rzp_wh_cust',
            email='rzp_wh@example.com',
            password='StrongPassword123!',
            phone_number='9876543210',
        )
        cls.address = Address.objects.create(
            user=cls.customer,
            address_type='HOME',
            door_no='5C',
            street='ECR',
            city='Chennai',
            state='Tamil Nadu',
            pincode='600041',
            is_default=True,
        )

    def setUp(self):
        self.order = Order.objects.create(
            user=self.customer,
            total_amount=Decimal('3200.00'),
            shipping_address=self.address,
            order_status='PENDING',
        )
        self.payment = Payment.objects.create(
            order=self.order,
            payment_method='RAZORPAY',
            amount=self.order.total_amount,
            payment_status='PENDING',
            razorpay_order_id='order_wh_1',
        )
        self.webhook_url = reverse('razorpay_webhook')

    def _post_webhook(self, payload_dict, signature=None, client=None):
        raw = json.dumps(payload_dict)
        if signature is None:
            signature = _make_webhook_signature(raw)
        http_client = client or self.client
        headers = {'HTTP_X_RAZORPAY_SIGNATURE': signature} if signature != '' else {}
        return http_client.post(
            self.webhook_url,
            data=raw,
            content_type='application/json',
            **headers,
        )

    def test_webhook_rejects_missing_or_invalid_signature(self):
        payload = {
            'event': 'payment.captured',
            'payload': {
                'payment': {
                    'entity': {
                        'id': 'pay_wh_1',
                        'order_id': 'order_wh_1',
                        'amount': 320000,
                        'currency': 'INR',
                    }
                }
            },
        }
        missing_resp = self._post_webhook(payload, signature='')
        self.assertEqual(missing_resp.status_code, 400)

        bad_resp = self._post_webhook(payload, signature='invalid_signature')
        self.assertEqual(bad_resp.status_code, 400)

        self.payment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.payment.payment_status, 'PENDING')
        self.assertEqual(self.order.order_status, 'PENDING')

    @override_settings(RAZORPAY_WEBHOOK_SECRET='')
    def test_webhook_returns_503_when_secret_not_configured(self):
        resp = self._post_webhook({'event': 'payment.captured'}, signature='anything')
        self.assertEqual(resp.status_code, 503)

    def test_webhook_payment_captured_reconciles_idempotently_and_is_csrf_exempt(self):
        csrf_client = Client(enforce_csrf_checks=True)
        payload = {
            'event': 'payment.captured',
            'payload': {
                'payment': {
                    'entity': {
                        'id': 'pay_wh_captured_1',
                        'order_id': 'order_wh_1',
                        'amount': 320000,
                        'currency': 'INR',
                    }
                }
            },
        }

        resp1 = self._post_webhook(payload, client=csrf_client)
        self.assertEqual(resp1.status_code, 200)
        self.assertEqual(resp1.json()['status'], 'processed')

        self.payment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.payment.payment_status, 'SUCCESS')
        self.assertEqual(self.payment.razorpay_payment_id, 'pay_wh_captured_1')
        self.assertEqual(self.payment.transaction_id, 'pay_wh_captured_1')
        self.assertEqual(self.order.order_status, 'CONFIRMED')

        # Duplicate webhook delivery is idempotent
        resp2 = self._post_webhook(payload, client=csrf_client)
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.json()['status'], 'already_processed')

    def test_webhook_order_paid_reconciles_payment_and_order(self):
        payload = {
            'event': 'order.paid',
            'payload': {
                'order': {
                    'entity': {
                        'id': 'order_wh_1',
                        'amount': 320000,
                        'amount_paid': 320000,
                        'currency': 'INR',
                    }
                },
                'payment': {
                    'entity': {
                        'id': 'pay_wh_order_paid',
                        'order_id': 'order_wh_1',
                        'amount': 320000,
                        'currency': 'INR',
                    }
                },
            },
        }
        resp = self._post_webhook(payload)
        self.assertEqual(resp.status_code, 200)
        self.payment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.payment.payment_status, 'SUCCESS')
        self.assertEqual(self.order.order_status, 'CONFIRMED')

    def test_webhook_payment_captured_rejects_amount_or_currency_mismatch(self):
        bad_amount_payload = {
            'event': 'payment.captured',
            'payload': {
                'payment': {
                    'entity': {
                        'id': 'pay_wh_wrong_amt',
                        'order_id': 'order_wh_1',
                        'amount': 100,
                        'currency': 'INR',
                    }
                }
            },
        }
        resp_amt = self._post_webhook(bad_amount_payload)
        self.assertEqual(resp_amt.status_code, 400)

        bad_currency_payload = {
            'event': 'payment.captured',
            'payload': {
                'payment': {
                    'entity': {
                        'id': 'pay_wh_wrong_curr',
                        'order_id': 'order_wh_1',
                        'amount': 320000,
                        'currency': 'USD',
                    }
                }
            },
        }
        resp_curr = self._post_webhook(bad_currency_payload)
        self.assertEqual(resp_curr.status_code, 400)

        self.payment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.payment.payment_status, 'PENDING')
        self.assertEqual(self.order.order_status, 'PENDING')

    def test_webhook_payment_failed_and_never_downgrades_success(self):
        fail_payload = {
            'event': 'payment.failed',
            'payload': {
                'payment': {
                    'entity': {
                        'id': 'pay_wh_failed_1',
                        'order_id': 'order_wh_1',
                        'error_description': 'Card expired',
                    }
                }
            },
        }
        resp = self._post_webhook(fail_payload)
        self.assertEqual(resp.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.payment_status, 'FAILED')
        self.assertEqual(self.payment.failure_reason, 'Card expired')
        self.assertEqual(self.order.order_status, 'PENDING')

        # Mark succeeded and ensure late payment.failed cannot downgrade it
        self.payment.payment_status = 'SUCCESS'
        self.payment.save(update_fields=['payment_status'])

        resp_late = self._post_webhook(fail_payload)
        self.assertEqual(resp_late.status_code, 200)
        self.assertEqual(resp_late.json()['status'], 'ignored')
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.payment_status, 'SUCCESS')

    def test_webhook_refund_processed_and_unhandled_event(self):
        self.payment.payment_status = 'SUCCESS'
        self.payment.razorpay_payment_id = 'pay_wh_refund_target'
        self.payment.transaction_id = 'pay_wh_refund_target'
        self.payment.save(
            update_fields=['payment_status', 'razorpay_payment_id', 'transaction_id']
        )

        refund_payload = {
            'event': 'refund.processed',
            'payload': {
                'refund': {
                    'entity': {
                        'id': 'rfnd_1',
                        'payment_id': 'pay_wh_refund_target',
                    }
                }
            },
        }
        resp = self._post_webhook(refund_payload)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['status'], 'processed')
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.payment_status, 'REFUNDED')

        # Unknown event returns 200 ignored
        unknown_resp = self._post_webhook({'event': 'invoice.expired', 'payload': {}})
        self.assertEqual(unknown_resp.status_code, 200)
        self.assertEqual(unknown_resp.json()['status'], 'ignored')
