import re
from datetime import date

from django import forms

from .models import Order


class CheckoutForm(forms.Form):
    fulfillment = forms.ChoiceField(
        label="Способ получения",
        choices=Order.Fulfillment.choices,
        initial=Order.Fulfillment.DELIVERY,
        required=False,
        widget=forms.Select(attrs={"class": "form-select", "data-order-fulfillment": ""}),
    )
    delivery_address = forms.CharField(
        label="Город или населённый пункт, улица",
        required=False,
        max_length=240,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2, "placeholder": "Например, Муром, Орловская улица"}),
    )
    house = forms.CharField(
        label="Дом", required=False, max_length=24,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "12 или 12 к. 2"}),
    )
    apartment = forms.CharField(
        label="Квартира", required=False, max_length=16,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Например, 24"}),
    )
    private_house = forms.BooleanField(
        label="Частный дом / без квартиры", required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def clean(self):
        cleaned = super().clean()
        if "fulfillment" not in cleaned:
            return cleaned
        method = cleaned["fulfillment"] or Order.Fulfillment.DELIVERY
        cleaned["fulfillment"] = method
        if method == Order.Fulfillment.PICKUP:
            cleaned["delivery_address"] = ""
            return cleaned

        # Address suggestions leave a trailing comma to continue typing.
        address = cleaned.get("delivery_address", "").rstrip(" ,")
        parts = [part.strip() for part in address.split(",")]
        region_only = len(parts) == 2 and re.search(
            r"^(?:респ(?:ублика)?\.?|ао)\s|(?:\s|^)(?:республика|обл\.?|область|край|округ|ао)$",
            parts[0], re.IGNORECASE,
        )
        if "delivery_address" in cleaned and (
            len(parts) not in (2, 3) or region_only or any(len(re.findall(r"[^\W\d_]", part)) < 2 for part in parts)
        ):
            self.add_error("delivery_address", "Укажите населённый пункт и улицу через запятую.")

        house = cleaned.get("house", "")
        number = r"[1-9][0-9]*[А-ЯЁA-Z]?(?:[/-][1-9][0-9]*[А-ЯЁA-Z]?)?"
        if "house" in cleaned and not re.fullmatch(
            rf"{number}(?:\s+(?:к(?:орпус)?|стр(?:оение)?)\.?\s*{number})?", house, re.IGNORECASE,
        ):
            self.add_error("house", "Введите номер дома, например 12, 12А или 12 к. 2.")
        private_house = cleaned.get("private_house", False)
        apartment = cleaned.get("apartment", "")
        if not private_house and "apartment" in cleaned and not re.fullmatch(number, apartment, re.IGNORECASE):
            self.add_error("apartment", "Укажите номер квартиры или отметьте «Частный дом / без квартиры».")
        if self.errors:
            self.add_error(None, "Адрес доставки заполнен не полностью. Проверьте отмеченные поля.")
        else:
            details = [*parts, f"д. {house}"]
            if not private_house:
                details.append(f"кв. {apartment}")
            cleaned["delivery_address"] = ", ".join(details)
        return cleaned


class PaymentForm(forms.Form):
    cardholder = forms.CharField(label="Имя на карте", max_length=100, widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}))
    card_number = forms.CharField(label="Номер тестовой карты", max_length=19, widget=forms.TextInput(attrs={"class": "form-control", "inputmode": "numeric", "autocomplete": "off", "pattern": r"[0-9 ]{16,19}", "placeholder": "4242 4242 4242 4242"}))
    expiry = forms.CharField(label="Срок", max_length=5, widget=forms.TextInput(attrs={"class": "form-control", "inputmode": "numeric", "pattern": r"(0[1-9]|1[0-2])/[0-9]{2}", "placeholder": "12/30"}))
    cvv = forms.CharField(label="CVV", max_length=3, widget=forms.PasswordInput(attrs={"class": "form-control", "inputmode": "numeric", "pattern": r"[0-9]{3}", "autocomplete": "off"}))

    @classmethod
    def with_demo_card(cls):
        form = cls(initial={
            "cardholder": "TEST CUSTOMER",
            "card_number": "4242 4242 4242 4242",
            "expiry": f"12/{(date.today().year + 4) % 100:02d}",
            "cvv": "123",
        })
        # Render only the fixed demo CVV on a fresh GET. Bound forms still
        # suppress any value a buyer submits.
        form.fields["cvv"].widget.render_value = True
        return form

    def clean_card_number(self):
        number = re.sub(r"\s+", "", self.cleaned_data["card_number"])
        if not number.isdigit() or len(number) != 16 or not self._luhn(number):
            raise forms.ValidationError("Введите корректный 16-значный номер карты.")
        if number not in {"4242424242424242", "4000000000000002"}:
            raise forms.ValidationError("Используйте одну из тестовых карт, указанных на странице.")
        return number

    def clean_expiry(self):
        value = self.cleaned_data["expiry"]
        match = re.fullmatch(r"(0[1-9]|1[0-2])/(\d{2})", value)
        if not match:
            raise forms.ValidationError("Формат срока: ММ/ГГ.")
        month, year = int(match.group(1)), 2000 + int(match.group(2))
        today = date.today()
        if (year, month) < (today.year, today.month):
            raise forms.ValidationError("Срок действия карты истёк.")
        return value

    def clean_cvv(self):
        value = self.cleaned_data["cvv"]
        if not value.isdigit() or len(value) != 3:
            raise forms.ValidationError("CVV должен содержать 3 цифры.")
        return value

    @staticmethod
    def _luhn(number):
        digits = [int(char) for char in number]
        checksum = 0
        parity = len(digits) % 2
        for index, digit in enumerate(digits):
            if index % 2 == parity:
                digit *= 2
                if digit > 9:
                    digit -= 9
            checksum += digit
        return checksum % 10 == 0


class OrderStatusForm(forms.Form):
    status = forms.ChoiceField(label="Новый статус", choices=(), widget=forms.Select(attrs={"class": "form-select"}))

    def __init__(self, *args, order=None, **kwargs):
        super().__init__(*args, **kwargs)
        transitions = {
            "created": (("paid", "Оплачен"), ("cancelled", "Отменён")),
            "paid": (("delivered", "Выдан" if order and order.fulfillment == Order.Fulfillment.PICKUP else "Доставлен"), ("cancelled", "Отменён")),
        }
        self.fields["status"].choices = transitions.get(order.status if order else "", ())
