import logging

from django.core.mail import EmailMessage, send_mail
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Order, PaymentAttempt
from .receipts import receipt_filename, receipt_pdf

logger = logging.getLogger(__name__)


def send_order_confirmation(order_id):
    order = Order.objects.select_related("user").prefetch_related("items").get(pk=order_id)
    lines = [f"Здравствуйте, {order.user.first_name or order.user.username}!", "", f"Заказ {order.number} оформлен."]
    for item in order.items.all():
        lines.append(f"- {item.product_name}: {item.quantity} шт. x {item.unit_price} руб.")
    lines.extend(("", f"Итого: {order.total} руб.", f"Способ получения: {order.get_fulfillment_display()}"))
    if order.delivery_address:
        lines.append(f"Адрес: {order.delivery_address}")
    lines.append("Перейдите в личный кабинет для тестовой оплаты.")
    try:
        send_mail(
            subject=f"AutoParts Hub — заказ {order.number}",
            message="\n".join(lines),
            from_email=None,
            recipient_list=[order.user.email],
        )
    except OSError:
        logger.exception("Не удалось отправить подтверждение заказа %s", order.number)


def send_payment_receipt(attempt_id):
    attempt = PaymentAttempt.objects.select_related("order__user").prefetch_related("order__items").get(pk=attempt_id)
    order = attempt.order
    if not order.user.email:
        return
    message = EmailMessage(
        subject=f"AutoParts Hub — чек тестовой оплаты {order.number}",
        body=f"Тестовая оплата заказа {order.number} подтверждена. Чек в PDF приложен к письму.",
        to=[order.user.email],
    )
    message.attach(receipt_filename(order), receipt_pdf(order, attempt), "application/pdf")
    message.send()


@receiver(post_save, sender=Order)
def order_created_email(sender, instance, created, **kwargs):
    if created:
        transaction.on_commit(lambda: send_order_confirmation(instance.pk))
