"""Create compact A6 packing slips and shipping labels for Chap Alma orders."""
from __future__ import annotations

import html
import os
from datetime import datetime
from pathlib import Path
from typing import Iterable

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A6
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
    Image,
)

from prices import format_price


_FONT_NAME = "ChapAlmaUnicode"
_FONT_BOLD_NAME = "ChapAlmaUnicodeBold"


def _register_persian_fonts() -> tuple[str, str]:
    """Register a Unicode font with Persian glyphs; allow an explicit server path."""
    if _FONT_NAME in pdfmetrics.getRegisteredFontNames():
        return _FONT_NAME, _FONT_BOLD_NAME if _FONT_BOLD_NAME in pdfmetrics.getRegisteredFontNames() else _FONT_NAME

    candidates = [
        os.getenv("CHAPALMA_PDF_FONT"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    regular = next((Path(p) for p in candidates if p and Path(p).is_file() and "Bold" not in p and "arialbd" not in p.lower()), None)
    if regular is None:
        raise RuntimeError(
            "Persian PDF font not found. Install fonts-dejavu-core or set CHAPALMA_PDF_FONT."
        )
    pdfmetrics.registerFont(TTFont(_FONT_NAME, str(regular)))

    bold_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    bold = next((Path(p) for p in bold_candidates if Path(p).is_file()), None)
    if bold:
        pdfmetrics.registerFont(TTFont(_FONT_BOLD_NAME, str(bold)))
        return _FONT_NAME, _FONT_BOLD_NAME
    return _FONT_NAME, _FONT_NAME


def _rtl(value: object) -> str:
    text = str(value if value is not None else "")
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(text))
    except ImportError:
        # Dependencies are declared in requirements.txt; this fallback keeps
        # ASCII labels readable if a deployment has not installed them yet.
        return text


def _paragraph(value: object, style: ParagraphStyle) -> Paragraph:
    return Paragraph(html.escape(_rtl(value)).replace("\n", "<br/>"), style)


def _styles():
    regular, bold = _register_persian_fonts()
    return {
        "title": ParagraphStyle(
            "ChapAlmaTitle", fontName=bold, fontSize=13, leading=16,
            alignment=TA_CENTER, spaceAfter=3 * mm,
        ),
        "heading": ParagraphStyle(
            "ChapAlmaHeading", fontName=bold, fontSize=9, leading=12,
            alignment=TA_RIGHT, spaceAfter=2 * mm,
        ),
        "body": ParagraphStyle(
            "ChapAlmaBody", fontName=regular, fontSize=7.5, leading=10,
            alignment=TA_RIGHT,
        ),
        "small": ParagraphStyle(
            "ChapAlmaSmall", fontName=regular, fontSize=6.5, leading=8.5,
            alignment=TA_RIGHT,
        ),
        "center": ParagraphStyle(
            "ChapAlmaCenter", fontName=regular, fontSize=8, leading=10,
            alignment=TA_CENTER,
        ),
        "table": ParagraphStyle(
            "ChapAlmaTable", fontName=regular, fontSize=6.5, leading=8,
            alignment=TA_RIGHT,
        ),
    }



def _logo_flowable():
    """Load the optional Chap Alma logo from CHAPALMA_LOGO_PATH."""
    configured = os.getenv("CHAPALMA_LOGO_PATH", "").strip()
    if not configured:
        return None
    logo_path = Path(configured)
    if not logo_path.is_absolute():
        logo_path = Path(__file__).resolve().parent / logo_path
    if not logo_path.is_file():
        return None
    logo = Image(str(logo_path), width=28 * mm, height=16 * mm, kind="proportional")
    logo.hAlign = "CENTER"
    return logo


def _item_title(item: dict) -> str:
    return (
        item.get("title")
        or item.get("chapter")
        or item.get("file_name")
        or item.get("subject")
        or item.get("provider")
        or "محصول چاپی"
    )


def _item_detail_lines(item: dict) -> list[str]:
    """Build ordered, human-readable detail lines for a packing-slip item."""
    details = [_item_title(item)]
    if item.get("type") == "collection":
        if item.get("teacher"):
            details.append(f"استاد: {item['teacher']}")
        if item.get("subject"):
            details.append(f"درس: {item['subject']}")
        if item.get("grade"):
            details.append(f"پایه: {item['grade']}")
        if item.get("collection_chapter"):
            details.append(f"فصل: {item['collection_chapter']}")
        if item.get("print_type"):
            details.append(f"نوع چاپ: {item['print_type']}")
        details.append(f"صحافی: {item.get('binding') or 'بدون صحافی'}")
        quantity = max(1, int(item.get("quantity") or 1))
        row_total = int(item.get("price") or 0)
        details.append(f"قیمت هر نسخه: {format_price(row_total // quantity)}")
        details.append(f"تعداد نسخه: {quantity}")
        details.append(f"جمع ردیف: {format_price(row_total)}")
        return details

    if item.get("teacher"):
        details.append(f"استاد: {item['teacher']}")
    if item.get("grade"):
        details.append(f"پایه: {item['grade']}")
    if item.get("print_type"):
        details.append(str(item["print_type"]))
    if item.get("binding") and item["binding"] != "بدون صحافی":
        details.append(f"صحافی: {item['binding']}")
    return details


def create_order_documents(
    *,
    order_id: int,
    customer_name: str,
    phone: str,
    items: Iterable[dict],
    delivery: str,
    address: str | None,
    output_dir: str | os.PathLike,
) -> dict[str, str]:
    """Return generated A6 PDF paths. A shipping label is omitted for pickup orders."""
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    styles = _styles()
    item_rows = list(items or [])
    now_text = datetime.now().strftime("%Y-%m-%d %H:%M")

    packing_path = output / f"packing_slip_{order_id}.pdf"
    logo = _logo_flowable()
    packing = ([logo, Spacer(1, 2 * mm)] if logo else []) + [
        _paragraph("چاپ آلما", styles["title"]),
        _paragraph("برگه داخل بسته", styles["heading"]),
        _paragraph(f"شماره سفارش: {order_id}", styles["body"]),
        _paragraph(f"تاریخ ثبت: {now_text}", styles["body"]),
        _paragraph(f"نام مشتری: {customer_name or '—'}", styles["body"]),
        _paragraph(f"شماره تماس: {phone or '—'}", styles["body"]),
        Spacer(1, 2 * mm),
        _paragraph("اقلام سفارش", styles["heading"]),
    ]

    table_data = [[
        _paragraph("تعداد", styles["table"]),
        _paragraph("شرح سفارش", styles["table"]),
    ]]
    for item in item_rows:
        quantity = max(1, int(item.get("quantity") or 1))
        detail_parts = _item_detail_lines(item)
        detail_text = (
            "\n".join(detail_parts)
            if item.get("type") == "collection"
            else " — ".join(detail_parts)
        )
        table_data.append([
            _paragraph(quantity, styles["table"]),
            _paragraph(detail_text, styles["table"]),
        ])

    table = Table(table_data, colWidths=[15 * mm, 77 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), styles["table"].fontName),
        ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    packing.extend([
        table,
        Spacer(1, 3 * mm),
        _paragraph(f"روش دریافت: {delivery or '—'}", styles["body"]),
        Spacer(1, 3 * mm),
        _paragraph("از خرید شما سپاسگزاریم.", styles["center"]),
    ])

    doc = SimpleDocTemplate(
        str(packing_path), pagesize=A6,
        rightMargin=6 * mm, leftMargin=6 * mm,
        topMargin=6 * mm, bottomMargin=6 * mm,
        title=f"Chap Alma Packing Slip #{order_id}",
    )
    doc.build(packing)
    result = {"packing_slip": str(packing_path)}

    if delivery != "تحویل حضوری":
        label_path = output / f"shipping_label_{order_id}.pdf"
        label_logo = _logo_flowable()
        label = ([label_logo, Spacer(1, 2 * mm)] if label_logo else []) + [
            _paragraph("چاپ آلما", styles["title"]),
            _paragraph("برچسب گیرنده", styles["heading"]),
            Spacer(1, 3 * mm),
            _paragraph(f"گیرنده: {customer_name or '—'}", styles["body"]),
            Spacer(1, 2 * mm),
            _paragraph(f"شماره تماس: {phone or '—'}", styles["body"]),
            Spacer(1, 3 * mm),
            _paragraph("نشانی مقصد:", styles["heading"]),
            _paragraph(address or "نشانی در سفارش ثبت نشده است", styles["body"]),
            Spacer(1, 5 * mm),
            _paragraph(f"شماره سفارش: {order_id}", styles["heading"]),
        ]
        label_doc = SimpleDocTemplate(
            str(label_path), pagesize=A6,
            rightMargin=7 * mm, leftMargin=7 * mm,
            topMargin=8 * mm, bottomMargin=8 * mm,
            title=f"Chap Alma Shipping Label #{order_id}",
        )
        label_doc.build(label)
        result["shipping_label"] = str(label_path)

    return result
