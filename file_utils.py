"""ابزار شمارش تعداد صفحات فایل ورد و پی‌دی‌اف."""

import zipfile
from xml.etree import ElementTree as ET

MAX_FILE_SIZE_MB = 20
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024


class PageCountError(Exception):
    pass


def count_docx_pages(path: str) -> int:
    """تعداد صفحات فایل ورد را از متادیتای داخلی فایل می‌خواند."""
    try:
        with zipfile.ZipFile(path) as z:
            with z.open("docProps/app.xml") as f:
                tree = ET.parse(f)
    except (KeyError, zipfile.BadZipFile):
        raise PageCountError(
            "نتونستم تعداد صفحات این فایل ورد رو تشخیص بدم. "
            "لطفاً یک‌بار فایل رو با نرم‌افزار Word باز و ذخیره کن و دوباره بفرست."
        )
    ns = {"ep": "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"}
    pages_el = tree.find("ep:Pages", ns)
    if pages_el is None or not pages_el.text or not pages_el.text.isdigit():
        raise PageCountError(
            "نتونستم تعداد صفحات این فایل ورد رو تشخیص بدم. "
            "لطفاً یک‌بار فایل رو با نرم‌افزار Word باز و ذخیره کن و دوباره بفرست."
        )
    return int(pages_el.text)


def count_pdf_pages(path: str) -> int:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise PageCountError(
            "کتابخانه pypdf روی سرور نصب نیست. برای شمارش صفحات pdf باید "
            "دستور `pip install pypdf --break-system-packages` رو اجرا کنی."
        )
    try:
        return len(PdfReader(path).pages)
    except Exception:
        raise PageCountError("این فایل PDF قابل خواندن نبود (ممکنه خراب یا رمزگذاری‌شده باشه).")


def count_pages(path: str, file_name: str) -> int:
    lower = file_name.lower()
    if lower.endswith(".pdf"):
        return count_pdf_pages(path)
    if lower.endswith(".docx"):
        return count_docx_pages(path)
    raise PageCountError(
        "فقط فایل‌های Word (.docx) و PDF (.pdf) پذیرفته می‌شن. "
        "لطفاً فایل رو با یکی از این دو فرمت بفرست."
    )
