from io import BytesIO
from xml.sax.saxutils import escape

from django.conf import settings
from django.utils import timezone
from reportlab.graphics.shapes import Circle, Drawing, Line, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def receipt_filename(order):
    return f"receipt-{order.number}.pdf"


def payment_seal(tint):
    seal = Drawing(112, 112)
    for radius in (54, 49):
        seal.add(Circle(56, 56, radius, strokeColor=tint, strokeWidth=1, fillColor=None))
    for y, label, size in (
        (76, "AUTOPARTS HUB", 8.5),
        (58, "ДЕМО", 17),
        (38, "ОПЛАТА", 8),
        (27, "ПОДТВЕРЖДЕНА", 7.5),
    ):
        seal.add(String(56, y, label, textAnchor="middle", fontName="ReceiptSans-Bold",
                        fontSize=size, fillColor=tint))
    for y in (70, 50):
        seal.add(Line(25, y, 87, y, strokeColor=tint, strokeWidth=0.6))
    return seal


def receipt_pdf(order, attempt):
    fonts = settings.BASE_DIR / "static" / "fonts"
    pdfmetrics.registerFont(TTFont("ReceiptSans", str(fonts / "PTSans-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("ReceiptSans-Bold", str(fonts / "PTSans-Bold.ttf")))
    body = ParagraphStyle("ReceiptBody", fontName="ReceiptSans", fontSize=10, leading=14)
    title = ParagraphStyle("ReceiptTitle", parent=body, fontName="ReceiptSans-Bold", fontSize=19, leading=23)
    muted = ParagraphStyle("ReceiptNote", parent=body, textColor=colors.HexColor("#495967"))
    navy = colors.HexColor("#213943")
    brand = ParagraphStyle("ReceiptBrand", parent=title, textColor=navy, fontSize=24, leading=28)

    def money(value):
        return f"{value:,.2f}".replace(",", " ").replace(".", ",") + " ₽"

    paid_at = timezone.localtime(attempt.created_at).strftime("%d.%m.%Y %H:%M")
    rows = [["Товар / артикул", "Кол-во", "Цена", "Сумма"]]
    for item in order.items.all():
        product = escape(item.product_name) + "<br/>" + escape(item.sku)
        rows.append([Paragraph(product, body), str(item.quantity), money(item.unit_price), money(item.subtotal)])
    items = Table(rows, colWidths=[88 * mm, 18 * mm, 29 * mm, 34 * mm], repeatRows=1, hAlign="LEFT")
    items.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "ReceiptSans"),
        ("FONTNAME", (0, 0), (-1, 0), "ReceiptSans-Bold"),
        ("BACKGROUND", (0, 0), (-1, 0), navy),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#D5DEE4")),
    ]))

    buffer = BytesIO()
    pdf = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm,
                            title=f"Чек тестовой оплаты {order.number}", author="AutoParts Hub")
    confirmation = Table([[
        [
            Paragraph(f"Итого: {money(order.total)}", title),
            Spacer(1, 2 * mm),
            Paragraph(f"Оплата подтверждена · {attempt.number}", body),
            Spacer(1, 2 * mm),
            Paragraph(f"Для сверки откройте «Заказы» в AutoParts Hub и найдите {order.number}.", muted),
        ],
        payment_seal(navy),
    ]], colWidths=[127 * mm, 42 * mm], hAlign="LEFT", style=[
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ])
    pdf.build([
        Paragraph("AutoParts Hub", brand),
        Paragraph("Интернет-магазин автозапчастей", muted),
        Spacer(1, 3 * mm),
        Paragraph("Чек тестовой оплаты", title),
        Spacer(1, 3 * mm),
        Paragraph(f"Заказ {order.number} · Оплачен {paid_at} · Карта •••• {escape(attempt.card_last4)}", body),
        Paragraph(f"Способ получения: {order.get_fulfillment_display()}", body),
        Spacer(1, 5 * mm),
        items,
        Spacer(1, 4 * mm),
        confirmation,
        Paragraph("Демонстрационная операция. Денежные средства не списаны. "
                  "Документ не является фискальным чеком.", muted),
    ])
    return buffer.getvalue()
