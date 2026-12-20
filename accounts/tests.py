from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import resolve, reverse

from orders.models import Order

from .forms import LoginForm, SignUpForm
from .models import Address
from .services import get_filtered_customers, toggle_customer_active_status
from .views import (
    admin_customer_toggle_active_view,
    admin_customers_view,
    dashboard_view,
    login_view,
    logout_view,
    signup_view,
)

User = get_user_model()


class AccountsAuthTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff_user = User.objects.create_user(
            username='accounts_staff',
            email='staff@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.super_user = User.objects.create_superuser(
            username='accounts_super',
            email='super@example.com',
            password='StrongPassword123!',
        )
        cls.customer = User.objects.create_user(
            username='ArunKumar',
            email='arun@example.com',
            password='StrongPassword123!',
            phone_number='9876543210',
        )
        cls.mixed_case_user = User.objects.create_user(
            username='MixedCaseUser',
            email='Mixed.User@Example.COM',
            password='StrongPassword123!',
            phone_number='9876543219',
        )
        cls.inactive_user = User.objects.create_user(
            username='InactiveUser',
            email='inactive@example.com',
            password='StrongPassword123!',
            is_active=False,
        )

    def test_url_resolution_preserves_paths_and_views(self):
        cases = [
            ('login_views', [], '/', login_view),
            ('signup', [], '/sign_up/', signup_view),
            ('dashboard', [], '/dashboard/', dashboard_view),
            ('logout', [], '/logout/', logout_view),
            ('admin_customers', [], '/admin-dashboard/customers/', admin_customers_view),
            (
                'admin_customer_toggle_active',
                [self.customer.user_id],
                f'/admin-dashboard/customers/{self.customer.user_id}/toggle-active/',
                admin_customer_toggle_active_view,
            ),
        ]
        for name, args, expected_path, expected_view in cases:
            url = reverse(name, args=args)
            self.assertEqual(url, expected_path)
            self.assertEqual(resolve(url).func, expected_view)

    def test_signup_form_validation_and_normalization(self):
        # Password widgets are PasswordInput
        unbound_form = SignUpForm()
        self.assertIsInstance(unbound_form.fields['password1'].widget, forms.PasswordInput)
        self.assertIsInstance(unbound_form.fields['password2'].widget, forms.PasswordInput)

        # Valid registration normalizes email to lowercase
        valid_form = SignUpForm(data={
            'username': 'NewShopper',
            'email': '  New.Shopper@Example.COM  ',
            'phone_number': '9123456789',
            'password1': 'StrongPass!2026',
            'password2': 'StrongPass!2026',
        })
        self.assertTrue(valid_form.is_valid(), msg=valid_form.errors)
        created_user = valid_form.save()
        self.assertEqual(created_user.email, 'new.shopper@example.com')
        self.assertEqual(created_user.phone_number, '9123456789')

        # Duplicate email rejected case-insensitively
        dup_email_form = SignUpForm(data={
            'username': 'AnotherUser',
            'email': 'ARUN@EXAMPLE.COM',
            'phone_number': '',
            'password1': 'StrongPass!2026',
            'password2': 'StrongPass!2026',
        })
        self.assertFalse(dup_email_form.is_valid())
        self.assertIn('An account with this email already exists.', dup_email_form.errors['email'])

        # Invalid phone formats rejected
        for bad_phone in ['12345', 'abcdefghij', '987654321a']:
            bad_phone_form = SignUpForm(data={
                'username': 'PhoneTestUser',
                'email': 'phonetest@example.com',
                'phone_number': bad_phone,
                'password1': 'StrongPass!2026',
                'password2': 'StrongPass!2026',
            })
            self.assertFalse(bad_phone_form.is_valid())
            self.assertIn('Enter a valid 10-digit phone number.', bad_phone_form.errors['phone_number'])

        # Duplicate phone number rejected
        dup_phone_form = SignUpForm(data={
            'username': 'DupPhoneUser',
            'email': 'dupphone@example.com',
            'phone_number': '9876543210',
            'password1': 'StrongPass!2026',
            'password2': 'StrongPass!2026',
        })
        self.assertFalse(dup_phone_form.is_valid())
        self.assertIn('This phone number is already registered.', dup_phone_form.errors['phone_number'])

        # Multiple users registering with blank/whitespace phone_number normalize to None without IntegrityError
        no_phone_1 = SignUpForm(data={
            'username': 'NoPhoneOne',
            'email': 'nophone1@example.com',
            'phone_number': '',
            'password1': 'StrongPass!2026',
            'password2': 'StrongPass!2026',
        })
        self.assertTrue(no_phone_1.is_valid(), msg=no_phone_1.errors)
        user_no_phone_1 = no_phone_1.save()
        self.assertIsNone(user_no_phone_1.phone_number)

        no_phone_2 = SignUpForm(data={
            'username': 'NoPhoneTwo',
            'email': 'nophone2@example.com',
            'phone_number': '   ',
            'password1': 'StrongPass!2026',
            'password2': 'StrongPass!2026',
        })
        self.assertTrue(no_phone_2.is_valid(), msg=no_phone_2.errors)
        user_no_phone_2 = no_phone_2.save()
        self.assertIsNone(user_no_phone_2.phone_number)

        # Password mismatch & weak password rejected
        mismatch_form = SignUpForm(data={
            'username': 'MismatchUser',
            'email': 'mismatch@example.com',
            'phone_number': '',
            'password1': 'StrongPass!2026',
            'password2': 'DifferentPass!2026',
        })
        self.assertFalse(mismatch_form.is_valid())
        self.assertIn('password2', mismatch_form.errors)

        weak_form = SignUpForm(data={
            'username': 'WeakUser',
            'email': 'weak@example.com',
            'phone_number': '',
            'password1': '12345678',
            'password2': '12345678',
        })
        self.assertFalse(weak_form.is_valid())
        self.assertIn('password2', weak_form.errors)

    def test_login_form_validation_and_case_insensitive_lookup(self):
        self.assertIsInstance(LoginForm().fields['password'].widget, forms.PasswordInput)

        # Standard lowercase email
        form_lower = LoginForm(data={
            'username': 'arun@example.com',
            'password': 'StrongPassword123!',
        })
        self.assertTrue(form_lower.is_valid(), msg=form_lower.errors)
        self.assertEqual(form_lower.get_user(), self.customer)

        # Mixed-case input matches lowercase email in DB
        form_mixed_input = LoginForm(data={
            'username': '  ARUN@Example.COM  ',
            'password': 'StrongPassword123!',
        })
        self.assertTrue(form_mixed_input.is_valid(), msg=form_mixed_input.errors)
        self.assertEqual(form_mixed_input.get_user(), self.customer)

        # Lowercase input matches pre-existing mixed-case email stored in DB
        form_mixed_db = LoginForm(data={
            'username': 'mixed.user@example.com',
            'password': 'StrongPassword123!',
        })
        self.assertTrue(form_mixed_db.is_valid(), msg=form_mixed_db.errors)
        self.assertEqual(form_mixed_db.get_user(), self.mixed_case_user)

        # Wrong password and nonexistent email return the exact same generic error (no user enumeration)
        bad_pass = LoginForm(data={
            'username': 'arun@example.com',
            'password': 'WrongPassword!',
        })
        self.assertFalse(bad_pass.is_valid())
        self.assertNotIn('username', bad_pass.errors)

        nonexistent_form = LoginForm(data={
            'username': 'does.not.exist@example.com',
            'password': 'WrongPassword!',
        })
        self.assertFalse(nonexistent_form.is_valid())
        self.assertNotIn('username', nonexistent_form.errors)
        self.assertEqual(
            list(nonexistent_form.non_field_errors()),
            list(bad_pass.non_field_errors()),
        )

        # Inactive user rejected
        inactive_form = LoginForm(data={
            'username': 'inactive@example.com',
            'password': 'StrongPassword123!',
        })
        self.assertFalse(inactive_form.is_valid())

    def test_signup_view_flow_and_template(self):
        signup_url = reverse('signup')

        # GET renders sign_up.html with expected fields and login link
        get_resp = self.client.get(signup_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertTemplateUsed(get_resp, 'sign_up.html')
        self.assertContains(get_resp, 'name="username"')
        self.assertContains(get_resp, 'name="email"')
        self.assertContains(get_resp, 'name="phone_number"')
        self.assertContains(get_resp, 'name="password1"')
        self.assertContains(get_resp, 'name="password2"')
        self.assertContains(get_resp, f'href="{reverse("login_views")}"')

        # Invalid POST renders errors and creates no user
        bad_resp = self.client.post(signup_url, {
            'username': 'InvalidSignup',
            'email': 'not-an-email',
            'phone_number': '123',
            'password1': 'StrongPass!2026',
            'password2': 'Mismatch!2026',
        })
        self.assertEqual(bad_resp.status_code, 200)
        self.assertTemplateUsed(bad_resp, 'sign_up.html')
        self.assertFalse(User.objects.filter(username='InvalidSignup').exists())

        # Valid POST creates user, auto-logs in, sets success message, redirects to dashboard
        ok_resp = self.client.post(
            signup_url,
            {
                'username': 'FreshCustomer',
                'email': 'Fresh@Example.com',
                'phone_number': '',
                'password1': 'StrongPass!2026',
                'password2': 'StrongPass!2026',
            },
            follow=True,
        )
        self.assertRedirects(ok_resp, reverse('dashboard'))
        self.assertTrue(ok_resp.wsgi_request.user.is_authenticated)
        self.assertEqual(ok_resp.wsgi_request.user.email, 'fresh@example.com')
        messages_list = [str(m) for m in get_messages(ok_resp.wsgi_request)]
        self.assertIn('Account created successfully.', messages_list)

        # Already-authenticated user is redirected away from signup to dashboard
        authed_resp = self.client.get(signup_url)
        self.assertRedirects(authed_resp, reverse('dashboard'))

    def test_login_and_logout_views_and_templates(self):
        login_url = reverse('login_views')
        logout_url = reverse('logout')
        dashboard_url = reverse('dashboard')

        # GET renders login.html with expected fields and signup link
        get_resp = self.client.get(login_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertTemplateUsed(get_resp, 'login.html')
        self.assertContains(get_resp, 'name="username"')
        self.assertContains(get_resp, 'name="password"')
        self.assertContains(get_resp, f'href="{reverse("signup")}"')

        # Invalid login stays on login.html
        bad_login = self.client.post(login_url, {
            'username': 'arun@example.com',
            'password': 'WrongPassword!',
        })
        self.assertEqual(bad_login.status_code, 200)
        self.assertTemplateUsed(bad_login, 'login.html')
        self.assertFalse(bad_login.wsgi_request.user.is_authenticated)

        # Valid login redirects to dashboard
        good_login = self.client.post(login_url, {
            'username': 'mixed.user@example.com',
            'password': 'StrongPassword123!',
        })
        self.assertRedirects(good_login, dashboard_url)
        self.assertTrue(good_login.wsgi_request.user.is_authenticated)
        self.assertEqual(good_login.wsgi_request.user, self.mixed_case_user)

        # Authenticated user visiting login redirects to dashboard
        authed_login = self.client.get(login_url)
        self.assertRedirects(authed_login, dashboard_url)

        # Logout rejects GET with 405 Method Not Allowed
        get_logout = self.client.get(logout_url)
        self.assertEqual(get_logout.status_code, 405)

        # Logout via POST clears session and redirects to login_views
        post_logout = self.client.post(logout_url)
        self.assertRedirects(post_logout, login_url)
        self.assertFalse(post_logout.wsgi_request.user.is_authenticated)

    def test_dashboard_routing_and_access_restrictions(self):
        dashboard_url = reverse('dashboard')
        login_url = reverse('login_views')
        admin_dashboard_url = reverse('admin_dashboard')

        # Anonymous user redirected to login
        anon_resp = self.client.get(dashboard_url)
        self.assertRedirects(anon_resp, f'{login_url}?next={dashboard_url}')

        # Normal customer renders customer_dashboard.html
        self.client.force_login(self.customer)
        cust_resp = self.client.get(dashboard_url)
        self.assertEqual(cust_resp.status_code, 200)
        self.assertTemplateUsed(cust_resp, 'customer_dashboard.html')

        # Staff user redirected to admin_dashboard
        self.client.force_login(self.staff_user)
        staff_resp = self.client.get(dashboard_url)
        self.assertRedirects(staff_resp, admin_dashboard_url)

        # Superuser redirected to admin_dashboard
        self.client.force_login(self.super_user)
        super_resp = self.client.get(dashboard_url)
        self.assertRedirects(super_resp, admin_dashboard_url)


class AdminCustomersTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff_user = User.objects.create_user(
            username='cust_admin',
            email='cust_admin@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.super_user = User.objects.create_superuser(
            username='cust_super',
            email='cust_super@example.com',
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
        Order.objects.create(
            user=cls.customer1,
            total_amount=Decimal('54000.00'),
            shipping_address=cls.address1,
            order_status='DELIVERED',
        )
        Order.objects.create(
            user=cls.customer1,
            total_amount=Decimal('2500.00'),
            shipping_address=cls.address1,
            order_status='PENDING',
        )

    def test_customer_filtering_and_annotations(self):
        all_customers = list(get_filtered_customers())
        usernames = {c.username for c in all_customers}
        self.assertEqual(usernames, {'ArunKumar', 'PriyaSharma'})
        self.assertNotIn('cust_admin', usernames)
        self.assertNotIn('cust_super', usernames)

        arun = next(c for c in all_customers if c.username == 'ArunKumar')
        self.assertEqual(arun.order_count, 2)
        self.assertEqual(arun.total_spent, Decimal('56500.00'))

        priya = next(c for c in all_customers if c.username == 'PriyaSharma')
        self.assertEqual(priya.order_count, 0)
        self.assertIsNone(priya.total_spent)

        # Search by username, email, and phone
        self.assertEqual(list(get_filtered_customers('arun')), [self.customer1])
        self.assertEqual(list(get_filtered_customers('priya.sharma@example.com')), [self.customer2])
        self.assertEqual(list(get_filtered_customers('987654')), [self.customer1])
        self.assertEqual(list(get_filtered_customers('NoMatchXYZ')), [])

    def test_admin_customers_view_and_template_rendering(self):
        self.client.force_login(self.staff_user)
        url = reverse('admin_customers')

        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'admin/customers.html')
        self.assertEqual(resp.context['active_menu'], 'customers')
        self.assertEqual(resp.context['customers'].count(), 2)
        self.assertContains(resp, 'ArunKumar')
        self.assertContains(resp, 'arun.kumar@example.com')
        self.assertContains(resp, '9876543210')
        self.assertContains(resp, '₹56,500')
        self.assertContains(resp, 'PriyaSharma')
        self.assertContains(resp, '—')
        self.assertContains(
            resp,
            reverse('admin_customer_toggle_active', args=[self.customer1.user_id]),
        )

        # Search query filters view results
        search_resp = self.client.get(url, {'q': 'Priya'})
        self.assertEqual(list(search_resp.context['customers']), [self.customer2])
        self.assertEqual(search_resp.context['search_query'], 'Priya')

        # Empty search state
        empty_resp = self.client.get(url, {'q': 'NonExistentCustomer999'})
        self.assertContains(empty_resp, 'No registered customers found.')

    def test_customer_toggle_active_service_and_view(self):
        # Service toggle
        updated, state = toggle_customer_active_status(self.customer2)
        self.assertFalse(updated.is_active)
        self.assertEqual(state, 'deactivated')

        updated, state = toggle_customer_active_status(self.customer2)
        self.assertTrue(updated.is_active)
        self.assertEqual(state, 'activated')

        # View toggle via POST
        self.client.force_login(self.staff_user)
        toggle_url = reverse('admin_customer_toggle_active', args=[self.customer1.user_id])
        customers_url = reverse('admin_customers')

        # GET rejected with 405
        self.assertEqual(self.client.get(toggle_url).status_code, 405)

        # Deactivate customer
        deact_resp = self.client.post(toggle_url, follow=True)
        self.assertRedirects(deact_resp, customers_url)
        self.customer1.refresh_from_db()
        self.assertFalse(self.customer1.is_active)
        messages_list = [str(m) for m in deact_resp.context['messages']]
        self.assertIn('Customer "ArunKumar" has been deactivated.', messages_list)

        # Re-activate customer
        act_resp = self.client.post(toggle_url, follow=True)
        self.assertRedirects(act_resp, customers_url)
        self.customer1.refresh_from_db()
        self.assertTrue(self.customer1.is_active)
        messages_list = [str(m) for m in act_resp.context['messages']]
        self.assertIn('Customer "ArunKumar" has been activated.', messages_list)

        # Staff/superuser and nonexistent IDs return 404 (cannot deactivate admins)
        staff_toggle = self.client.post(
            reverse('admin_customer_toggle_active', args=[self.staff_user.user_id])
        )
        self.assertEqual(staff_toggle.status_code, 404)
        self.staff_user.refresh_from_db()
        self.assertTrue(self.staff_user.is_active)

        super_toggle = self.client.post(
            reverse('admin_customer_toggle_active', args=[self.super_user.user_id])
        )
        self.assertEqual(super_toggle.status_code, 404)

        missing_toggle = self.client.post(
            reverse('admin_customer_toggle_active', args=[999999])
        )
        self.assertEqual(missing_toggle.status_code, 404)

    def test_admin_customers_access_restrictions(self):
        customers_url = reverse('admin_customers')
        toggle_url = reverse('admin_customer_toggle_active', args=[self.customer1.user_id])
        login_url = reverse('login_views')
        dashboard_url = reverse('dashboard')

        # Anonymous user redirected to login
        self.assertRedirects(
            self.client.get(customers_url),
            f'{login_url}?next={customers_url}',
        )
        self.assertRedirects(
            self.client.post(toggle_url),
            f'{login_url}?next={toggle_url}',
        )
        self.customer1.refresh_from_db()
        self.assertTrue(self.customer1.is_active)

        # Normal customer redirected to dashboard with error message
        self.client.force_login(self.customer2)
        cust_resp = self.client.get(customers_url, follow=True)
        self.assertRedirects(cust_resp, dashboard_url)
        messages_list = [str(m) for m in get_messages(cust_resp.wsgi_request)]
        self.assertIn('Administrator access is required to view that page.', messages_list)

        cust_toggle = self.client.post(toggle_url)
        self.assertRedirects(cust_toggle, dashboard_url)
        self.customer1.refresh_from_db()
        self.assertTrue(self.customer1.is_active)

        # Staff allowed on both admin_customers and admin_customer_toggle_active
        self.client.force_login(self.staff_user)
        self.assertEqual(self.client.get(customers_url).status_code, 200)
        staff_toggle = self.client.post(toggle_url)
        self.assertRedirects(staff_toggle, customers_url)
        self.customer1.refresh_from_db()
        self.assertFalse(self.customer1.is_active)

        # Superuser allowed on both admin_customers and admin_customer_toggle_active
        self.client.force_login(self.super_user)
        self.assertEqual(self.client.get(customers_url).status_code, 200)
        super_toggle = self.client.post(toggle_url)
        self.assertRedirects(super_toggle, customers_url)
        self.customer1.refresh_from_db()
        self.assertTrue(self.customer1.is_active)


class CustomerDashboardAndNextRedirectTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username='DashCustomer',
            email='dash_customer@example.com',
            password='StrongPassword123!',
        )
        self.address = Address.objects.create(
            user=self.customer,
            address_type='HOME',
            door_no='7',
            street='Harbour Rd',
            city='Chennai',
            state='Tamil Nadu',
            pincode='600001',
            is_default=True,
        )

    def test_login_honors_safe_next_and_rejects_open_redirect(self):
        login_url = reverse('login_views')
        cart_url = reverse('cart_detail')

        # Safe ?next= honored on POST login
        resp = self.client.post(
            f'{login_url}?next={cart_url}',
            {
                'username': 'dash_customer@example.com',
                'password': 'StrongPassword123!',
                'next': cart_url,
            },
        )
        self.assertRedirects(resp, cart_url)

        # Unsafe external ?next= ignored and falls back to dashboard
        self.client.logout()
        evil_resp = self.client.post(
            login_url,
            {
                'username': 'dash_customer@example.com',
                'password': 'StrongPassword123!',
                'next': 'https://evil.example.com/steal',
            },
        )
        self.assertRedirects(evil_resp, reverse('dashboard'))

    def test_customer_dashboard_renders_summary_categories_and_empty_states(self):
        from products.models import Category, Product

        Category.objects.create(category_name='Mobiles', is_active=True)
        self.client.force_login(self.customer)

        resp = self.client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'customer_dashboard.html')
        self.assertContains(resp, 'Welcome back, DashCustomer')
        self.assertContains(resp, 'Shop by Category')
        self.assertContains(resp, 'Mobiles')
        self.assertContains(resp, 'category-card-placeholder')
        self.assertEqual(resp.context['summary']['saved_addresses'], 1)
        self.assertEqual(resp.context['summary']['total_orders'], 0)
        # Best Sellers hidden when no orders exist
        self.assertNotContains(resp, 'Best Sellers')
        # Recent Orders empty state shown
        self.assertContains(resp, "You haven't placed any orders yet")

        # Add active product + order -> Best Sellers & Recent Orders appear
        cat = Category.objects.get(category_name='Mobiles')
        prod = Product.objects.create(
            product_name='Flagship Phone',
            product_brand='Acme',
            product_price=Decimal('39999.00'),
            product_stock=5,
            is_active=True,
            product_category=cat,
        )
        from orders.models import Order_item

        order = Order.objects.create(
            user=self.customer,
            total_amount=Decimal('39999.00'),
            shipping_address=self.address,
            order_status='DELIVERED',
        )
        Order_item.objects.create(
            Order=order,
            product=prod,
            quantity=1,
            price=Decimal('39999.00'),
            subtotal=Decimal('39999.00'),
        )

        resp2 = self.client.get(reverse('dashboard'))
        self.assertContains(resp2, 'Best Sellers')
        self.assertContains(resp2, 'Flagship Phone')
        self.assertContains(resp2, f'#{order.order_id}')
        self.assertContains(resp2, '₹39,999')



class CustomerAddressesAndProfileViewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            username='addr_view_staff',
            email='addr_view_staff@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        cls.customer1 = User.objects.create_user(
            username='addr_view_c1',
            email='addr_view_c1@example.com',
            password='StrongPassword123!',
            phone_number='9876543210',
        )
        cls.customer2 = User.objects.create_user(
            username='addr_view_c2',
            email='addr_view_c2@example.com',
            password='StrongPassword123!',
            phone_number='9876543211',
        )

    def test_addresses_and_profile_rbac(self):
        login_url = reverse('login_views')
        admin_dash = reverse('admin_dashboard')
        for url in (reverse('customer_addresses'), reverse('customer_profile')):
            resp_anon = self.client.get(url)
            self.assertRedirects(resp_anon, f'{login_url}?next={url}')

        self.client.force_login(self.staff)
        for url in (reverse('customer_addresses'), reverse('customer_profile')):
            resp_staff = self.client.get(url)
            self.assertRedirects(resp_staff, admin_dash, fetch_redirect_response=False)

    def test_addresses_crud_atomic_default_protected_error_and_idor(self):
        addr_url = reverse('customer_addresses')
        self.client.force_login(self.customer1)

        # GET empty state
        resp_empty = self.client.get(addr_url)
        self.assertEqual(resp_empty.status_code, 200)
        self.assertTemplateUsed(resp_empty, 'customer/account/addresses.html')
        self.assertContains(resp_empty, 'No saved addresses yet')

        # POST create first address -> automatically default
        resp1 = self.client.post(
            addr_url,
            {
                'address_type': 'HOME',
                'door_no': '10A',
                'street': 'Anna Salai',
                'city': 'Chennai',
                'state': 'Tamil Nadu',
                'pincode': '600002',
            },
        )
        self.assertRedirects(resp1, addr_url)
        addr1 = Address.objects.get(user=self.customer1, door_no='10A')
        self.assertTrue(addr1.is_default)

        # POST create second address with is_default=on -> demotes first
        resp2 = self.client.post(
            addr_url,
            {
                'address_type': 'WORK',
                'door_no': '22B',
                'street': 'OMR Tech Park',
                'city': 'Chennai',
                'state': 'Tamil Nadu',
                'pincode': '600096',
                'is_default': 'on',
            },
        )
        self.assertRedirects(resp2, addr_url)
        addr1.refresh_from_db()
        addr2 = Address.objects.get(user=self.customer1, door_no='22B')
        self.assertFalse(addr1.is_default)
        self.assertTrue(addr2.is_default)

        # Edit addr1
        edit_url = reverse('customer_address_edit', args=[addr1.address_id])
        self.assertRedirects(
            self.client.post(
                edit_url,
                {
                    'address_type': 'HOME',
                    'door_no': '10A',
                    'street': 'Mount Road Updated',
                    'city': 'Chennai',
                    'state': 'Tamil Nadu',
                    'pincode': '600002',
                },
            ),
            addr_url,
        )
        addr1.refresh_from_db()
        self.assertEqual(addr1.street, 'Mount Road Updated')

        # Set addr1 as default
        set_def_url = reverse('customer_address_set_default', args=[addr1.address_id])
        self.assertRedirects(self.client.post(set_def_url), addr_url)
        addr1.refresh_from_db()
        addr2.refresh_from_db()
        self.assertTrue(addr1.is_default)
        self.assertFalse(addr2.is_default)

        # IDOR: customer2 gets 404 on edit/set-default/delete of customer1's address
        del_url1 = reverse('customer_address_delete', args=[addr1.address_id])
        self.client.force_login(self.customer2)
        self.assertEqual(self.client.post(edit_url, {'door_no': 'X'}).status_code, 404)
        self.assertEqual(self.client.post(set_def_url).status_code, 404)
        self.assertEqual(self.client.post(del_url1).status_code, 404)

        # ProtectedError: address linked to an Order cannot be deleted and shows flash error
        self.client.force_login(self.customer1)
        Order.objects.create(
            user=self.customer1,
            total_amount=Decimal('1500.00'),
            shipping_address=addr2,
            order_status='PENDING',
        )
        del_url2 = reverse('customer_address_delete', args=[addr2.address_id])
        prot_resp = self.client.post(del_url2, follow=True)
        self.assertRedirects(prot_resp, addr_url)
        self.assertTrue(Address.objects.filter(pk=addr2.pk).exists())
        msgs = [str(m) for m in get_messages(prot_resp.wsgi_request)]
        self.assertTrue(any('existing order' in m for m in msgs))

        # Deleting default addr1 succeeds and promotes addr2 to default
        self.assertRedirects(self.client.post(del_url1), addr_url)
        self.assertFalse(Address.objects.filter(pk=addr1.pk).exists())
        addr2.refresh_from_db()
        self.assertTrue(addr2.is_default)

    def test_customer_profile_update_and_password_change(self):
        profile_url = reverse('customer_profile')
        self.client.force_login(self.customer1)

        get_resp = self.client.get(profile_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertTemplateUsed(get_resp, 'customer/account/profile.html')

        # Update profile (username, email, phone_number)
        upd_resp = self.client.post(
            profile_url,
            {
                'action': 'profile',
                'username': 'addr_view_c1_updated',
                'email': 'UpdatedC1@Example.com',
                'first_name': 'Arun',
                'last_name': 'Kumar',
                'phone_number': '9998887771',
            },
            follow=True,
        )
        self.assertRedirects(upd_resp, profile_url)
        self.customer1.refresh_from_db()
        self.assertEqual(self.customer1.username, 'addr_view_c1_updated')
        self.assertEqual(self.customer1.email, 'updatedc1@example.com')
        self.assertEqual(self.customer1.phone_number, '9998887771')

        # Duplicate email rejected cleanly
        dup_resp = self.client.post(
            profile_url,
            {
                'action': 'profile',
                'username': 'addr_view_c1_updated',
                'email': self.customer2.email,
                'phone_number': '9998887771',
            },
        )
        self.assertEqual(dup_resp.status_code, 200)
        self.assertContains(dup_resp, 'An account with this email already exists.')

        # Change password keeps session logged in and accepts new password
        pwd_resp = self.client.post(
            profile_url,
            {
                'action': 'password',
                'old_password': 'StrongPassword123!',
                'new_password1': 'BrandNewPass456!',
                'new_password2': 'BrandNewPass456!',
            },
            follow=True,
        )
        self.assertRedirects(pwd_resp, profile_url)
        self.customer1.refresh_from_db()
        self.assertTrue(self.customer1.check_password('BrandNewPass456!'))
        # Still authenticated due to update_session_auth_hash
        self.assertEqual(self.client.get(profile_url).status_code, 200)
