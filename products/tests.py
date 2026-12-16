from decimal import Decimal
import io
import os
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import resolve, reverse
from PIL import Image

from accounts.models import Address
from orders.models import Order, Order_item

from .forms import CategoryForm, ProductForm
from .models import Category, Product, ProductImage
from .views import (
    admin_categories_view,
    admin_category_delete_view,
    admin_category_edit_view,
    admin_inventory_view,
    admin_product_create_view,
    admin_product_delete_view,
    admin_product_detail_view,
    admin_product_edit_view,
    admin_product_image_delete_view,
    admin_product_image_set_primary_view,
    admin_products_view,
)

User = get_user_model()


def make_test_image(name='sample.png', fmt='PNG', color=(37, 99, 235), size=(64, 64)):
    """Create a real in-memory image file verified by Pillow."""
    buffer = io.BytesIO()
    Image.new('RGB', size, color).save(buffer, format=fmt)
    content_types = {
        'JPEG': 'image/jpeg',
        'PNG': 'image/png',
        'WEBP': 'image/webp',
        'GIF': 'image/gif',
    }
    return SimpleUploadedFile(
        name=name,
        content=buffer.getvalue(),
        content_type=content_types.get(fmt, 'application/octet-stream'),
    )


class ProductsAdminTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix='ecm_products_test_media_')
        self.media_override = override_settings(MEDIA_ROOT=self.temp_media)
        self.media_override.enable()
        self.addCleanup(self._cleanup_media)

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

    def _cleanup_media(self):
        self.media_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_url_resolution_preserves_paths_and_views(self):
        cases = [
            ('admin_products', [], '/admin-dashboard/products/', admin_products_view),
            ('admin_product_create', [], '/admin-dashboard/products/create/', admin_product_create_view),
            ('admin_product_detail', [self.product.product_id], f'/admin-dashboard/products/{self.product.product_id}/', admin_product_detail_view),
            ('admin_product_edit', [self.product.product_id], f'/admin-dashboard/products/{self.product.product_id}/edit/', admin_product_edit_view),
            ('admin_product_delete', [self.product.product_id], f'/admin-dashboard/products/{self.product.product_id}/delete/', admin_product_delete_view),
            ('admin_product_image_set_primary', [self.product.product_id, 1], f'/admin-dashboard/products/{self.product.product_id}/images/1/set-primary/', admin_product_image_set_primary_view),
            ('admin_product_image_delete', [self.product.product_id, 1], f'/admin-dashboard/products/{self.product.product_id}/images/1/delete/', admin_product_image_delete_view),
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
            'images': [
                make_test_image('hdmi1.jpg', 'JPEG'),
                make_test_image('hdmi2.png', 'PNG'),
            ],
            'primary_image': 'new:0',
        })
        self.assertRedirects(create_resp, reverse('admin_products'))
        created = Product.objects.get(product_name='HDMI Adapter')
        self.assertEqual(created.images.count(), 2)
        image_paths = [img.image.path for img in created.images.all()]
        for path in image_paths:
            self.assertTrue(os.path.exists(path))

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
        self.assertEqual(created.images.count(), 2)

        del_resp = self.client.post(reverse('admin_product_delete', args=[created.product_id]))
        self.assertRedirects(del_resp, reverse('admin_products'))
        self.assertFalse(Product.objects.filter(product_id=created.product_id).exists())
        for path in image_paths:
            self.assertFalse(os.path.exists(path))

    def test_protected_product_and_category_deactivate_on_delete(self):
        self.client.force_login(self.admin_user)

        img1 = ProductImage.objects.create(
            product=self.product,
            image=make_test_image('p1.png', 'PNG'),
            is_primary=True,
        )
        img2 = ProductImage.objects.create(
            product=self.product,
            image=make_test_image('p2.png', 'PNG'),
            is_primary=False,
        )
        img1_path = img1.image.path
        img2_path = img2.image.path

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
        # Images and disk files must remain intact when deactivated instead of deleted
        self.assertEqual(self.product.images.count(), 2)
        self.assertTrue(os.path.exists(img1_path))
        self.assertTrue(os.path.exists(img2_path))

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


class ProductImageManagementTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix='ecm_product_images_test_')
        self.media_override = override_settings(MEDIA_ROOT=self.temp_media)
        self.media_override.enable()
        self.addCleanup(self._cleanup_media)

        self.admin_user = User.objects.create_user(
            username='img_admin',
            email='img_admin@example.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        self.customer = User.objects.create_user(
            username='img_customer',
            email='img_customer@example.com',
            password='StrongPassword123!',
        )
        self.category = Category.objects.create(
            category_name='Electronics',
            category_description='Gadgets and peripherals',
        )

    def _cleanup_media(self):
        self.media_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def _product_payload(self, name='Mechanical Keyboard', **overrides):
        payload = {
            'product_name': name,
            'product_brand': 'Keychron',
            'product_category': self.category.category_id,
            'product_price': '5499.00',
            'product_stock': 15,
            'product_description': 'Hot-swappable mechanical keyboard',
            'is_active': True,
        }
        payload.update(overrides)
        return payload

    def _create_product_with_images(self, name='Smart Watch', count=3):
        product = Product.objects.create(
            product_name=name,
            product_brand='Garmin',
            product_price=Decimal('19999.00'),
            product_stock=8,
            product_category=self.category,
        )
        images = []
        for idx in range(count):
            img = ProductImage.objects.create(
                product=product,
                image=make_test_image(f'{name}_{idx}.png', 'PNG', color=(10 * idx, 80, 200)),
                is_primary=(idx == 0),
            )
            images.append(img)
        return product, images

    def test_create_with_2_images_succeeds(self):
        self.client.force_login(self.admin_user)
        payload = self._product_payload(
            name='Two Image Product',
            images=[
                make_test_image('front.jpg', 'JPEG'),
                make_test_image('side.webp', 'WEBP'),
            ],
            primary_image='new:1',
        )
        resp = self.client.post(reverse('admin_products'), payload)
        self.assertRedirects(resp, reverse('admin_products'))

        product = Product.objects.get(product_name='Two Image Product')
        self.assertEqual(product.images.count(), 2)
        self.assertEqual(product.images.filter(is_primary=True).count(), 1)
        primary = product.primary_image
        self.assertIsNotNone(primary)
        self.assertTrue(primary.image.name.endswith('.webp'))
        self.assertIn(f'products/{product.product_id}/images/', primary.image.name)
        self.assertEqual(product.sku, f'SKU-{product.product_id:06d}')

    def test_create_with_10_images_succeeds(self):
        self.client.force_login(self.admin_user)
        images = [
            make_test_image(f'photo_{i}.png', 'PNG', color=(i * 20, 100, 180))
            for i in range(10)
        ]
        payload = self._product_payload(
            name='Ten Image Product',
            images=images,
            primary_image='new:4',
        )
        resp = self.client.post(reverse('admin_product_create'), payload)
        product = Product.objects.get(product_name='Ten Image Product')
        self.assertRedirects(resp, reverse('admin_product_detail', args=[product.product_id]))
        self.assertEqual(product.images.count(), 10)
        self.assertEqual(product.images.filter(is_primary=True).count(), 1)

    def test_create_with_0_or_1_image_fails_and_creates_no_product(self):
        self.client.force_login(self.admin_user)

        resp_zero = self.client.post(reverse('admin_products'), self._product_payload(name='Zero Img'))
        self.assertEqual(resp_zero.status_code, 200)
        self.assertContains(resp_zero, 'at least 2 product images')
        self.assertFalse(Product.objects.filter(product_name='Zero Img').exists())

        resp_one = self.client.post(
            reverse('admin_products'),
            self._product_payload(name='One Img', images=[make_test_image('only.png', 'PNG')]),
        )
        self.assertEqual(resp_one.status_code, 200)
        self.assertContains(resp_one, 'at least 2 product images')
        self.assertFalse(Product.objects.filter(product_name='One Img').exists())

    def test_create_with_11_images_fails_and_creates_no_product(self):
        self.client.force_login(self.admin_user)
        images = [make_test_image(f'extra_{i}.jpg', 'JPEG') for i in range(11)]
        resp = self.client.post(
            reverse('admin_products'),
            self._product_payload(name='Eleven Img', images=images),
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'at most 10 product images')
        self.assertFalse(Product.objects.filter(product_name='Eleven Img').exists())

    def test_create_with_invalid_files_fails_and_creates_no_product(self):
        self.client.force_login(self.admin_user)

        # Case 1: Unsupported extension (.txt)
        txt_file = SimpleUploadedFile('notes.txt', b'plain text content', content_type='text/plain')
        resp_txt = self.client.post(
            reverse('admin_products'),
            self._product_payload(
                name='Bad Ext Product',
                images=[make_test_image('ok.png', 'PNG'), txt_file],
            ),
        )
        self.assertEqual(resp_txt.status_code, 200)
        self.assertContains(resp_txt, 'unsupported format')
        self.assertFalse(Product.objects.filter(product_name='Bad Ext Product').exists())

        # Case 2: Spoofed .jpg with non-image bytes (fails Pillow verification)
        fake_jpg = SimpleUploadedFile('fake.jpg', b'not really a jpeg image', content_type='image/jpeg')
        resp_fake = self.client.post(
            reverse('admin_products'),
            self._product_payload(
                name='Fake JPG Product',
                images=[make_test_image('ok2.png', 'PNG'), fake_jpg],
            ),
        )
        self.assertEqual(resp_fake.status_code, 200)
        self.assertContains(resp_fake, 'not a valid image file')
        self.assertFalse(Product.objects.filter(product_name='Fake JPG Product').exists())

        # Case 3: GIF renamed to .png (Pillow detects GIF format, not PNG)
        spoofed_gif = make_test_image('renamed.png', 'GIF')
        resp_gif = self.client.post(
            reverse('admin_products'),
            self._product_payload(
                name='Spoofed GIF Product',
                images=[make_test_image('ok3.png', 'PNG'), spoofed_gif],
            ),
        )
        self.assertEqual(resp_gif.status_code, 200)
        self.assertContains(resp_gif, 'not a valid JPG, PNG, or WEBP image')
        self.assertFalse(Product.objects.filter(product_name='Spoofed GIF Product').exists())

    def test_change_primary_demotes_previous_primary(self):
        self.client.force_login(self.admin_user)
        product, images = self._create_product_with_images(name='Mouse', count=3)

        edit_payload = self._product_payload(
            name=product.product_name,
            product_brand=product.product_brand,
            product_price=str(product.product_price),
            product_stock=product.product_stock,
            primary_image=f'existing:{images[2].id}',
        )
        resp = self.client.post(reverse('admin_product_edit', args=[product.product_id]), edit_payload)
        self.assertRedirects(resp, reverse('admin_products'))

        images[0].refresh_from_db()
        images[1].refresh_from_db()
        images[2].refresh_from_db()
        self.assertFalse(images[0].is_primary)
        self.assertFalse(images[1].is_primary)
        self.assertTrue(images[2].is_primary)
        self.assertEqual(product.images.filter(is_primary=True).count(), 1)

        # Also test standalone set-primary endpoint
        resp2 = self.client.post(
            reverse('admin_product_image_set_primary', args=[product.product_id, images[1].id]),
            {'next': 'detail'},
        )
        self.assertRedirects(resp2, reverse('admin_product_detail', args=[product.product_id]))
        images[1].refresh_from_db()
        images[2].refresh_from_db()
        self.assertTrue(images[1].is_primary)
        self.assertFalse(images[2].is_primary)
        self.assertEqual(product.images.filter(is_primary=True).count(), 1)

    def test_delete_primary_promotes_another_and_removes_file_from_disk(self):
        self.client.force_login(self.admin_user)
        product, images = self._create_product_with_images(name='Webcam', count=3)
        old_primary = images[0]
        old_primary_path = old_primary.image.path
        self.assertTrue(os.path.exists(old_primary_path))

        edit_payload = self._product_payload(
            name=product.product_name,
            product_brand=product.product_brand,
            product_price=str(product.product_price),
            product_stock=product.product_stock,
            delete_images=[str(old_primary.id)],
            primary_image=f'existing:{old_primary.id}',
        )
        resp = self.client.post(reverse('admin_product_edit', args=[product.product_id]), edit_payload)
        self.assertRedirects(resp, reverse('admin_products'))

        self.assertFalse(ProductImage.objects.filter(id=old_primary.id).exists())
        self.assertFalse(os.path.exists(old_primary_path))
        self.assertEqual(product.images.count(), 2)
        self.assertEqual(product.images.filter(is_primary=True).count(), 1)
        self.assertEqual(product.primary_image.id, images[1].id)

    def test_add_images_on_edit_and_enforce_max_10(self):
        self.client.force_login(self.admin_user)
        product, images = self._create_product_with_images(name='Headphones', count=8)

        # Adding 3 would make 11 -> rejected, count stays 8
        over_payload = self._product_payload(
            name=product.product_name,
            product_brand=product.product_brand,
            product_price=str(product.product_price),
            product_stock=product.product_stock,
            images=[make_test_image(f'over_{i}.jpg', 'JPEG') for i in range(3)],
        )
        resp_over = self.client.post(reverse('admin_product_edit', args=[product.product_id]), over_payload)
        self.assertEqual(resp_over.status_code, 200)
        self.assertContains(resp_over, 'at most 10 images')
        self.assertEqual(product.images.count(), 8)

        # Adding 2 makes 10 -> succeeds, and new image can be selected as primary
        ok_payload = self._product_payload(
            name=product.product_name,
            product_brand=product.product_brand,
            product_price=str(product.product_price),
            product_stock=product.product_stock,
            images=[
                make_test_image('add1.jpg', 'JPEG'),
                make_test_image('add2.webp', 'WEBP'),
            ],
            primary_image='new:1',
        )
        resp_ok = self.client.post(reverse('admin_product_edit', args=[product.product_id]), ok_payload)
        self.assertRedirects(resp_ok, reverse('admin_products'))
        self.assertEqual(product.images.count(), 10)
        self.assertEqual(product.images.filter(is_primary=True).count(), 1)
        self.assertTrue(product.primary_image.image.name.endswith('.webp'))

    def test_delete_images_enforces_min_2(self):
        self.client.force_login(self.admin_user)
        product, images = self._create_product_with_images(name='Tripod', count=2)
        path0 = images[0].image.path
        path1 = images[1].image.path

        # Attempt to delete 1 of 2 -> fails, neither DB row nor disk file removed
        fail_payload = self._product_payload(
            name=product.product_name,
            product_brand=product.product_brand,
            product_price=str(product.product_price),
            product_stock=product.product_stock,
            delete_images=[str(images[1].id)],
        )
        resp = self.client.post(reverse('admin_product_edit', args=[product.product_id]), fail_payload)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'between 2 and 10 images')
        self.assertEqual(product.images.count(), 2)
        self.assertTrue(os.path.exists(path0))
        self.assertTrue(os.path.exists(path1))

        # Standalone delete endpoint also blocks going below 2
        resp_del = self.client.post(
            reverse('admin_product_image_delete', args=[product.product_id, images[1].id])
        )
        self.assertRedirects(resp_del, reverse('admin_product_edit', args=[product.product_id]))
        self.assertEqual(product.images.count(), 2)

        # Deleting 1 while adding 1 simultaneously keeps count at 2 -> succeeds
        swap_payload = self._product_payload(
            name=product.product_name,
            product_brand=product.product_brand,
            product_price=str(product.product_price),
            product_stock=product.product_stock,
            delete_images=[str(images[1].id)],
            images=[make_test_image('replacement.png', 'PNG')],
        )
        resp_swap = self.client.post(reverse('admin_product_edit', args=[product.product_id]), swap_payload)
        self.assertRedirects(resp_swap, reverse('admin_products'))
        self.assertEqual(product.images.count(), 2)
        self.assertFalse(os.path.exists(path1))
        self.assertTrue(os.path.exists(path0))

    def test_edit_without_touching_images_keeps_all_images_intact(self):
        self.client.force_login(self.admin_user)
        product, images = self._create_product_with_images(name='Desk Lamp', count=3)
        original_ids = sorted(img.id for img in images)
        original_paths = [img.image.path for img in images]

        resp = self.client.post(
            reverse('admin_product_edit', args=[product.product_id]),
            self._product_payload(
                name='LED Desk Lamp Pro',
                product_brand='Philips',
                product_price='2499.00',
                product_stock=42,
            ),
        )
        self.assertRedirects(resp, reverse('admin_products'))

        product.refresh_from_db()
        self.assertEqual(product.product_name, 'LED Desk Lamp Pro')
        self.assertEqual(product.product_stock, 42)
        current_ids = sorted(product.images.values_list('id', flat=True))
        self.assertEqual(current_ids, original_ids)
        self.assertEqual(product.primary_image.id, images[0].id)
        for path in original_paths:
            self.assertTrue(os.path.exists(path))

    def test_list_shows_primary_thumbnail_sku_status_and_fallback(self):
        self.client.force_login(self.admin_user)
        product, images = self._create_product_with_images(name='Studio Mic', count=2)
        out_of_stock_product = Product.objects.create(
            product_name='Legacy Item',
            product_brand='Sony',
            product_price=Decimal('999.00'),
            product_stock=0,
            is_active=True,
            product_category=self.category,
        )
        inactive_product = Product.objects.create(
            product_name='Archived Item',
            product_brand='Sony',
            product_price=Decimal('499.00'),
            product_stock=10,
            is_active=False,
            product_category=self.category,
        )

        resp = self.client.get(reverse('admin_products'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, images[0].image.url)
        self.assertContains(resp, product.sku)
        self.assertContains(resp, out_of_stock_product.sku)
        self.assertContains(resp, 'placeholder.svg')
        self.assertContains(resp, 'Active')
        self.assertContains(resp, 'Out of Stock')
        self.assertContains(resp, 'Inactive')
        self.assertContains(resp, reverse('admin_product_detail', args=[product.product_id]))
        self.assertContains(resp, reverse('admin_product_edit', args=[product.product_id]))
        self.assertContains(resp, reverse('admin_product_delete', args=[product.product_id]))
        self.assertEqual(inactive_product.display_status, 'Inactive')

    def test_detail_shows_all_images_and_marks_primary(self):
        self.client.force_login(self.admin_user)
        product, images = self._create_product_with_images(name='4K Monitor', count=4)

        resp = self.client.get(reverse('admin_product_detail', args=[product.product_id]))
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'products/product_detail.html')
        self.assertContains(resp, product.product_name)
        self.assertContains(resp, product.sku)
        self.assertContains(resp, 'Primary')
        for img in images:
            self.assertContains(resp, img.image.url)
            # Ensure absolute filesystem paths are never exposed in HTML
            self.assertNotContains(resp, self.temp_media)

    def test_unauthorized_users_blocked_from_all_product_admin_views(self):
        product, images = self._create_product_with_images(name='Router', count=2)
        get_urls = [
            reverse('admin_products'),
            reverse('admin_product_create'),
            reverse('admin_product_detail', args=[product.product_id]),
            reverse('admin_product_edit', args=[product.product_id]),
        ]
        post_urls = [
            reverse('admin_products'),
            reverse('admin_product_create'),
            reverse('admin_product_edit', args=[product.product_id]),
            reverse('admin_product_delete', args=[product.product_id]),
            reverse('admin_product_image_set_primary', args=[product.product_id, images[1].id]),
            reverse('admin_product_image_delete', args=[product.product_id, images[1].id]),
        ]

        # Anonymous user redirected to login
        for url in get_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, msg=f'Anonymous GET {url} not redirected')
            self.assertIn(reverse('login_views'), resp.url)
        for url in post_urls:
            resp = self.client.post(url, {})
            self.assertEqual(resp.status_code, 302, msg=f'Anonymous POST {url} not redirected')
            self.assertIn(reverse('login_views'), resp.url)

        # Authenticated non-staff customer redirected to customer dashboard
        self.client.force_login(self.customer)
        for url in get_urls:
            resp = self.client.get(url)
            self.assertRedirects(resp, reverse('dashboard'))
        for url in post_urls:
            resp = self.client.post(url, {})
            self.assertRedirects(resp, reverse('dashboard'))

        # Verify nothing was mutated by unauthorized requests
        self.assertTrue(Product.objects.filter(product_id=product.product_id).exists())
        self.assertEqual(product.images.count(), 2)
        self.assertEqual(product.primary_image.id, images[0].id)
