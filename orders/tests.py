from datetime import date
from decimal import Decimal

from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from catalog.models import Category, Manufacturer, Product, StockMovement

from .forms import PaymentForm
from .models import CartItem, Order, PaymentAttempt
from .services import StockError, add_to_cart, cancel_order, create_order, get_cart, process_payment, transition_order


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class OrderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="buyer", email="buyer@example.com", password="pass12345", first_name="Иван")
        self.other = User.objects.create_user(username="other", email="other@example.com", password="pass12345")
        self.admin = User.objects.create_user(username="admin", email="admin@example.com", password="pass12345", is_staff=True)
        category = Category.objects.create(name="Тормоза")
        manufacturer = Manufacturer.objects.create(name="Brembo", country="Италия")
        self.product = Product.objects.create(name="Колодки", category=category, manufacturer=manufacturer, sku="BR-1", price=Decimal("1000.00"), stock=5, description="Описание")
        self.second = Product.objects.create(name="Диск", category=category, manufacturer=manufacturer, sku="BR-2", price=Decimal("2000.00"), stock=1, description="Описание")

    def test_cart_rejects_more_than_stock(self):
        with self.assertRaises(StockError):
            add_to_cart(self.user, self.product, 6)

    def test_checkout_is_atomic_and_creates_snapshot_and_email(self):
        add_to_cart(self.user, self.product, 2)
        with self.captureOnCommitCallbacks(execute=True):
            order = create_order(self.user, "г. Муром, ул. Ленина, д. 1")
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)
        self.assertEqual(order.total, Decimal("2000.00"))
        self.assertEqual(order.items.get().product_name, "Колодки")
        self.assertFalse(CartItem.objects.filter(cart__user=self.user).exists())
        self.assertTrue(StockMovement.objects.filter(order=order, delta=-2).exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(order.number, mail.outbox[0].subject)

    def test_checkout_rolls_back_every_item_when_stock_is_missing(self):
        add_to_cart(self.user, self.product, 2)
        cart = get_cart(self.user)
        CartItem.objects.create(cart=cart, product=self.second, quantity=2)
        with self.assertRaises(StockError):
            create_order(self.user, "Адрес доставки")
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)
        self.assertEqual(Order.objects.count(), 0)

    def test_successful_and_failed_payments(self):
        add_to_cart(self.user, self.product, 1)
        order = create_order(self.user, "Адрес доставки")
        failed = process_payment(order, "4000000000000002")
        order.refresh_from_db()
        self.assertEqual(failed.status, PaymentAttempt.Status.FAILED)
        self.assertEqual(order.status, Order.Status.CREATED)
        success = process_payment(order, "4242424242424242")
        order.refresh_from_db()
        self.assertEqual(success.status, PaymentAttempt.Status.SUCCESS)
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertIsNotNone(order.paid_at)

    def test_receipt_download_and_email_require_successful_test_payment(self):
        add_to_cart(self.user, self.product, 2)
        order = create_order(self.user, "", fulfillment=Order.Fulfillment.PICKUP)
        payment_url = reverse("orders:payment", args=[order.pk])
        receipt_url = reverse("orders:receipt", args=[order.pk])
        detail_url = reverse("orders:detail", args=[order.pk])
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(receipt_url).status_code, 404)
        future_year = (date.today().year + 2) % 100
        card = {"cardholder": "TEST BUYER", "expiry": f"12/{future_year:02d}", "cvv": "123"}
        self.client.post(payment_url, {**card, "card_number": "4000000000000002"})
        self.assertEqual(self.client.get(receipt_url).status_code, 404)
        self.assertEqual(len(mail.outbox), 0)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(payment_url, {**card, "card_number": "4242424242424242"})
        self.assertRedirects(response, detail_url, fetch_redirect_response=False)
        self.assertContains(self.client.get(detail_url), "data-auto-download-receipt")
        repeated = self.client.get(detail_url)
        self.assertContains(repeated, "Скачать чек PDF")
        self.assertContains(repeated, order.payment_attempts.get(status=PaymentAttempt.Status.SUCCESS).number)
        self.assertContains(repeated, "Заказ готовится к выдаче")
        self.assertNotContains(repeated, "data-auto-download-receipt")

        pdf = self.client.get(receipt_url)
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        name = f"receipt-{order.number}.pdf"
        self.assertIn(name, pdf["Content-Disposition"])
        self.assertTrue(pdf.content.startswith(b"%PDF-"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        attachment = mail.outbox[0].attachments[0]
        self.assertEqual((attachment.filename, attachment.mimetype), (name, "application/pdf"))
        self.assertTrue(attachment.content.startswith(b"%PDF-"))
        self.client.post(payment_url, {**card, "card_number": "4242424242424242"})
        self.assertEqual(len(mail.outbox), 1)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(receipt_url).status_code, 404)

    def test_checkout_supports_pickup_without_an_address(self):
        self.client.force_login(self.user)
        add_to_cart(self.user, self.product, 1)
        url = reverse("orders:checkout")
        missing_address = self.client.post(url, {"fulfillment": Order.Fulfillment.DELIVERY, "delivery_address": ""})
        self.assertContains(missing_address, "Адрес доставки заполнен не полностью")
        self.assertFalse(Order.objects.exists())
        response = self.client.post(url, {"fulfillment": Order.Fulfillment.PICKUP, "delivery_address": "Старый адрес"})
        order = Order.objects.get(user=self.user)
        self.assertRedirects(response, reverse("orders:payment", args=[order.pk]), fetch_redirect_response=False)
        self.assertEqual(order.fulfillment, Order.Fulfillment.PICKUP)
        self.assertEqual(order.delivery_address, "")

    def test_delivery_requires_street_house_and_apartment_or_private_house(self):
        self.client.force_login(self.user)
        add_to_cart(self.user, self.product, 1)
        url = reverse("orders:checkout")
        shipping = {"fulfillment": Order.Fulfillment.DELIVERY, "delivery_address": "Муром, Орловская улица, ", "house": "12 к. 2", "apartment": "24"}
        cases = (
            {"delivery_address": "Муром"},
            {"delivery_address": "Владимирская область, Муром, "},
            {"delivery_address": "Владимирская область, Муром"},
            {"house": ""},
            {"house": "нет номера"},
            {"apartment": ""},
        )
        for invalid in cases:
            with self.subTest(invalid=invalid):
                response = self.client.post(url, {**shipping, **invalid})
                self.assertContains(response, "Адрес доставки заполнен не полностью")
                self.assertFalse(Order.objects.exists())
        response = self.client.post(url, shipping)
        order = Order.objects.get(user=self.user)
        self.assertRedirects(response, reverse("orders:payment", args=[order.pk]), fetch_redirect_response=False)
        self.assertEqual(order.delivery_address, "Муром, Орловская улица, д. 12 к. 2, кв. 24")
        add_to_cart(self.user, self.product, 1)
        response = self.client.post(url, {**shipping, "house": "12А", "apartment": "", "private_house": "on"})
        private = Order.objects.filter(user=self.user).exclude(pk=order.pk).get()
        self.assertRedirects(response, reverse("orders:payment", args=[private.pk]), fetch_redirect_response=False)
        self.assertEqual(private.delivery_address, "Муром, Орловская улица, д. 12А")

    def test_cancel_restock_is_applied_once(self):
        add_to_cart(self.user, self.product, 2)
        order = create_order(self.user, "Адрес доставки")
        cancel_order(order, self.user)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)
        with self.assertRaises(ValidationError):
            cancel_order(order, self.user)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)
        self.assertEqual(StockMovement.objects.filter(order=order, reason=StockMovement.Reason.CANCELLATION).count(), 1)

    def test_valid_status_transitions(self):
        add_to_cart(self.user, self.product, 1)
        order = create_order(self.user, "Адрес доставки")
        transition_order(order, Order.Status.PAID, self.admin)
        order.refresh_from_db()
        transition_order(order, Order.Status.DELIVERED, self.admin)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.DELIVERED)
        with self.assertRaises(ValidationError):
            transition_order(order, Order.Status.CANCELLED, self.admin)

    def test_another_user_cannot_view_order(self):
        add_to_cart(self.user, self.product, 1)
        order = create_order(self.user, "Адрес доставки")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("orders:detail", args=(order.pk,))).status_code, 404)

    def test_payment_form_validates_test_cards_and_expiry(self):
        future_year = (date.today().year + 2) % 100
        form = PaymentForm({"cardholder": "IVAN IVANOV", "card_number": "4242 4242 4242 4242", "expiry": f"12/{future_year:02d}", "cvv": "123"})
        self.assertTrue(form.is_valid(), form.errors)
        form = PaymentForm({"cardholder": "IVAN IVANOV", "card_number": "4111 1111 1111 1111", "expiry": f"12/{future_year:02d}", "cvv": "123"})
        self.assertFalse(form.is_valid())

    def test_only_repeat_buyers_get_demo_card_prefilled(self):
        add_to_cart(self.user, self.product, 1)
        first = create_order(self.user, "Адрес доставки")
        self.client.force_login(self.user)
        page = self.client.get(reverse("orders:payment", args=[first.pk]))
        self.assertNotContains(page, 'value="4242 4242 4242 4242"')
        process_payment(first, "4242424242424242")
        add_to_cart(self.user, self.product, 1)
        second = create_order(self.user, "Адрес доставки")
        url = reverse("orders:payment", args=[second.pk])
        page = self.client.get(url)
        self.assertContains(page, 'value="4242 4242 4242 4242"')
        self.assertContains(page, 'value="123"')
        invalid = self.client.post(url, {"cvv": "678"})
        self.assertNotContains(invalid, 'value="678"')
        add_to_cart(self.other, self.product, 1)
        other_order = create_order(self.other, "Адрес доставки")
        self.client.force_login(self.other)
        page = self.client.get(reverse("orders:payment", args=[other_order.pk]))
        self.assertNotContains(page, 'value="4242 4242 4242 4242"')

    def test_admin_buyer_pages_redirect_to_order_management(self):
        self.client.force_login(self.admin)
        self.assertRedirects(self.client.get(reverse("orders:history")), reverse("staff:order_list"))
        self.assertRedirects(self.client.get(reverse("orders:cart")), reverse("staff:order_list"))
