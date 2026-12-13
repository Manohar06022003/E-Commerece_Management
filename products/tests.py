from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import resolve, reverse

from accounts.models import Address
from orders.models import Order, Order_item

from .forms import CategoryForm, ProductForm
from .models import Category, Product
from .views import (
    admin_categories_view,
    admin_category_delete_view,
    admin_category_edit_view,
    admin_inventory_view,
    admin_product_delete_view,
    admin_product_edit_view,
    admin_products_view,
)

User = get_user_model()


class ProductsAdminTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_user(
            username='prod_admin',
            email='prod_admin@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        self.customer = User.objects.create_user(
            username='prod_customer',
            email='prod_customer@example.com',
            password='StrongPassword123!',
        )
        self.address = Address.objects.create(
            user=self.customer,
            address_type='HOME',
            door_no='10',
            street='Park Street',
            city='Chennai',
            state='Tamil Nadu',
            pincode='600001',
            is_default=True,
        )
        self.category = Category.objects.create(
            category_name='Accessories',
            category_description='Cables and hubs',
        )
        self.product = Product.objects.create(
            product_name='USB-C Cable',
            product_brand='Belkin',
            product_price=Decimal('799.00'),
            product_stock=5,
            product_category=self.category,
        )

    def test_url_resolution_preserves_paths_and_views(self):
        cases = [
            ('admin_products', [], '/admin-dashboard/products/', admin_products_view),
            ('admin_product_edit', [self.product.product_id], f'/admin-dashboard/products/{self.product.product_id}/edit/', admin_product_edit_view),
            ('admin_product_delete', [self.product.product_id], f'/admin-dashboard/products/{self.product.product_id}/delete/', admin_product_delete_view),
            ('admin_categories', [], '/admin-dashboard/categories/', admin_categories_view),
            ('admin_category_edit', [self.category.category_id], f'/admin-dashboard/categories/{self.category.category_id}/edit/', admin_category_edit_view),
            ('admin_category_delete', [self.category.category_id], f'/admin-dashboard/categories/{self.category.category_id}/delete/', admin_category_delete_view),
            ('admin_inventory', [], '/admin-dashboard/inventory/', admin_inventory_view),
        ]
        for name, args, expected_path, expected_view in cases:
            url = reverse(name, args=args)
            self.assertEqual(url, expected_path)
            self.assertEqual(resolve(url).func, expected_view)

    def test_forms_validation(self):
        cat_form = CategoryForm(data={'category_name': 'Audio', 'category_description': 'Speakers', 'is_active': True})
        self.assertTrue(cat_form.is_valid())

        prod_form = ProductForm(data={
            'product_name': 'Bluetooth Speaker',
            'product_brand': 'JBL',
            'product_category': self.category.category_id,
            'product_price': '2999.00',
            'product_stock': 12,
            'product_description': 'Portable speaker',
            'is_active': True,
        })
        self.assertTrue(prod_form.is_valid())

    def test_product_crud_and_filtering(self):
        self.client.force_login(self.admin_user)

        resp = self.client.get(reverse('admin_products'), {'q': 'Belkin', 'stock': 'low'})
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'products/products.html')
        self.assertContains(resp, 'USB-C Cable')

        create_resp = self.client.post(reverse('admin_products'), {
            'product_name': 'HDMI Adapter',
            'product_brand': 'Anker',
            'product_category': self.category.category_id,
            'product_price': '1299.00',
            'product_stock': 20,
            'product_description': '4K adapter',
            'is_active': True,
        })
        self.assertRedirects(create_resp, reverse('admin_products'))
        created = Product.objects.get(product_name='HDMI Adapter')

        edit_resp = self.client.post(reverse('admin_product_edit', args=[created.product_id]), {
            'product_name': 'HDMI 2.1 Adapter',
            'product_brand': 'Anker',
            'product_category': self.category.category_id,
            'product_price': '1499.00',
            'product_stock': 25,
            'product_description': '8K adapter',
            'is_active': True,
        })
        self.assertRedirects(edit_resp, reverse('admin_products'))
        created.refresh_from_db()
        self.assertEqual(created.product_name, 'HDMI 2.1 Adapter')

        del_resp = self.client.post(reverse('admin_product_delete', args=[created.product_id]))
        self.assertRedirects(del_resp, reverse('admin_products'))
        self.assertFalse(Product.objects.filter(product_id=created.product_id).exists())

    def test_protected_product_and_category_deactivate_on_delete(self):
        self.client.force_login(self.admin_user)

        order = Order.objects.create(
            user=self.customer,
            total_amount=Decimal('799.00'),
            shipping_address=self.address,
        )
        Order_item.objects.create(
            Order=order,
            product=self.product,
            quantity=1,
            price=Decimal('799.00'),
            subtotal=Decimal('799.00'),
        )

        prod_del = self.client.post(reverse('admin_product_delete', args=[self.product.product_id]))
        self.assertRedirects(prod_del, reverse('admin_products'))
        self.product.refresh_from_db()
        self.assertFalse(self.product.is_active)

        cat_del = self.client.post(reverse('admin_category_delete', args=[self.category.category_id]))
        self.assertRedirects(cat_del, reverse('admin_categories'))
        self.category.refresh_from_db()
        self.assertFalse(self.category.is_active)

    def test_category_crud(self):
        self.client.force_login(self.admin_user)

        create_resp = self.client.post(reverse('admin_categories'), {
            'category_name': 'Storage',
            'category_description': 'SSDs and drives',
            'is_active': True,
        })
        self.assertRedirects(create_resp, reverse('admin_categories'))
        cat = Category.objects.get(category_name='Storage')

        edit_resp = self.client.post(reverse('admin_category_edit', args=[cat.category_id]), {
            'category_name': 'External Storage',
            'category_description': 'NVMe enclosures',
            'is_active': True,
        })
        self.assertRedirects(edit_resp, reverse('admin_categories'))
        cat.refresh_from_db()
        self.assertEqual(cat.category_name, 'External Storage')

        del_resp = self.client.post(reverse('admin_category_delete', args=[cat.category_id]))
        self.assertRedirects(del_resp, reverse('admin_categories'))
        self.assertFalse(Category.objects.filter(category_id=cat.category_id).exists())

    def test_inventory_filtering_and_stock_update(self):
        self.client.force_login(self.admin_user)

        resp = self.client.get(reverse('admin_inventory'), {'status': 'low'})
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'products/inventory.html')
        self.assertContains(resp, 'USB-C Cable')

        invalid_resp = self.client.post(reverse('admin_inventory'), {
            'product_id': self.product.product_id,
            'product_stock': '-5',
        })
        self.assertEqual(invalid_resp.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.product_stock, 5)

        valid_resp = self.client.post(reverse('admin_inventory'), {
            'product_id': self.product.product_id,
            'product_stock': 30,
        })
        self.assertRedirects(valid_resp, reverse('admin_inventory'))
        self.product.refresh_from_db()
        self.assertEqual(self.product.product_stock, 30)
