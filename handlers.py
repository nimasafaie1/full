import asyncio
import logging
import math
import os
import re
import tempfile
import uuid
from datetime import datetime

import httpx
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove, Update
from telegram.error import BadRequest, NetworkError, RetryAfter
from telegram.ext import ContextTypes, ConversationHandler

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# پیام یکنواخت برای خطاهای پیش‌بینی‌نشده
#
# هیچ traceback، نام فایل یا جزئیات داخلی نباید به کاربر نشان داده شود؛ فقط
# یک پیام کوتاه فارسی. جزئیات کامل در لاگ سرور می‌ماند.
# ---------------------------------------------------------------------------
UNEXPECTED_ERROR_MESSAGE = (
    "⚠️ خطایی در پردازش پیام شما رخ داد و این مرحله انجام نشد.\n\n"
    "لطفاً دوباره تلاش کنید؛ اگر مشکل تکرار شد به پشتیبانی اطلاع دهید."
)


async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    error handler سراسری.

    هر استثنایی که از هندلرها بیرون بزند اینجا می‌آید، به‌جای اینکه بی‌صدا
    از دست برود یا متن فنی به کاربر نشان داده شود.

    کارها:
      • ثبت کامل خطا (با traceback) فقط در لاگ سرور،
      • ارسال یک پیام فارسی کوتاه و بدون جزئیات فنی به کاربر،
      • بازگرداندن وضعیت ConversationHandler به END تا گفتگوی ناقص جا نماند،
      • خودِ handler هرگز نباید استثنا بدهد.
    """
    error = getattr(context, "error", None)

    logger.error(
        "خطای مدیریت‌نشده در پردازش آپدیت: %s: %s",
        type(error).__name__ if error else "UnknownError",
        error,
        exc_info=error,
    )

    # عمداً user_data پاک نمی‌شود: ممکن است سبد یا اطلاعات سفارشِ در جریان
    # (مثلاً فیش پرداختِ در انتظار بررسی) آنجا باشد و از دست رفتنش اشتباه است.
    message = getattr(update, "effective_message", None)
    if message is None:
        callback = getattr(update, "callback_query", None)
        message = getattr(callback, "message", None) if callback else None

    if message is None:
        return

    try:
        await message.reply_text(UNEXPECTED_ERROR_MESSAGE + _support_contact_suffix())
    except Exception as exc:
        logger.error(
            "ارسال پیام خطا به کاربر ناموفق بود: %s: %s", type(exc).__name__, exc
        )


from states import (
    NAME,
    CHOOSING_GRADE,
    CHOOSING_CHAPTER,
    CHOOSING_COLOR,
    CHOOSING_NAZARI_GRADE,
    CHOOSING_NAZARI_BOOKLET,
    CHOOSING_KOUSHKI_BOOKLET,
    CHOOSING_KOUSHKI_COLOR,
    CHOOSING_ADD_MORE,
    ORDER_ENTRY,
    CHOOSING_DISCOUNT,
    WAITING_DISCOUNT_CODE,
    CHOOSING_DELIVERY,
    CHOOSING_DELIVERY_LOCATION,
    WAITING_ADDRESS,
    WAITING_PHONE,
    WAITING_RECEIPT,
    WAITING_FILE,
    CHOOSING_FILE_OPTION,
    CHOOSING_BINDING,
    CHOOSING_EXAM_PROVIDER,
    CHOOSING_EXAM_SUBJECT,
    CHOOSING_EXAM_GRADE,
    CHOOSING_EXAM_DATE,
    CHOOSING_EXAM_ACTION,
    CHOOSING_EXAM_ANSWER_INCLUDE,
    CHOOSING_EXAM_QUANTITY,
    WAITING_EXAM_QUANTITY_CUSTOM,
    WAITING_COLLECTION_QUANTITY,
    ADMIN_SPECIAL_COLLECTION_METADATA,
    ADMIN_SPECIAL_COLLECTION_FILE,
    CHOOSING_EXAM_MAZ_TYPE,
    CHOOSING_EXAM_MAZ_FIELD,
    CHOOSING_EXAM_MAZ_GRADE,
    CHOOSING_EXAM_KHEILI_GRADE,
    CHOOSING_EXAM_KHEILI_FIELD,
    ADMIN_EXAM_PROVIDER,
    ADMIN_EXAM_SUBJECT,
    ADMIN_EXAM_GRADE,
    ADMIN_EXAM_DATE,
    ADMIN_EXAM_QUESTION_FILE,
    ADMIN_EXAM_ANSWER_FILE,
    ADMIN_BOOKLET_TEACHER,
    ADMIN_BOOKLET_SUBJECT,
    ADMIN_BOOKLET_GRADE,
    ADMIN_BOOKLET_CHAPTER,
    ADMIN_BOOKLET_TITLE,
    ADMIN_BOOKLET_VERSIONS,
    ADMIN_EMAMI_CHEMISTRY_FILE,
    CHOOSING_KONKUR_TYPE,
    CHOOSING_KONKUR_YEAR,
    CHOOSING_KONKUR_SESSION,
    CHOOSING_KONKUR_SUBJECT,
    CHOOSING_KONKUR_ACTION,
    CHOOSING_EXAM_FINAL_ARCHIVE,
    CHOOSING_EXAM_AHRAM_GRADE,
    WAITING_RESUBMITTED_RECEIPT,
)
from database import (
    save_user,
    get_user,
    update_user_phone,
    save_order_with_items,
    save_payment,
    save_chapter_interest,
    get_discount_code,
    increment_discount_usage,
    get_orders_by_user,
    get_uninotified_interest,
    mark_interest_notified,
    save_exam,
    get_unique_exam_dates,
    get_exam,
    get_final_exam_archive,
    get_konkur_exam,
    get_konkur_years,
    get_konkur_sessions,
    save_konkur_exam,
    update_konkur_question_file,
    update_konkur_answer_file,
    save_booklet,
    booklet_exists,
    get_booklets_by_teacher_grade_chapter,
    get_booklets_by_teacher,
    get_booklet_by_id,
    get_booklet_price,
    get_booklet_options,
    count_total_users,
    count_users_with_phone,
    count_total_orders,
    count_orders_today,
    count_dau,
    count_mau,
    count_new_users,
    record_user_activity,
    get_local_date,
    record_analytics_event,
    record_order_analytics,
    record_order_payment_analytics,
    get_analytics_report,
    recover_missing_order_analytics,
)
from prices import (
    CHAPTERS,
    TEACHERS,
    GRADES,
    get_jozve_price,
    get_nazari_booklet_price,
    get_binding_options,
    format_price,
    get_custom_print_price,
    get_delivery_fee,
    get_exam_print_price_per_page,
    is_final_exam_provider,
    FINAL_EXAM_GRADE,
    FINAL_EXAM_ARCHIVE_BUTTON,
    get_exam_subjects,
    MAZ_SUBJECTS,
    EXAM_PROVIDERS,
    KONKUR_PROVIDER,
    KONKUR_TYPES,
    KONKUR_SUBJECTS,
    KONKUR_SESSIONS,
    get_konkur_session_value,
    get_konkur_session_label,
)
from file_utils import count_pages, PageCountError, MAX_FILE_SIZE_MB, MAX_FILE_SIZE_BYTES
from keyboards import (
    main_keyboard,
    grade_keyboard,
    grade_from_label,
    chapter_keyboard,
    chapter_from_label,
    special_pdf_collection_label,
    chapters_for_teacher_grade,
    color_keyboard,
    color_from_label,
    delivery_keyboard,
    delivery_location_keyboard,
    file_option_keyboard,
    file_option_from_label,
    teacher_from_label,
    nazari_booklet_keyboard,
    nazari_booklet_from_label,
    koushki_booklet_keyboard,
    koushki_booklet_from_label,
    koushki_booklet_print_keyboard,
    koushki_booklet_print_from_label,
    RESTART_BUTTON,
    BACK_BUTTON,
    restart_keyboard,
    CUSTOM_FILE_BUTTON,
    is_chapter_locked_label,
    add_more_keyboard,
    ADD_MORE_BUTTON,
    FINISH_ORDER_BUTTON,
    binding_keyboard,
    binding_from_label,
    discount_prompt_keyboard,
    HAVE_DISCOUNT_BUTTON,
    NO_DISCOUNT_BUTTON,
    EXAMS_BUTTON,
    exam_provider_keyboard,
    provider_from_label,
    provider_label,
    exam_subject_keyboard,
    subject_from_label,
    subject_label,
    exam_grade_keyboard,
    exam_grade_from_label,
    exam_date_keyboard,
    exam_date_from_label,
    exam_after_file_keyboard,
    PRINT_THIS_FILE_BUTTON,
    EMAMI_CHEMISTRY_COLLECTION_BUTTON,
    PRINT_PENDING_FILE_BUTTON,
    exam_answer_keyboard,
    WITH_ANSWER_BUTTON,
    ONLY_QUESTION_BUTTON,
    exam_quantity_keyboard,
    quantity_from_label,
    CUSTOM_QUANTITY_BUTTON,
    admin_skip_keyboard,
    ADMIN_SKIP_BUTTON,
    remove_keyboard,
    exam_maz_type_keyboard,
    exam_field_keyboard,
    exam_maz_grade_keyboard,
    konkur_type_keyboard,
    konkur_type_from_label,
    konkur_year_keyboard,
    konkur_year_from_label,
    konkur_session_keyboard,
    konkur_subject_keyboard,
    konkur_subject_from_label,
    konkur_action_keyboard,
    konkur_action_from_label,
    KONKUR_PROVIDER_BUTTON,
    FINAL_EXAM_ARCHIVE_BUTTON,
    final_exam_archive_keyboard,
    final_exam_archive_from_label,
    _nav_rows,
)
from config import GROUP_ID, ADMIN_IDS, OWNER_IDS, is_admin_user, is_owner_user


def _support_contact_suffix() -> str:
    """Expose only configured support IDs in customer-facing help/error messages."""
    ids = sorted(set(ADMIN_IDS) | set(OWNER_IDS))
    if not ids:
        return "\n\nلطفاً از طریق راه ارتباطی رسمی چاپ آلما پیگیری کنید."
    return "\n\nشناسه تلگرام ادمین برای پیگیری: " + "، ".join(str(value) for value in ids)


# ---------------------------------------------------------------------------
# کنترل دسترسی ادمین
#
# مجوز بر اساس Telegram user ID است (نه Chat ID گروه). حتی اگر دستور از داخل
# گروه مجاز ارسال شود، فقط user ID های موجود در ADMIN_IDS اجازه‌ی اجرا دارند.
# پیام خطا هیچ اطلاعات حساسی افشا نمی‌کند.
# ---------------------------------------------------------------------------

ADMIN_DENIED_MESSAGE = (
    "⛔️ این دستور فقط برای ادمین‌های ربات مجاز است."
)


async def _require_admin(update: Update) -> bool:
    """
    اگر کاربر ادمین نباشد پیام مناسب می‌دهد و False برمی‌گرداند.
    هیچ داده‌ای در این مسیر نمایش داده نمی‌شود.
    """
    user = update.effective_user
    if user is not None and is_admin_user(user.id):
        return True

    message = getattr(update, "effective_message", None)
    if message is not None:
        try:
            await message.reply_text(ADMIN_DENIED_MESSAGE)
        except Exception:
            pass
    return False


async def _require_owner(update: Update) -> bool:
    """
    اگر کاربر مالک ربات نباشد پیام مناسب می‌دهد و False برمی‌گرداند.
    هیچ داده‌ای در این مسیر نمایش داده نمی‌شود.
    """
    user = update.effective_user
    if user is not None and is_owner_user(user.id):
        return True

    message = getattr(update, "effective_message", None)
    if message is not None:
        try:
            await message.reply_text("⛔️ این دستور فقط برای مالک ربات مجاز است.")
        except Exception:
            pass
    return False


# ---------------------------------------------------------------------------
# ثبت رویدادهای تحلیلی بدون تأثیر روی روند خرید در صورت خطای آمارگیری
# ---------------------------------------------------------------------------

def _start_analytics_session(context):
    session_id = uuid.uuid4().hex
    context.user_data["analytics_session_id"] = session_id
    return session_id


def _track_analytics(update, context, event_type, section, **fields):
    user = getattr(update, "effective_user", None)
    if user is None:
        return False
    session_id = context.user_data.get("analytics_session_id")
    if not session_id:
        session_id = _start_analytics_session(context)
    try:
        return record_analytics_event(
            telegram_id=user.id,
            session_id=session_id,
            event_type=event_type,
            section=section,
            **fields,
        )
    except Exception:
        logger.exception("ثبت رویداد تحلیلی ناموفق بود: %s", event_type)
        return False

# ---------------------------------------------------------------------------
# مهلت پرداخت برای سبدهای بدون رسید (بدون ساخت سفارش/پرداخت موقت)
# ---------------------------------------------------------------------------
PAYMENT_PROMPT_TIMEOUT_SECONDS = 60 * 60
ABANDONED_DRAFT_TTL_SECONDS = 7 * 24 * 60 * 60
CHECKOUT_RESUME_CALLBACK = "checkout_resume"


def _checkout_is_expired(user_data, now=None):
    expires_at = user_data.get("payment_prompt_expires_at")
    if not expires_at:
        return False
    now = now if now is not None else datetime.now().timestamp()
    return now >= float(expires_at)


def _record_checkout_cart_events(user_id, user_data, event_type, cycle=None):
    """ثبت رویداد برای هر آیتم سبد؛ بدون ساخت order/payment یا شناسه سفارش."""
    cart = user_data.get("cart")
    if not isinstance(cart, list):
        return 0
    base_session = user_data.get("analytics_session_id")
    if not base_session:
        base_session = uuid.uuid4().hex
        user_data["analytics_session_id"] = base_session
    session_id = base_session
    inserted = 0
    for index, item in enumerate(cart):
        if not isinstance(item, dict):
            continue
        # تضمین می‌کند رویدادهای checkout و order_created برای هر آیتم
        # در یک session تحلیلی باقی بمانند.
        if not item.get("_analytics_session_id"):
            item["_analytics_session_id"] = base_session
        item_type = item.get("type")
        section = ("exam" if item_type == "exam" else
                   "booklet" if item_type in ("jozve", "nazari") else
                   "custom" if item_type == "custom" else "other")
        try:
            inserted += bool(record_analytics_event(
                telegram_id=user_id,
                session_id=session_id,
                event_type=event_type,
                section=section,
                teacher=item.get("teacher"),
                provider=item.get("provider"),
                grade=item.get("grade"),
                subject=item.get("subject"),
                item_key=item.get("exam_date") or item.get("chapter") or item.get("file_name"),
                item_id=item.get("exam_id"),
                item_index=index,
                amount=item.get("price") or 0,
            ))
        except Exception:
            logger.exception("ثبت رویداد checkout برای کاربر %s ناموفق بود", user_id)
    return inserted


def _positive_count(value):
    """تبدیل تعداد صفحات/نسخه به عدد مثبت؛ برخلاف _positive_int مقدار عددی را نگه می‌دارد."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return 0
    return parsed if parsed > 0 else 0


def _calculate_current_cart_prices(cart):
    """قیمت روز همه اقلام سبد را محاسبه می‌کند؛ تا تأیید اطلاع‌رسانی هیچ تغییری اعمال نمی‌شود."""
    if not isinstance(cart, list) or not cart:
        return False, [], "سبد خرید خالی است."

    updates = []
    for item in cart:
        if not isinstance(item, dict):
            return False, [], "اطلاعات یکی از اقلام سبد معتبر نیست."

        item_type = item.get("type")
        new_price = None
        extra = {}

        if item_type == "jozve":
            color = item.get("print_type")
            if color not in ("رنگی", "سیاه‌وسفید"):
                return False, [], "نوع چاپ یکی از جزوه‌ها مشخص نیست."
            if item.get("booklet_id"):
                booklet = get_booklet_by_id(item["booklet_id"])
                price_key = "price_color" if color == "رنگی" else "price_bw"
                available_key = "has_color" if color == "رنگی" else "has_bw"
                new_price = (
                    booklet.get(price_key)
                    if booklet and booklet.get(available_key)
                    else None
                )
            else:
                new_price = get_jozve_price(
                    item.get("teacher"), item.get("grade"), item.get("chapter"), color
                )

        elif item_type == "nazari":
            new_price = get_nazari_booklet_price(
                item.get("chapter"), item.get("grade")
            )

        elif item_type == "exam":
            exam = get_exam(item.get("exam_id"))
            if not exam:
                return False, [], f"آزمون «{item.get('chapter') or 'بدون عنوان'}» دیگر در آرشیو موجود نیست."
            question_pages = _positive_count(exam.get("question_pages"))
            answer_included = "پاسخنامه" in (item.get("chapter") or "")
            answer_pages = _positive_count(exam.get("answer_pages")) if answer_included else 0
            if not question_pages or (answer_included and not answer_pages):
                return False, [], f"اطلاعات صفحات آزمون «{item.get('chapter') or 'بدون عنوان'}» کامل نیست."
            quantity = max(1, _positive_count(item.get("quantity")) or 1)
            side = "پشت‌ورو"
            per_page = get_exam_print_price_per_page(side)
            units = math.ceil(question_pages / 2) + math.ceil(answer_pages / 2)
            new_price = per_page * units * quantity
            chapter = f"{exam['subject']} - {exam['exam_date']}"
            if answer_included:
                chapter += " + پاسخنامه"
            extra.update({
                "pages": question_pages + answer_pages,
                "chapter": chapter,
                "teacher": exam.get("provider"),
                "grade": exam.get("grade"),
                "provider": exam.get("provider"),
                "subject": exam.get("subject"),
                "exam_date": exam.get("exam_date"),
            })

        elif item_type in ("custom", "collection"):
            pages = _positive_count(item.get("pages"))
            print_type = item.get("print_type") or ""
            label = item.get("title") or item.get("file_name") or "فایل"
            if item_type == "collection":
                from database import get_special_pdf_collection_by_id
                collection = get_special_pdf_collection_by_id(item.get("collection_id"))
                if not collection:
                    return False, [], f"مجموعه «{label}» دیگر در سامانه موجود نیست."
            try:
                color, side = print_type.split(" - ", 1)
            except ValueError:
                return False, [], f"نوع چاپ فایل «{label}» مشخص نیست."
            if not pages or color not in ("رنگی", "سیاه‌وسفید") or side not in ("پشت‌ورو", "تک‌رو"):
                return False, [], f"اطلاعات چاپ فایل «{label}» معتبر نیست."
            quantity = max(1, _positive_count(item.get("quantity")) or 1)
            units = math.ceil(pages / 2) if side == "پشت‌ورو" else pages
            new_price = units * get_custom_print_price(color, side) * quantity
            binding = item.get("binding") or "بدون صحافی"
            binding_options = dict(get_binding_options(pages))
            if binding not in binding_options:
                return False, [], f"گزینه صحافی فایل «{label}» دیگر قابل انتخاب نیست."
            new_price += binding_options[binding] * quantity

        else:
            return False, [], "نوع یکی از اقلام سبد برای به‌روزرسانی قیمت شناخته‌شده نیست."

        if new_price is None:
            return False, [], f"قیمت فعلی «{item.get('chapter') or item.get('file_name') or 'یکی از اقلام'}» در دسترس نیست."

        old_price = int(item.get("price") or 0)
        updates.append({
            "item": item,
            "old_price": old_price,
            "new_price": int(new_price),
            "extra": extra,
            "description": _item_line(item).rsplit(" — ", 1)[0],
        })

    return True, updates, None


def _price_change_notice(updates):
    changed = [entry for entry in updates if entry["old_price"] != entry["new_price"]]
    if not changed:
        return None
    lines = [
        "📢 اطلاع‌رسانی تغییر قیمت سفارش قبلی",
        "",
        "از زمان ثبت سبد قبلی تا امروز، قیمت بعضی از اقلام تغییر کرده است. چون هنوز رسیدی برای این سفارش ثبت نشده بود، قیمت این اقلام بر اساس نرخ فعلی محاسبه می‌شود.",
        "",
        "🔄 تغییرات قیمت:",
    ]
    for entry in changed:
        lines.append(
            f"• {entry['description']}\n  {format_price(entry['old_price'])} ← {format_price(entry['new_price'])}"
        )
    lines.extend([
        "",
        "این پیام را جداگانه فرستادیم تا دلیل تفاوت مبلغ برایتان روشن باشد. مبلغ نهایی جدید در پیام بعدی نمایش داده می‌شود.",
        "لطفاً پیش از واریز، مبلغ جدید را بررسی کنید. اگر مایل به ادامه سفارش نیستید، پرداختی انجام ندهید.",
    ])
    return "\n".join(lines)


def _apply_current_cart_prices(updates):
    for entry in updates:
        entry["item"]["price"] = entry["new_price"]
        entry["item"].update(entry["extra"])


def _refresh_checkout_amounts(user_data):
    """مبلغ پایه را از سبدِ به‌روزشده و تخفیف/هزینه ارسال را از قواعد فعلی دوباره محاسبه می‌کند."""
    cart = user_data.get("cart")
    checkout = user_data.get("checkout")
    if not isinstance(cart, list) or not isinstance(checkout, dict) or not cart:
        return False, False
    base = sum(max(0, int(item.get("price") or 0)) for item in cart if isinstance(item, dict))
    checkout["base_price"] = base
    discount_was_removed = False
    code = checkout.get("discount_code")
    if code:
        current_discount = get_discount_code(code)
        if current_discount is None:
            checkout["discount_code"] = None
            checkout["discount_amount"] = 0
            discount_was_removed = True
        elif current_discount.get("percent"):
            checkout["discount_amount"] = round(base * current_discount["percent"] / 100)
        else:
            checkout["discount_amount"] = current_discount.get("amount") or 0
    else:
        checkout["discount_amount"] = 0
    if checkout.get("delivery") == "ارسال به آموزشگاه پگاه و پویا":
        checkout["delivery_fee"] = get_delivery_fee()
    else:
        checkout["delivery_fee"] = 0
    _recompute_price(checkout)
    return True, discount_was_removed


async def _send_payment_prompt(message, context, resumed=False, user_id=None):
    from config import CARD_NUMBER, CARD_HOLDER

    user_data = context.user_data
    user_data.setdefault("draft_created_at", datetime.now().timestamp())
    if user_id is None:
        user = getattr(message, "from_user", None)
        user_id = getattr(user, "id", None)
    current_generation = max(
        int(user_data.get("checkout_generation", 0) or 0),
        int(user_data.get("payment_prompt_cycle", 0) or 0),
    )
    if user_id is not None:
        from database import next_checkout_cycle
        cycle = next_checkout_cycle(int(user_id), minimum_current=current_generation)
    else:
        cycle = current_generation + 1
    user_data["checkout_generation"] = cycle
    user_data["payment_prompt_cycle"] = cycle
    checkout = user_data.get("checkout") or {}
    pickup_info = ""
    if checkout.get("delivery") == "تحویل حضوری":
        pickup_info = (
            "\n\n🏪 محل تحویل حضوری:\n"
            "میدان کاخ، پاساژ سرمایه، طبقه همکف، واحد ۱۶، چاپ آلما\n"
            "🕚 ساعت مراجعه: همه‌روزه از ۱۱:۰۰ تا ۱۹:۰۰"
        )
    if not CARD_NUMBER:
        text = (
            "✅ اطلاعات سفارش شما ثبت شد.\n\n"
            f"💳 مبلغ نهایی {format_price(checkout.get('price'))} — "
            "شماره کارت در حال حاضر تنظیم نشده است؛ لطفاً برای دریافت شماره کارت "
            "با پشتیبانی تماس بگیرید." + _support_contact_suffix()
            + pickup_info
        )
    else:
        card_line = f"به نام: {CARD_HOLDER}\n" if CARD_HOLDER else ""
        intro = "🔄 ادامه سفارش قبلی\n\n" if resumed else "✅ اطلاعات سفارش شما ثبت شد.\n\n"
        text = (
            intro +
            f"💳 لطفاً مبلغ نهایی {format_price(checkout.get('price'))} رو به شماره کارت زیر واریز کنید:\n\n"
            f"{CARD_NUMBER}\n"
            f"{card_line}\n"
            "بعد از واریز، لطفاً عکس فیش/رسید واریزی رو همین‌جا ارسال کنید.\n"
            "⏰ مهلت ارسال رسید: ۶۰ دقیقه"
            + pickup_info
        )
    try:
        await message.reply_text(text, reply_markup=restart_keyboard())
    except Exception:
        for key in ("payment_prompt_started_at", "payment_prompt_expires_at",
                    "payment_prompt_expired", "payment_prompt_notified",
                    "payment_prompt_expiry_tracked"):
            user_data.pop(key, None)
        raise

    # فقط پس از ارسال موفق، مهلت و رویداد «نمایش اطلاعات پرداخت» ثبت می‌شود.
    now = datetime.now().timestamp()
    user_data["payment_prompt_started_at"] = now
    user_data["payment_prompt_expires_at"] = now + PAYMENT_PROMPT_TIMEOUT_SECONDS
    user_data["payment_prompt_expired"] = False
    user_data["payment_prompt_notified"] = False
    user_data["payment_prompt_expiry_tracked"] = False
    user_data["draft_last_activity_at"] = now
    if user_id is not None:
        _record_checkout_cart_events(
            user_id, user_data, "payment_prompt_shown", cycle=cycle
        )
        if resumed:
            _record_checkout_cart_events(
                user_id, user_data, "checkout_resumed", cycle=cycle
            )


async def resume_checkout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query is None:
        return ConversationHandler.END
    await query.answer()
    user_data = context.user_data

    # callbackهای جدید به چرخهٔ پرداخت متصل‌اند تا دکمهٔ پیام قدیمی نتواند
    # سبد/پیش‌فاکتور جدید کاربر را ناخواسته ادامه دهد.
    callback_data = getattr(query, "data", None)
    if callback_data:
        current_cycle = int(user_data.get("payment_prompt_cycle") or 0)
        if callback_data == CHECKOUT_RESUME_CALLBACK:
            # سازگاری با دکمه‌های ثابتِ نسخه‌های قبلی، فقط وقتی همان چرخه واقعاً منقضی شده.
            callback_is_current = bool(
                user_data.get("payment_prompt_expired")
                and user_data.get("payment_prompt_notified")
            )
        else:
            try:
                requested_cycle = int(callback_data.split(":", 1)[1])
            except (IndexError, TypeError, ValueError):
                requested_cycle = -1
            callback_is_current = requested_cycle == current_cycle and current_cycle > 0
        if not callback_is_current:
            await query.message.reply_text(
                "این دکمه مربوط به پیش‌فاکتور قبلی است و دیگر معتبر نیست. برای ادامه، از آخرین پیام پرداخت استفاده کنید."
            )
            try:
                await query.message.edit_reply_markup(reply_markup=None)
            except Exception:
                logger.debug("حذف دکمهٔ ادامهٔ منقضی ناموفق بود", exc_info=True)
            return ConversationHandler.END

    # اگر دکمهٔ پیام انقضای قبلی دوباره فشرده شود، نباید یک پیش‌فاکتور
    # و مهلت پرداخت تازهٔ دیگری ساخته شود. این وضعیت بعد از اولین ادامه
    # با _send_payment_prompt ثبت می‌شود.
    expires_at = user_data.get("payment_prompt_expires_at")
    if expires_at and not user_data.get("payment_prompt_expired"):
        try:
            if datetime.now().timestamp() < float(expires_at):
                await query.message.reply_text(
                    "این سفارش قبلاً ادامه داده شده است. لطفاً اطلاعات پرداختِ پیام جدید را بررسی کنید."
                )
                try:
                    await query.message.edit_reply_markup(reply_markup=None)
                except Exception:
                    logger.debug("حذف دکمهٔ ادامهٔ قدیمی ناموفق بود", exc_info=True)
                return WAITING_RECEIPT
        except (TypeError, ValueError):
            logger.warning("زمان انقضای پرداخت نامعتبر است؛ ادامه سفارش با بررسی سبد انجام می‌شود")

    cart = user_data.get("cart")
    checkout = user_data.get("checkout")
    if not isinstance(cart, list) or not cart or not isinstance(checkout, dict):
        await query.message.reply_text(
            "این سبد دیگر در دسترس نیست. برای ثبت سفارش جدید /start را بفرستید.",
            reply_markup=main_keyboard(),
        )
        return ConversationHandler.END
    last_activity = float(user_data.get("draft_last_activity_at") or user_data.get("draft_created_at") or 0)
    if last_activity and datetime.now().timestamp() - last_activity >= ABANDONED_DRAFT_TTL_SECONDS:
        _clear_receipt_data(context)
        await query.message.reply_text(
            "مهلت نگهداری سبد قبلی تمام شده است. برای ثبت سفارش جدید /start را بفرستید.",
            reply_markup=main_keyboard(),
        )
        return ConversationHandler.END

    valid, price_updates, unavailable_reason = _calculate_current_cart_prices(cart)
    if not valid:
        await query.message.reply_text(
            f"امکان ادامه سبد قبلی وجود ندارد: {unavailable_reason}\n\n"
            "برای جلوگیری از محاسبه اشتباه، این سبد ادامه داده نمی‌شود. لطفاً سفارش جدیدی ثبت کنید.",
            reply_markup=main_keyboard(),
        )
        _clear_receipt_data(context)
        return ConversationHandler.END

    notice = _price_change_notice(price_updates)
    if notice:
        try:
            await query.message.reply_text(notice)
        except Exception:
            logger.exception("ارسال اطلاعیه تغییر قیمت به کاربر %s ناموفق بود", query.from_user.id)
            return WAITING_RECEIPT

    _apply_current_cart_prices(price_updates)
    valid, discount_removed = _refresh_checkout_amounts(user_data)
    if not valid:
        await query.message.reply_text(
            "اطلاعات سبد کامل نیست. لطفاً سفارش جدیدی ثبت کنید.",
            reply_markup=main_keyboard(),
        )
        _clear_receipt_data(context)
        return ConversationHandler.END

    await _send_payment_prompt(query.message, context, resumed=True, user_id=query.from_user.id)
    if discount_removed:
        await query.message.reply_text(
            "⚠️ کد تخفیف قبلی دیگر معتبر نیست؛ مبلغ سفارش بدون آن محاسبه شد."
        )
    return WAITING_RECEIPT


# ---------------------------------------------------------------------------
# ثبت‌نام
# ---------------------------------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    try:
        record_user_activity(user.id, activity_type="start")
    except Exception:
        pass

    for arg in getattr(context, "args", []) or []:
        if arg.startswith("print_exam_"):
            try:
                context.user_data["pending_print_exam_id"] = int(arg.removeprefix("print_exam_"))
            except ValueError:
                context.user_data.pop("pending_print_exam_id", None)
        elif arg.startswith("collection_"):
            try:
                collection_id = int(arg.removeprefix("collection_"))
                if collection_id > 0:
                    context.user_data["pending_print_collection_id"] = collection_id
            except ValueError:
                context.user_data.pop("pending_print_collection_id", None)

    old_user = get_user(user.id)

    if old_user:
        if (context.user_data.get("pending_print_exam_id")
                or context.user_data.get("pending_print_collection_id")):
            await update.message.reply_text(
                "فایل انتخاب شد. برای ادامه سفارش چاپ، دکمه زیر را بزنید:",
                reply_markup=ReplyKeyboardMarkup([[PRINT_PENDING_FILE_BUTTON]], resize_keyboard=True),
            )
        else:
            await update.message.reply_text(
                "👋 خوش آمدید.\n\n"
                "لطفاً نوع سفارش را انتخاب کنید:",
                reply_markup=main_keyboard()
            )
        return ConversationHandler.END

    await update.message.reply_text(
        "👋 به ربات چاپ آلما خوش آمدید.\n\n"
        "لطفاً نام و نام خانوادگی خود را وارد کنید:"
    )

    return NAME


async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    full_name = update.message.text
    user = update.effective_user

    try:
        record_user_activity(user.id, activity_type="start")
    except Exception:
        pass
    save_user(user.id, user.username, full_name, None)

    if (context.user_data.get("pending_print_exam_id")
            or context.user_data.get("pending_print_collection_id")):
        await update.message.reply_text(
            f"✅ نام شما ثبت شد:\n{full_name}\n\n"
            "فایل انتخاب شده است. برای ادامه سفارش چاپ، دکمه زیر را بزنید:",
            reply_markup=ReplyKeyboardMarkup([[PRINT_PENDING_FILE_BUTTON]], resize_keyboard=True),
        )
    else:
        await update.message.reply_text(
            f"✅ نام شما ثبت شد:\n{full_name}\n\n"
            "حالا می‌توانید سفارش خود را شروع کنید:",
            reply_markup=main_keyboard()
        )

    return ConversationHandler.END


def _is_bare_booklet_selection(order):
    """True only for the teacher/grade browsing stub, not a configured cart item."""
    if not isinstance(order, dict) or order.get("type") != "jozve":
        return False
    return not any(order.get(key) for key in (
        "chapter", "print_type", "price", "file_id", "pages"
    ))


def _collection_conflict(user_data):
    """Return the real in-progress work that a collection link must not overwrite."""
    checkout = user_data.get("checkout")
    if isinstance(checkout, dict) and checkout:
        return "checkout"
    order = user_data.get("order")
    if isinstance(order, dict) and order and not _is_bare_booklet_selection(order):
        return "item"
    return None


async def restart_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    شروع دوباره از وسط گفتگوی سفارش.

    لینک مجموعه، شروع مجدد سفارش نیست: باید سبد و داده‌های کاربر را حفظ کند.
    فقط سفارش/آیتم واقعاً در حال تکمیل یا تسویه مانع ورود فوری به چاپ مجموعه است؛
    وضعیت ذخیره‌شده‌ی ConversationHandler به‌تنهایی نشانه‌ی سفارش فعال نیست.
    """
    args = getattr(context, "args", []) or []
    collection_arg = next(
        (arg for arg in args
         if isinstance(arg, str) and arg.startswith("collection_")),
        None,
    )
    if collection_arg is not None:
        try:
            collection_id = int(collection_arg.removeprefix("collection_"))
        except (TypeError, ValueError):
            collection_id = 0
        if collection_id > 0:
            context.user_data["pending_print_collection_id"] = collection_id

        conflict = _collection_conflict(context.user_data)
        if conflict:
            message = (
                "ابتدا مرحلهٔ فعلی سفارش یا پرداخت را تمام کنید. "
                "اطلاعات و اقلام سبد شما حفظ شده‌اند؛ بعد از آن لینک مجموعه را دوباره باز کنید."
            )
            await _safe_reply_text(update, message)
            # Preserve a real active conversation when one exists. A stale
            # persisted state is deliberately not treated as an order by itself.
            persistence = getattr(getattr(context, "application", None), "persistence", None)
            if persistence is not None:
                try:
                    conversations = await persistence.get_conversations("order_conv")
                    key = (update.effective_chat.id, update.effective_user.id)
                    active_state = conversations.get(key)
                    if active_state is not None:
                        return active_state
                except Exception:
                    logger.exception("Could not inspect order conversation while deferring collection link")
            return ConversationHandler.END

        # A teacher/grade-only jozve object is navigation context, not a cart item.
        if _is_bare_booklet_selection(context.user_data.get("order")):
            context.user_data.pop("order", None)

        # Do not clear user_data here: cart, checkout generation, and analytics
        # context must survive a collection deep link.
        return await start(update, context)

    checkout_generation = context.user_data.get("checkout_generation", 0)
    context.user_data.clear()
    if checkout_generation:
        context.user_data["checkout_generation"] = checkout_generation

    user = update.effective_user
    if user is not None and not get_user(user.id):
        await _safe_reply_text(
            update,
            "برای ثبت‌نام، لطفاً یک‌بار پیام /start را بفرستید.",
        )
        return ConversationHandler.END

    return await start(update, context)


async def _handle_restart(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = getattr(update, "message", None)
    text = getattr(message, "text", None)

    if text == RESTART_BUTTON:
        return await restart_order(update, context)

    return None


async def start_order_flow(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user is not None:
        try:
            record_user_activity(user.id, activity_type="message")
        except Exception:
            pass

    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = getattr(update.message, "text", None)

    if text == BACK_BUTTON:
        cart = _get_cart(context)
        if cart:
            return await _show_add_more_prompt(update, context)
        return ConversationHandler.END

    if text == CUSTOM_FILE_BUTTON:
        return await start_custom_file(update, context)

    if text == EXAMS_BUTTON:
        return await start_exam_browse(update, context)

    if teacher_from_label(text) is not None:
        return await choose_teacher(update, context)

    return ConversationHandler.END


def _item_line(item: dict) -> str:
    if item.get("type") == "collection":
        title = item.get("title") or item.get("chapter") or "مجموعه PDF"
        quantity = max(1, int(item.get("quantity") or 1))
        quantity_text = str(quantity).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
        total_price = int(item.get("price") or 0)
        unit_price = total_price // quantity
        lines = [f"• 📚 {title}"]
        if item.get("teacher"):
            lines.append(f"  استاد: {item['teacher']}")
        if item.get("subject"):
            lines.append(f"  درس: {item['subject']}")
        if item.get("grade"):
            lines.append(f"  پایه: {item['grade']}")
        chapter = item.get("collection_chapter")
        if chapter:
            lines.append(f"  فصل: {chapter}")
        if item.get("print_type"):
            lines.append(f"  نوع چاپ: {item['print_type']}")
        lines.append(f"  صحافی: {item.get('binding') or 'بدون صحافی'}")
        lines.append(f"  قیمت هر نسخه: {format_price(unit_price)}")
        lines.append(f"  تعداد نسخه: {quantity_text}")
        lines.append(f"  جمع ردیف: {format_price(total_price)}")
        return "\n".join(lines)

    if item.get("type") == "custom":
        title = f"📎 {item.get('file_name')}"
        if item.get("binding") and item["binding"] != "بدون صحافی":
            title += f" ({item['binding']})"
    elif item.get("type") == "nazari":
        title = f"📙 {item.get('chapter')}"
    elif item.get("type") == "exam":
        title = f"📚 {item.get('teacher')} - {item.get('grade')} - {item.get('chapter')}"
    elif item.get("booklet_id"):
        title = (
            f"📗 {item.get('teacher')} - {item.get('grade')} - "
            f"{item.get('subject')} - {item.get('title') or item.get('chapter')}"
        )
    else:
        title = f"{item.get('teacher')} - {item.get('grade')} - {item.get('chapter')}"

    quantity = item.get("quantity", 1)
    if quantity and quantity > 1:
        title += f" × {quantity}"

    print_type = item.get("print_type")
    if print_type:
        title += f" — {print_type}"

    return f"• {title} — {format_price(item.get('price') or 0)}"


def _cart_summary_line(item: dict) -> str:
    """Compact one-line cart label; keep _item_line detailed for confirmations."""
    if item.get("type") == "collection":
        subject = item.get("subject") or ""
        chapter = item.get("collection_chapter") or ""
        if subject and chapter:
            title = f"📚 مجموعه {subject} {chapter}"
        else:
            title = f"📚 {item.get('title') or item.get('chapter') or 'مجموعه PDF'}"
        quantity = max(1, int(item.get("quantity") or 1))
        if quantity > 1:
            quantity_text = str(quantity).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
            title += f" × {quantity_text}"
        details = [item.get("print_type"), item.get("binding") or "بدون صحافی"]
        details = [value for value in details if value]
        if details:
            title += " — " + "، ".join(details)
        return f"• {title} — {format_price(item.get('price') or 0)}"
    return _item_line(item)


async def _show_add_more_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE, prefix: str = ""):
    cart = _get_cart(context)
    total = sum(item.get("price") or 0 for item in cart)
    items_text = "\n".join(_cart_summary_line(item) for item in cart)
    await update.message.reply_text(
        f"{prefix}"
        f"🧾 سبد خرید شما:\n{items_text}\n\n"
        f"💰 جمع کل سبد: {format_price(total)}\n\n"
        "محصول دیگری اضافه می‌کنید یا سفارش را نهایی می‌کنید؟",
        reply_markup=add_more_keyboard(),
    )
    return CHOOSING_ADD_MORE

async def _start_checkout_from_cart(message, context, user_id):
    cart = _get_cart(context)
    if not cart:
        await message.reply_text("سبد خرید شما خالی است. ابتدا محصولی اضافه کنید.", reply_markup=main_keyboard())
        return ORDER_ENTRY

    total = sum(item.get("price") or 0 for item in cart)
    context.user_data["checkout"] = {"price": total, "base_price": total, "discount_amount": 0}
    context.user_data["draft_created_at"] = datetime.now().timestamp()
    context.user_data["draft_last_activity_at"] = context.user_data["draft_created_at"]
    _record_checkout_cart_events(user_id, context.user_data, "checkout_started")
    await message.reply_text(
        f"💰 جمع کل سفارش: {format_price(total)}\n\n"
        "روش دریافت سفارش را انتخاب کنید:",
        reply_markup=delivery_keyboard(),
    )
    return CHOOSING_DELIVERY


async def _finish_item(update: Update, context: ContextTypes.DEFAULT_TYPE):
    order = context.user_data.pop("order")
    if order.get("type") in ("exam", "jozve", "nazari", "custom", "collection"):
        order["_analytics_session_id"] = context.user_data.get("analytics_session_id")
    cart = context.user_data.setdefault("cart", [])
    cart.append(order)

    return await _show_add_more_prompt(
        update, context,
        prefix=f"✅ به سفارش اضافه شد:\n{_item_line(order)}\n\n"
    )


async def choose_add_more(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    cart = _get_cart(context)

    if text == BACK_BUTTON:
        if not cart:
            await update.message.reply_text("سبدت خالیه.", reply_markup=main_keyboard())
            return ORDER_ENTRY

        removed = cart.pop()

        if cart:
            return await _show_add_more_prompt(
                update, context,
                prefix=f"↩️ حذف شد از سفارش:\n{_item_line(removed)}\n\n"
            )

        await update.message.reply_text(
            f"↩️ حذف شد از سفارش:\n{_item_line(removed)}\n\n"
            "سبد خرید خالی شد. یه جزوه جدید انتخاب کن:",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    if text == ADD_MORE_BUTTON:
        await update.message.reply_text(
            "📚 جزوه بعدی رو انتخاب کن:",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    if text == FINISH_ORDER_BUTTON:
        return await _start_checkout_from_cart(
            update.message, context, update.effective_user.id
        )

    await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
    return CHOOSING_ADD_MORE


def _recompute_price(checkout: dict):
    base = checkout.get("base_price", 0)
    discount = checkout.get("discount_amount", 0) or 0
    fee = checkout.get("delivery_fee", 0) or 0
    checkout["price"] = max(0, base - discount + fee)


async def choose_discount_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    checkout = _get_user_dict(context, "checkout")
    if checkout is None:
        return await _conversation_expired(update, context, ORDER_ENTRY)

    if text == BACK_BUTTON:
        return await _show_add_more_prompt(update, context)

    if text == HAVE_DISCOUNT_BUTTON:
        await update.message.reply_text(
            "🎟️ کد تخفیف رو بفرست:",
            reply_markup=restart_keyboard()
        )
        return WAITING_DISCOUNT_CODE

    if text == NO_DISCOUNT_BUTTON:
        await update.message.reply_text(
            "روش دریافت سفارش را انتخاب کنید:",
            reply_markup=delivery_keyboard()
        )
        return CHOOSING_DELIVERY

    await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
    return CHOOSING_DISCOUNT


async def receive_discount_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    checkout = _get_user_dict(context, "checkout")
    if checkout is None:
        return await _conversation_expired(update, context, ORDER_ENTRY)

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "کد تخفیف داری؟",
            reply_markup=discount_prompt_keyboard()
        )
        return CHOOSING_DISCOUNT

    if text == NO_DISCOUNT_BUTTON:
        await update.message.reply_text(
            "روش دریافت سفارش را انتخاب کنید:",
            reply_markup=delivery_keyboard()
        )
        return CHOOSING_DELIVERY

    code = text.strip()
    discount = get_discount_code(code)

    if discount is None:
        await update.message.reply_text(
            "❌ این کد تخفیف معتبر نیست یا منقضی شده.\n"
            "می‌تونی دوباره یه کد بفرستی، یا دکمه‌ی زیر رو بزن:",
            reply_markup=discount_prompt_keyboard()
        )
        return WAITING_DISCOUNT_CODE

    base = checkout.get("base_price", 0)

    if discount.get("percent"):
        discount_amount = round(base * discount["percent"] / 100)
    else:
        discount_amount = discount.get("amount") or 0

    checkout["discount_code"] = code
    checkout["discount_amount"] = discount_amount
    _recompute_price(checkout)
    increment_discount_usage(code)

    await update.message.reply_text(
        f"✅ کد تخفیف اعمال شد: {format_price(discount_amount)} تخفیف\n"
        f"💰 مبلغ جدید: {format_price(checkout['price'])}\n\n"
        "روش دریافت سفارش را انتخاب کنید:",
        reply_markup=delivery_keyboard()
    )
    return CHOOSING_DELIVERY


# ---------------------------------------------------------------------------
# مسیر جزوه‌های آماده (استاد امامی / کوشکی / نظری)
# ---------------------------------------------------------------------------

async def choose_teacher(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text

    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    teacher = teacher_from_label(text)

    if teacher is None:
        await update.message.reply_text(
            "لطفاً از دکمه‌های زیر انتخاب کنید.",
            reply_markup=main_keyboard()
        )
        return ConversationHandler.END

    _start_analytics_session(context)
    _track_analytics(
        update, context, "section_opened", "booklet", teacher=teacher
    )
    context.user_data["order"] = {"type": "jozve", "teacher": teacher}

    if teacher == "کوشکی":
        booklets = get_booklets_by_teacher(teacher)
        context.user_data["koushki_booklets"] = booklets
        await update.message.reply_text(
            "📚 جزوه‌های استاد کوشکی\\n\\nجزوه موردنظرت رو انتخاب کن:",
            reply_markup=koushki_booklet_keyboard(booklets),
        )
        return CHOOSING_KOUSHKI_BOOKLET

    if teacher == "نظری":
        await update.message.reply_text(
            "📚 جزوه استاد نظری\n\nلطفاً پایه تحصیلی را انتخاب کنید:",
            reply_markup=grade_keyboard()
        )
        return CHOOSING_NAZARI_GRADE

    await update.message.reply_text(
        f"📚 جزوه استاد {teacher}\n\nلطفاً پایه را انتخاب کنید:",
        reply_markup=grade_keyboard()
    )

    return CHOOSING_GRADE


async def choose_grade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "📚 نوع جزوه رو انتخاب کن:",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    grade = grade_from_label(text)

    if grade is None:
        await update.message.reply_text("لطفاً پایه را از دکمه‌های زیر انتخاب کنید.")
        return CHOOSING_GRADE

    order = _get_user_dict(context, "order")
    if order is None:
        return await _conversation_expired(update, context, ORDER_ENTRY)

    order["grade"] = grade
    teacher = order["teacher"]
    _track_analytics(
        update, context, "booklet_grade_selected", "booklet", teacher=teacher, grade=grade
    )

    await update.message.reply_text(
        "📚 فصل را انتخاب کنید:",
        reply_markup=chapter_keyboard(grade, teacher)
    )

    return CHOOSING_CHAPTER


async def choose_koushki_booklet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    if text == BACK_BUTTON:
        context.user_data.pop("koushki_booklets", None)
        await update.message.reply_text(
            "📚 نوع جزوه رو انتخاب کن:",
            reply_markup=main_keyboard(),
        )
        return ORDER_ENTRY

    booklets = context.user_data.get("koushki_booklets")
    if not isinstance(booklets, list):
        booklets = get_booklets_by_teacher("کوشکی")
        context.user_data["koushki_booklets"] = booklets

    booklet = koushki_booklet_from_label(text, booklets)
    if booklet is None:
        await update.message.reply_text(
            "لطفاً یکی از جزوه‌های فهرست را انتخاب کن.",
            reply_markup=koushki_booklet_keyboard(booklets),
        )
        return CHOOSING_KOUSHKI_BOOKLET

    order = _get_user_dict(context, "order")
    if order is None:
        return await _conversation_expired(update, context, ORDER_ENTRY)

    order.update({
        "type": "jozve",
        "teacher": "کوشکی",
        "grade": booklet["grade"],
        "subject": booklet["subject"],
        "chapter": booklet["chapter"],
        "title": booklet["title"],
        "booklet_id": booklet["id"],
    })
    _track_analytics(
        update, context, "booklet_item_selected", "booklet",
        teacher="کوشکی", grade=booklet["grade"], subject=booklet["subject"],
        item_key=booklet["title"], item_id=booklet["id"],
    )

    await update.message.reply_text(
        f"📗 {booklet['title']} — {booklet['grade']} | {booklet['subject']}\\n\\nنوع چاپ را انتخاب کن:",
        reply_markup=koushki_booklet_print_keyboard(booklet),
    )
    return CHOOSING_KOUSHKI_COLOR


async def choose_koushki_booklet_color(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    order = _get_user_dict(context, "order")
    if order is None or not order.get("booklet_id"):
        return await _conversation_expired(update, context, ORDER_ENTRY)

    text = update.message.text
    booklet = get_booklet_by_id(order["booklet_id"])
    if not booklet:
        booklets = get_booklets_by_teacher("کوشکی")
        context.user_data["koushki_booklets"] = booklets
        await update.message.reply_text(
            "این جزوه دیگر در فهرست موجود نیست. لطفاً دوباره انتخاب کن.",
            reply_markup=koushki_booklet_keyboard(booklets),
        )
        return CHOOSING_KOUSHKI_BOOKLET

    if text == BACK_BUTTON:
        booklets = get_booklets_by_teacher("کوشکی")
        context.user_data["koushki_booklets"] = booklets
        await update.message.reply_text(
            "📚 جزوه موردنظرت رو انتخاب کن:",
            reply_markup=koushki_booklet_keyboard(booklets),
        )
        return CHOOSING_KOUSHKI_BOOKLET

    selected = koushki_booklet_print_from_label(text, booklet)
    if selected is None:
        await update.message.reply_text(
            "لطفاً نوع چاپ را از گزینه‌های زیر انتخاب کن.",
            reply_markup=koushki_booklet_print_keyboard(booklet),
        )
        return CHOOSING_KOUSHKI_COLOR

    print_type, price = selected
    order["print_type"] = print_type
    order["price"] = price
    return await _finish_item(update, context)


async def choose_nazari_grade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "📚 نوع جزوه رو انتخاب کن:",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    grade = grade_from_label(text)

    if grade is None:
        await update.message.reply_text("لطفاً پایه را از دکمه‌های زیر انتخاب کنید.")
        return CHOOSING_NAZARI_GRADE

    order = _get_user_dict(context, "order")
    if order is None:
        return await _conversation_expired(update, context, ORDER_ENTRY)

    order["grade"] = grade
    _track_analytics(
        update, context, "booklet_grade_selected", "booklet", teacher="نظری", grade=grade
    )

    await update.message.reply_text(
        "📚 جزوه استاد نظری\n\nلطفاً یکی از جزوه‌های زیر را انتخاب کنید:",
        reply_markup=nazari_booklet_keyboard(grade)
    )
    return CHOOSING_NAZARI_BOOKLET


async def choose_nazari_booklet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "📚 جزوه استاد نظری\n\nلطفاً پایه تحصیلی را انتخاب کنید:",
            reply_markup=grade_keyboard()
        )
        return CHOOSING_NAZARI_GRADE

    order = _get_user_dict(context, "order")
    if order is None:
        return await _conversation_expired(update, context, ORDER_ENTRY)
    
    grade = order.get("grade")
    if not grade:
        await update.message.reply_text(
            "📚 جزوه استاد نظری\n\nلطفاً پایه تحصیلی را انتخاب کنید:",
            reply_markup=grade_keyboard()
        )
        return CHOOSING_NAZARI_GRADE

    result = nazari_booklet_from_label(text, grade)

    if result is None:
        # Check if it's the "no booklets" message
        if text == "❌ برای این پایه هنوز جزوه‌ای ثبت نشده است":
            await update.message.reply_text(
                "📚 جزوه استاد نظری\n\nلطفاً پایه تحصیلی را انتخاب کنید:",
                reply_markup=grade_keyboard()
            )
            return CHOOSING_NAZARI_GRADE
        await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
        return CHOOSING_NAZARI_BOOKLET

    booklet_name, price = result
    _track_analytics(
        update, context, "booklet_item_selected", "booklet",
        teacher="نظری", grade=grade, item_key=booklet_name,
    )
    if price is None:
        await update.message.reply_text("قیمت برای این جزوه تنظیم نشده است. لطفاً با ادمین تماس بگیرید." + _support_contact_suffix())
        return CHOOSING_NAZARI_BOOKLET

    order["type"] = "nazari"
    order["chapter"] = booklet_name
    order["print_type"] = "سیاه‌وسفید"
    order["price"] = price

    return await _finish_item(update, context)


async def _send_special_pdf_collection_message(bot, chat_id, collection):
    """Send a collection with a shareable deep-link print button."""
    bot_info = await bot.get_me()
    deep_link = f"https://t.me/{bot_info.username}?start=collection_{int(collection['id'])}"
    reply_markup = InlineKeyboardMarkup([[
        InlineKeyboardButton("🖨 پرینت این فایل", url=deep_link)
    ]])

    if collection.get("archive_channel_id") and collection.get("archive_message_id"):
        return await bot.copy_message(
            chat_id=chat_id,
            from_chat_id=collection["archive_channel_id"],
            message_id=collection["archive_message_id"],
            reply_markup=reply_markup,
        )

    # Backward compatibility for catalog entries created before channel archiving.
    return await _safe_send_document(
        bot,
        chat_id=chat_id,
        document=collection["file_id"],
        caption=(
            f"📄 {collection['title']}\n"
            f"استاد: {collection['teacher']} | درس: {collection['subject']}\n"
            f"پایه: {collection['grade']} | {collection['chapter']}\n"
            f"تعداد صفحات: {collection['pages']}"
        ),
        reply_markup=reply_markup,
    )


async def choose_chapter(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    order = _get_user_dict(context, "order")
    if order is None:
        return await _conversation_expired(update, context, ORDER_ENTRY)

    grade = order.get("grade")
    teacher = order.get("teacher")
    if not grade or not teacher:
        return await _conversation_expired(update, context, ORDER_ENTRY)

    text = update.message.text

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "پایه رو انتخاب کن:",
            reply_markup=grade_keyboard()
        )
        return CHOOSING_GRADE

    from database import get_special_pdf_collections
    collections = get_special_pdf_collections(teacher=teacher, grade=grade)
    collection = next(
        (entry for entry in collections if text == special_pdf_collection_label(entry)),
        None,
    )
    if collection:
        _track_analytics(
            update, context, "booklet_item_selected", "booklet",
            teacher=teacher, grade=grade, subject=collection.get("subject"),
            item_key=collection.get("title"), item_id=collection.get("id"),
        )
        try:
            sent = await _send_special_pdf_collection_message(
                context.bot,
                chat_id=update.effective_chat.id,
                collection=collection,
            )
        except Exception:
            logger.exception("Sending special PDF collection %s with print button failed", collection["id"])
            sent = None
        if not sent:
            await update.message.reply_text(FILE_SEND_FAILED_MESSAGE)
        return CHOOSING_CHAPTER

    chapter = chapter_from_label(text, grade, teacher)

    if chapter is None:
        await update.message.reply_text("لطفاً فصل را از دکمه‌های زیر انتخاب کنید.")
        return CHOOSING_CHAPTER

    _track_analytics(
        update, context, "booklet_chapter_selected", "booklet",
        teacher=teacher, grade=grade, item_key=chapter,
    )

    if is_chapter_locked_label(text, grade, teacher):
        save_chapter_interest(update.effective_user.id, teacher, grade, chapter)
        await update.message.reply_text(
            "😔 این جزوه هنوز آماده نشده و به‌زودی اضافه می‌شود.\n"
            "به‌محض اینکه آماده بشه بهت خبر می‌دیم. 🔔\n\n"
            "لطفاً یکی از فصل‌های موجود رو انتخاب کن:",
            reply_markup=chapter_keyboard(grade, teacher)
        )
        return CHOOSING_CHAPTER

    order["chapter"] = chapter

    price_color = get_jozve_price(teacher, grade, chapter, "رنگی")
    price_bw = get_jozve_price(teacher, grade, chapter, "سیاه‌وسفید")

    await update.message.reply_text(
        "نوع چاپ را انتخاب کنید:",
        reply_markup=color_keyboard(price_color, price_bw)
    )

    return CHOOSING_COLOR


async def choose_color(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    order = _get_user_dict(context, "order")
    if order is None or not order.get("grade") or not order.get("teacher"):
        return await _conversation_expired(update, context, ORDER_ENTRY)

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "فصل را انتخاب کنید:",
            reply_markup=chapter_keyboard(order["grade"], order["teacher"])
        )
        return CHOOSING_CHAPTER

    color = color_from_label(text)

    if color is None:
        await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
        return CHOOSING_COLOR

    order["print_type"] = color
    order["price"] = get_jozve_price(order["teacher"], order["grade"], order["chapter"], color)

    return await _finish_item(update, context)


# ================================================================
# 📚 مرور آزمون‌ها (قلمچی / ماز / امتحان نهایی)
# ================================================================

async def start_exam_browse(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["exam_browse"] = {}
    _start_analytics_session(context)
    _track_analytics(update, context, "section_opened", "exam")

    await update.message.reply_text(
        "📚 آزمون‌ها\n\nمؤسسه رو انتخاب کن:",
        reply_markup=exam_provider_keyboard()
    )
    return CHOOSING_EXAM_PROVIDER


async def choose_exam_provider(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "📚 نوع جزوه رو انتخاب کن:",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    # دکمه‌های ویژه (کنکور سراسری و آرشیو امتحان نهایی) جزو EXAM_PROVIDERS
    # نیستند، پس باید قبل از اعتبارسنجی مؤسسه بررسی شوند.
    if text == KONKUR_PROVIDER_BUTTON:
        _track_analytics(
            update, context, "exam_provider_selected", "exam", provider="کنکور سراسری"
        )
        context.user_data["konkur"] = {}
        await update.message.reply_text(
            "نوع کنکور را انتخاب کنید:",
            reply_markup=konkur_type_keyboard()
        )
        return CHOOSING_KONKUR_TYPE

    if text == FINAL_EXAM_ARCHIVE_BUTTON:
        _track_analytics(
            update, context, "exam_provider_selected", "exam", provider="آرشیو امتحان نهایی"
        )
        await update.message.reply_text(
            "درس آرشیو جامع امتحان نهایی را انتخاب کنید:",
            reply_markup=final_exam_archive_keyboard()
        )
        return CHOOSING_EXAM_FINAL_ARCHIVE

    provider = provider_from_label(text)

    if provider is None:
        clean_text = re.sub(r'[^\w\s]', '', text).strip()
        for p in EXAM_PROVIDERS:
            if clean_text == p:
                provider = p
                break

    if provider is None:
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌های زیر را انتخاب کنید.",
            reply_markup=exam_provider_keyboard()
        )
        return CHOOSING_EXAM_PROVIDER

    browse = _get_user_dict(context, "exam_browse")
    if browse is None:
        return await _conversation_expired(update, context, ORDER_ENTRY)

    browse["provider"] = provider
    _track_analytics(
        update, context, "exam_provider_selected", "exam", provider=provider
    )

    # اگر کاربر مؤسسه‌ای غیر از کنکور را انتخاب کرد، داده‌های نیمه‌کاره‌ی کنکور
    # پاک می‌شود تا «داخلی/خارجی» به مسیرهای دیگر نشت نکند.
    context.user_data.pop("konkur", None)

    if provider == "ماز":
        await update.message.reply_text(
            "📚 نوع آزمون ماز را انتخاب کنید:",
            reply_markup=exam_maz_type_keyboard()
        )
        return CHOOSING_EXAM_MAZ_TYPE

    if provider == "خیلی سبز":
        await update.message.reply_text(
            "📚 پایه آزمون خیلی سبز را انتخاب کنید:",
            reply_markup=exam_grade_keyboard()
        )
        return CHOOSING_EXAM_KHEILI_GRADE

    if provider == "آرمان":
        await update.message.reply_text(
            "📚 پایه آزمون آرمان را انتخاب کنید:",
            reply_markup=exam_grade_keyboard()
        )
        return CHOOSING_EXAM_AHRAM_GRADE

    await update.message.reply_text(
        "درس رو انتخاب کن:",
        reply_markup=exam_subject_keyboard(provider)
    )
    return CHOOSING_EXAM_SUBJECT


async def choose_exam_subject(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    provider = browse["provider"]

    if provider == "ماز":
        await update.message.reply_text(
            "لطفاً مسیر ماز را از ابتدا طی کنید.",
            reply_markup=exam_provider_keyboard()
        )
        return CHOOSING_EXAM_PROVIDER

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "مؤسسه رو انتخاب کن:",
            reply_markup=exam_provider_keyboard()
        )
        return CHOOSING_EXAM_PROVIDER

    subject = subject_from_label(text, provider)
    if subject is None:
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌های زیر را انتخاب کنید.",
            reply_markup=exam_subject_keyboard(provider)
        )
        return CHOOSING_EXAM_SUBJECT

    browse["subject"] = subject
    _track_analytics(
        update, context, "exam_subject_selected", "exam",
        provider=provider, subject=subject,
    )

    if is_final_exam_provider(provider):
        return await _load_exam_dates(update, context, grade=FINAL_EXAM_GRADE)

    await update.message.reply_text(
        "پایه رو انتخاب کن:",
        reply_markup=exam_grade_keyboard()
    )
    return CHOOSING_EXAM_GRADE


async def choose_exam_grade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    provider = browse.get("provider")

    if provider == "ماز":
        await update.message.reply_text(
            "لطفاً مسیر ماز را از ابتدا طی کنید.",
            reply_markup=exam_provider_keyboard()
        )
        return CHOOSING_EXAM_PROVIDER

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "درس رو انتخاب کن:",
            reply_markup=exam_subject_keyboard(provider)
        )
        return CHOOSING_EXAM_SUBJECT

    grade = exam_grade_from_label(text)

    if grade is None:
        await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
        return CHOOSING_EXAM_GRADE

    _track_analytics(
        update, context, "exam_grade_selected", "exam",
        provider=provider, grade=grade, subject=browse.get("subject"),
    )
    return await _load_exam_dates(update, context, grade=grade)


async def _load_exam_dates(update: Update, context: ContextTypes.DEFAULT_TYPE, grade: str):
    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    browse["grade"] = grade
    
    provider = browse["provider"]
    
    if provider == "امتحان نهایی":
        db_provider = "نهایی"
    else:
        db_provider = provider
    
    # مسیر آرمان فقط بر اساس پایه فیلتر می‌شود. اگر کاربر قبل از انتخاب
    # آرمان از مسیر دیگری برگشته باشد، subject قبلی ممکن است در browse مانده
    # باشد و باعث خالی‌شدن فهرست آزمون‌های آرمان شود.
    if provider == "آرمان":
        subject = None
        browse["subject"] = None
    else:
        subject = browse.get("subject")
    
    if provider == "ماز" and subject:
        if subject.startswith("آزمون جامع"):
            subject = "آزمون جامع"
        else:
            for g in ["دهم", "یازدهم", "دوازدهم"]:
                if subject.endswith(f" {g}"):
                    subject = subject.replace(f" {g}", "")
                    break
    
    if subject and provider == "ماز":
        # در ماز، درس از ترکیب رشته و پایه ساخته می‌شود؛ بقیه مسیرها
        # انتخاب درس را همان لحظه‌ی کلیک ثبت کرده‌اند.
        _track_analytics(
            update, context, "exam_subject_selected", "exam",
            provider=provider, grade=grade, subject=subject,
        )

    # تاریخ‌های یکتا: اگر برای یک تاریخ چند رکورد ثبت شده باشد، فقط یک دکمه
    # نمایش داده می‌شود. رکورد انتخاب‌شده دقیقاً همان رکورد قبلی است (بالاترین
    # id)، پس رفتار انتخاب تغییری نمی‌کند و فقط دکمه‌ی تکراری حذف می‌شود.
    exam_rows = get_unique_exam_dates(db_provider, subject, grade)
    
    if not exam_rows:
        if provider == "ماز":
            await update.message.reply_text(
                "😔 هنوز آزمونی برای این ترکیب ثبت نشده.\n"
                "لطفاً یه گزینه‌ی دیگه رو امتحان کن:",
                reply_markup=exam_maz_grade_keyboard()
            )
            return CHOOSING_EXAM_MAZ_GRADE

        elif provider == "خیلی سبز":
            await update.message.reply_text(
                "😔 هنوز آزمونی برای این ترکیب ثبت نشده.\n"
                "لطفاً یه گزینه‌ی دیگه رو امتحان کن:",
                reply_markup=exam_subject_keyboard("خیلی سبز")
            )
            return CHOOSING_EXAM_KHEILI_FIELD

        elif is_final_exam_provider(provider):
            back_keyboard = exam_subject_keyboard(provider)
            back_msg = "درس رو انتخاب کن:"
            back_state = CHOOSING_EXAM_SUBJECT
        else:
            back_keyboard = exam_grade_keyboard()
            back_msg = "پایه رو انتخاب کن:"
            back_state = CHOOSING_EXAM_GRADE
        
        await update.message.reply_text(
            "😔 هنوز آزمونی برای این ترکیب ثبت نشده.\n"
            "لطفاً یه گزینه‌ی دیگه رو امتحان کن:",
            reply_markup=back_keyboard
        )
        return back_state
    
    browse["exam_rows"] = exam_rows
    
    await update.message.reply_text(
        "📅 تاریخ آزمون رو انتخاب کن:",
        reply_markup=exam_date_keyboard(exam_rows)
    )
    return CHOOSING_EXAM_DATE


async def choose_exam_date(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    if text == BACK_BUTTON:
        provider = browse.get("provider")
        
        if provider == "ماز":
            state, msg, keyboard = _exam_back_target_before_date(browse)
            await update.message.reply_text(msg, reply_markup=keyboard)
            return state
        
        if provider == "خیلی سبز":
            await update.message.reply_text(
                "پایه رو انتخاب کن:",
                reply_markup=exam_grade_keyboard()
            )
            return CHOOSING_EXAM_KHEILI_GRADE
        
        grade = browse.get("grade")
        if is_final_exam_provider(provider):
            await update.message.reply_text(
                "درس رو انتخاب کن:",
                reply_markup=exam_subject_keyboard(provider)
            )
            return CHOOSING_EXAM_SUBJECT
        
        await update.message.reply_text(
            "پایه رو انتخاب کن:",
            reply_markup=exam_grade_keyboard()
        )
        return CHOOSING_EXAM_GRADE

    exam_id = exam_date_from_label(text, browse["exam_rows"])

    if exam_id is None:
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌های زیر را انتخاب کنید.",
            reply_markup=exam_date_keyboard(browse["exam_rows"])
        )
        return CHOOSING_EXAM_DATE

    exam = get_exam(exam_id)
    browse["exam"] = exam
    _track_analytics(
        update, context, "exam_selected", "exam",
        provider=exam.get("provider"), grade=exam.get("grade"),
        subject=exam.get("subject"), item_key=exam.get("exam_date"),
        item_id=exam.get("id"),
    )

    if exam.get("question_file_id"):
        sent = await _safe_send_document(
            context.bot,
            chat_id=update.effective_chat.id,
            document=exam["question_file_id"],
            caption=f"📄 دفترچه سؤال — {exam['provider']} {exam['exam_date']}",
            reply_markup=_exam_print_inline_keyboard(exam["id"]),
        )
        if not sent:
            await _safe_reply_text(update, FILE_SEND_FAILED_MESSAGE)

    if exam.get("answer_file_id"):
        sent = await _safe_send_document(
            context.bot,
            chat_id=update.effective_chat.id,
            document=exam["answer_file_id"],
            caption=f"📝 پاسخنامه — {exam['provider']} {exam['exam_date']}",
        )
        if not sent:
            await _safe_reply_text(update, FILE_SEND_FAILED_MESSAGE)

    await update.message.reply_text(
        "اگه می‌خوای همین آزمون رو چاپ کنیم، دکمه‌ی زیر رو بزن:",
        reply_markup=exam_after_file_keyboard()
    )
    return CHOOSING_EXAM_ACTION


def _exam_back_target_before_date(browse: dict):
    provider = browse.get("provider")
    
    if provider == "ماز":
        maz_type = browse.get("maz_type")
        if maz_type in ("doping", "jame"):
            return CHOOSING_EXAM_MAZ_GRADE, "پایه رو انتخاب کن:", exam_maz_grade_keyboard()
        else:
            return CHOOSING_EXAM_MAZ_TYPE, "نوع ماز رو انتخاب کن:", exam_maz_type_keyboard()
    
    if is_final_exam_provider(provider):
        return CHOOSING_EXAM_SUBJECT, "درس رو انتخاب کن:", exam_subject_keyboard(provider)
    
    return CHOOSING_EXAM_GRADE, "پایه رو انتخاب کن:", exam_grade_keyboard()


async def start_emami_chemistry_print(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start the existing exam print-order path from the collection's inline button."""
    query = update.callback_query
    if query is None:
        return ConversationHandler.END
    try:
        collection_id = int((query.data or "").split(":", 1)[1])
    except (IndexError, TypeError, ValueError):
        await query.answer("درخواست معتبر نیست.", show_alert=True)
        return CHOOSING_CHAPTER

    from database import get_emami_chemistry_collection
    collection = get_emami_chemistry_collection()
    if not collection or collection_id != int(collection["id"]):
        await query.answer("این فایل دیگر در دسترس نیست.", show_alert=True)
        return CHOOSING_CHAPTER

    exam = {
        "id": collection["id"],
        "provider": "مجموعه سوالات نهایی",
        "subject": "شیمی",
        "grade": "دوازدهم",
        "exam_date": "فصل اول",
        "question_file_id": collection["file_id"],
        "question_pages": collection["pages"],
        "answer_file_id": None,
        "answer_pages": None,
    }
    context.user_data["exam_browse"] = {
        "provider": exam["provider"],
        "subject": exam["subject"],
        "grade": exam["grade"],
        "exam": exam,
        "answer_include": False,
    }
    await query.answer()
    units = math.ceil(int(collection["pages"]) / 2)
    per_copy = get_exam_print_price_per_page("پشت‌ورو") * units
    await query.message.reply_text(
        "🖨 سفارش چاپ مجموعه سوالات شیمی\n"
        f"📄 تعداد صفحات: {collection['pages']}\n"
        f"💰 هزینه هر نسخه (سیاه‌وسفید، پشت‌ورو): {format_price(per_copy)}\n\n"
        "تعداد نسخه را انتخاب کنید:",
        reply_markup=exam_quantity_keyboard(),
    )
    return CHOOSING_EXAM_QUANTITY


async def _begin_special_pdf_collection_print(message, context, collection):
    """Enter the existing collection print flow from either a callback or a deep link."""
    context.user_data["order"] = {
        "type": "collection",
        "teacher": collection["teacher"],
        "subject": collection["subject"],
        "grade": collection["grade"],
        "chapter": collection["title"],
        "collection_chapter": collection["chapter"],
        "title": collection["title"],
        "file_name": f"{collection['title']}.pdf",
        "file_id": collection["file_id"],
        "source_file_id": collection["file_id"],
        "collection_id": collection["id"],
        "archive_channel_id": collection.get("archive_channel_id"),
        "archive_message_id": collection.get("archive_message_id"),
        "pages": int(collection["pages"]),
        "quantity": 1,
    }
    await message.reply_text(
        f"🖨 سفارش چاپ مجموعه «{collection['title']}»\n"
        f"📄 تعداد صفحات: {collection['pages']}\n\n"
        "تعداد نسخه مورد نظر را به‌صورت عدد ارسال کنید:",
        reply_markup=restart_keyboard(),
    )
    return WAITING_COLLECTION_QUANTITY


async def start_special_pdf_collection_print(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query is None or not query.message or query.message.chat.type != "private":
        if query:
            await query.answer("برای سفارش چاپ، ابتدا ربات را در گفتگوی خصوصی باز کنید.", show_alert=True)
        return ConversationHandler.END
    try:
        collection_id = int((query.data or "").split(":", 1)[1])
    except (IndexError, TypeError, ValueError):
        await query.answer("درخواست معتبر نیست.", show_alert=True)
        return CHOOSING_CHAPTER

    from database import get_special_pdf_collection_by_id
    collection = get_special_pdf_collection_by_id(collection_id, include_inactive=False)
    if not collection:
        await query.answer("این مجموعه دیگر در دسترس نیست.", show_alert=True)
        return CHOOSING_CHAPTER

    conflict = _collection_conflict(context.user_data)
    if conflict:
        await query.answer(
            "ابتدا مرحلهٔ فعلی سفارش یا پرداخت را تمام کنید؛ اطلاعات سبد شما حفظ می‌شود.",
            show_alert=True,
        )
        return CHOOSING_CHAPTER

    if _is_bare_booklet_selection(context.user_data.get("order")):
        context.user_data.pop("order", None)

    await query.answer()
    return await _begin_special_pdf_collection_print(query.message, context, collection)


async def receive_special_collection_quantity(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state
    order = _get_user_dict(context, "order")
    if not order or order.get("type") != "collection":
        return await _conversation_expired(update, context, CHOOSING_CHAPTER)
    text = (update.message.text or "").strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    if text == BACK_BUTTON:
        await update.message.reply_text(
            "فصل یا مجموعه دیگری را انتخاب کنید:",
            reply_markup=chapter_keyboard(order["grade"], order["teacher"]),
        )
        context.user_data.pop("order", None)
        return CHOOSING_CHAPTER
    try:
        quantity = int(text.replace(",", "").replace("٬", ""))
    except ValueError:
        quantity = 0
    if quantity < 1 or quantity > 100:
        await update.message.reply_text("تعداد نسخه باید عددی بین ۱ تا ۱۰۰ باشد.")
        return WAITING_COLLECTION_QUANTITY
    order["quantity"] = quantity
    await update.message.reply_text(
        f"تعداد نسخه: {quantity}\nنوع چاپ را انتخاب کنید:",
        reply_markup=file_option_keyboard(),
    )
    return CHOOSING_FILE_OPTION


async def cmd_add_special_pdf_collection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END
    context.user_data["admin_special_pdf_collection"] = {}
    await update.message.reply_text(
        "➕ ثبت مجموعه PDF ویژه\n\n"
        "مشخصات را در یک پیام و با جداکننده | ارسال کنید:\n"
        "استاد | درس | پایه | فصل | عنوان\n\n"
        "مثال:\n"
        "امامی | شیمی | دوازدهم | فصل ۱ | مجموعه امتحانات شیمی فصل اول\n\n"
        "سپس فایل PDF را ارسال کنید. برای لغو /cancel را بفرستید."
    )
    return ADMIN_SPECIAL_COLLECTION_METADATA


async def receive_special_collection_metadata(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END
    text = (update.message.text or "").strip()
    if text == BACK_BUTTON:
        return await cancel_special_pdf_collection(update, context)
    parts = [part.strip() for part in text.split("|")]
    if len(parts) != 5:
        await update.message.reply_text("قالب درست: استاد | درس | پایه | فصل | عنوان")
        return ADMIN_SPECIAL_COLLECTION_METADATA
    teacher, subject, grade_text, chapter, title = parts
    grade = grade_from_label(grade_text)
    if teacher not in TEACHERS or not subject or grade not in GRADES:
        await update.message.reply_text("استاد یا پایه معتبر نیست؛ مشخصات را دوباره بررسی کنید.")
        return ADMIN_SPECIAL_COLLECTION_METADATA
    if chapter not in chapters_for_teacher_grade(teacher, grade):
        await update.message.reply_text("فصل معتبر نیست؛ از قالب «فصل ۱» تا فصل‌های مجاز همان استاد استفاده کنید.")
        return ADMIN_SPECIAL_COLLECTION_METADATA
    if not title or len(title) > 120:
        await update.message.reply_text("عنوان باید بین ۱ تا ۱۲۰ نویسه باشد.")
        return ADMIN_SPECIAL_COLLECTION_METADATA
    context.user_data["admin_special_pdf_collection"] = {
        "teacher": teacher, "subject": subject, "grade": grade,
        "chapter": chapter, "title": title,
    }
    await update.message.reply_text(
        f"مشخصات ثبت شد: {teacher} | {subject} | {grade} | {chapter}\n"
        f"عنوان: {title}\n\nحالا فایل PDF همین مجموعه را ارسال کنید."
    )
    return ADMIN_SPECIAL_COLLECTION_FILE


async def receive_special_collection_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END
    data = context.user_data.get("admin_special_pdf_collection") or {}
    if not data:
        await update.message.reply_text("اطلاعات مجموعه پیدا نشد؛ دوباره /addcollection را بفرستید.")
        return ConversationHandler.END
    document = getattr(update.message, "document", None)
    if document is None or not (document.file_name or "").lower().endswith(".pdf"):
        await update.message.reply_text("فقط فایل PDF معتبر ارسال کنید.")
        return ADMIN_SPECIAL_COLLECTION_FILE
    if document.file_size and document.file_size > MAX_FILE_SIZE_BYTES:
        await update.message.reply_text(f"حجم فایل بیش از حد مجاز است؛ حداکثر {MAX_FILE_SIZE_MB} مگابایت.")
        return ADMIN_SPECIAL_COLLECTION_FILE
    from config import SPECIAL_COLLECTION_ARCHIVE_CHANNEL_ID
    if not SPECIAL_COLLECTION_ARCHIVE_CHANNEL_ID:
        await update.message.reply_text(
            "شناسه کانال آرشیو مجموعه‌های ویژه در تنظیمات محیط تست ثبت نشده است."
        )
        return ADMIN_SPECIAL_COLLECTION_FILE

    file_name = os.path.basename((document.file_name or "collection.pdf").replace("\\", "/")) or "collection.pdf"
    # شمارش صفحات فقط در حافظه انجام می‌شود؛ PDF روی دیسک سرور نوشته نمی‌شود.
    from io import BytesIO
    pdf_buffer = BytesIO()
    try:
        telegram_file = await context.bot.get_file(document.file_id)
        await telegram_file.download_to_memory(out=pdf_buffer)
        pdf_buffer.seek(0)
        pages = count_pages(pdf_buffer, file_name)
    except PageCountError as exc:
        await update.message.reply_text(str(exc))
        return ADMIN_SPECIAL_COLLECTION_FILE
    except Exception:
        logger.exception("Downloading special PDF into memory for page counting failed")
        await update.message.reply_text(FILE_DOWNLOAD_FAILED_MESSAGE)
        return ADMIN_SPECIAL_COLLECTION_FILE
    finally:
        pdf_buffer.close()

    archive_caption = (
        f"📚 {data['title']}\n"
        f"استاد: {data['teacher']} | درس: {data['subject']}\n"
        f"پایه: {data['grade']} | {data['chapter']}\n"
        f"تعداد صفحات: {pages}"
    )
    try:
        archived = await context.bot.copy_message(
            chat_id=SPECIAL_COLLECTION_ARCHIVE_CHANNEL_ID,
            from_chat_id=update.effective_chat.id,
            message_id=update.message.message_id,
            caption=archive_caption,
        )
    except Exception:
        logger.exception("Copying special PDF collection to archive channel failed")
        await update.message.reply_text(
            "ارسال فایل به کانال آرشیو ناموفق بود. دسترسی ادمین ربات به کانال را بررسی کنید."
        )
        return ADMIN_SPECIAL_COLLECTION_FILE

    from database import save_special_pdf_collection
    try:
        collection_id = save_special_pdf_collection(
            **data, file_id=document.file_id, pages=pages,
            uploaded_by=update.effective_user.id if update.effective_user else None,
            archive_channel_id=SPECIAL_COLLECTION_ARCHIVE_CHANNEL_ID,
            archive_message_id=archived.message_id,
        )
    except ValueError as exc:
        try:
            await context.bot.delete_message(
                chat_id=SPECIAL_COLLECTION_ARCHIVE_CHANNEL_ID,
                message_id=archived.message_id,
            )
        except Exception:
            logger.exception("Could not remove unregistered archive post after duplicate collection")
        await update.message.reply_text(f"❌ {exc}\nبرای ثبت فایل جدید، عنوان متفاوتی انتخاب کنید.")
        return ADMIN_SPECIAL_COLLECTION_METADATA
    except Exception:
        logger.exception("Saving special PDF collection metadata failed")
        try:
            await context.bot.delete_message(
                chat_id=SPECIAL_COLLECTION_ARCHIVE_CHANNEL_ID,
                message_id=archived.message_id,
            )
        except Exception:
            logger.exception("Could not remove unregistered archive post after database failure")
        await update.message.reply_text(
            "فایل به آرشیو ارسال شد، اما ثبت اطلاعات مجموعه در پایگاه داده ناموفق بود. دوباره تلاش کنید."
        )
        return ADMIN_SPECIAL_COLLECTION_FILE
    context.user_data.pop("admin_special_pdf_collection", None)
    await update.message.reply_text(
        f"✅ مجموعه PDF ویژه ثبت شد.\nشناسه: {collection_id}\n"
        f"عنوان: {data['title']}\nتعداد صفحات: {pages}\n"
        "مجموعه‌های قبلی بدون تغییر باقی ماندند."
    )
    return ConversationHandler.END


async def cancel_special_pdf_collection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("admin_special_pdf_collection", None)
    await update.message.reply_text("ثبت مجموعه PDF لغو شد.")
    return ConversationHandler.END


async def cmd_start_emami_chemistry_upload(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END
    context.user_data["admin_emami_chemistry_upload"] = True
    await update.message.reply_text(
        "لطفاً فایل PDF مجموعه سوالات نهایی شیمی فصل اول پایه دوازدهم را ارسال کنید.\n"
        "این فایل جایگزین نسخه قبلی این مجموعه خواهد شد. برای انصراف /cancel را بفرستید."
    )
    return ADMIN_EMAMI_CHEMISTRY_FILE


async def admin_cancel_emami_chemistry_upload(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("admin_emami_chemistry_upload", None)
    await update.message.reply_text("بارگذاری مجموعه لغو شد.")
    return ConversationHandler.END


async def admin_receive_emami_chemistry_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END
    if getattr(update.message, "text", None) == "/cancel":
        context.user_data.pop("admin_emami_chemistry_upload", None)
        await update.message.reply_text("بارگذاری لغو شد.")
        return ConversationHandler.END

    document = getattr(update.message, "document", None)
    if document is None or not (document.file_name or "").lower().endswith(".pdf"):
        await update.message.reply_text("فقط فایل PDF معتبر ارسال کنید.")
        return ADMIN_EMAMI_CHEMISTRY_FILE
    if document.file_size and document.file_size > MAX_FILE_SIZE_BYTES:
        await update.message.reply_text(
            f"حجم فایل بیش از حد مجاز است؛ حداکثر {MAX_FILE_SIZE_MB} مگابایت."
        )
        return ADMIN_EMAMI_CHEMISTRY_FILE

    file_name = os.path.basename((document.file_name or "emami_chemistry_collection.pdf").replace("\\", "/")) or "emami_chemistry_collection.pdf"
    with tempfile.TemporaryDirectory() as tmp_dir:
        local_path = os.path.join(tmp_dir, file_name)
        if not await _safe_download(context.bot, document.file_id, local_path):
            await update.message.reply_text(FILE_DOWNLOAD_FAILED_MESSAGE)
            return ADMIN_EMAMI_CHEMISTRY_FILE
        try:
            pages = count_pages(local_path, file_name)
        except PageCountError as exc:
            await update.message.reply_text(str(exc))
            return ADMIN_EMAMI_CHEMISTRY_FILE

    from database import save_emami_chemistry_collection
    uploaded_by = update.effective_user.id if update.effective_user else None
    save_emami_chemistry_collection(
        file_id=document.file_id,
        pages=pages,
        uploaded_by=uploaded_by,
    )
    from database import save_special_pdf_collection
    save_special_pdf_collection(
        title="مجموعه سوالات نهایی شیمی فصل اول پایه دوازدهم",
        teacher="امامی", subject="شیمی", grade="دوازدهم", chapter="فصل ۱",
        file_id=document.file_id, pages=pages, uploaded_by=uploaded_by,
        replace_existing=True,
    )
    context.user_data.pop("admin_emami_chemistry_upload", None)
    await update.message.reply_text(
        "✅ فایل مجموعه سوالات نهایی شیمی فصل اول پایه دوازدهم ثبت شد.\n"
        f"تعداد صفحات: {pages}\n"
        "نسخه قبلی این مجموعه با فایل جدید جایگزین شد."
    )
    return ConversationHandler.END


def _exam_print_inline_keyboard(exam_id: int):
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🖨 پرینت این فایل", callback_data=f"print_exam:{int(exam_id)}")
    ]])


async def _begin_exam_print_flow(message, context: ContextTypes.DEFAULT_TYPE, exam: dict):
    context.user_data["exam_browse"] = {
        "provider": exam.get("provider"),
        "subject": exam.get("subject"),
        "grade": exam.get("grade"),
        "exam": exam,
        "answer_include": False,
    }
    if not _exam_question_pages_ready(exam):
        await message.reply_text(EXAM_PAGES_MISSING_MESSAGE)
        return CHOOSING_EXAM_ACTION

    if exam.get("answer_file_id"):
        await message.reply_text(
            "📄 تعداد صفحات دفترچه سؤال: "
            f"{exam.get('question_pages')}\n\nآیا پاسخنامه هم چاپ شود؟",
            reply_markup=exam_answer_keyboard(),
        )
        return CHOOSING_EXAM_ANSWER_INCLUDE

    units = math.ceil(int(exam["question_pages"]) / 2)
    per_copy = get_exam_print_price_per_page("پشت‌ورو") * units
    await message.reply_text(
        "🖨 سفارش چاپ فایل آزمون\n"
        f"📄 تعداد صفحات: {exam['question_pages']}\n"
        f"💰 هزینه هر نسخه (سیاه‌وسفید، پشت‌ورو): {format_price(per_copy)}\n\n"
        "تعداد نسخه را انتخاب کنید:",
        reply_markup=exam_quantity_keyboard(),
    )
    return CHOOSING_EXAM_QUANTITY


async def start_pending_exam_print(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if getattr(update.message, "text", None) != PRINT_PENDING_FILE_BUTTON:
        return ConversationHandler.END

    collection_id = context.user_data.pop("pending_print_collection_id", None)
    if collection_id:
        conflict = _collection_conflict(context.user_data)
        if conflict:
            context.user_data["pending_print_collection_id"] = collection_id
            await update.message.reply_text(
                "ابتدا مرحلهٔ فعلی سفارش یا پرداخت را تمام کنید. "
                "سبد خرید و اطلاعات فعلی شما حفظ شده‌اند؛ سپس همین دکمه را دوباره بزنید."
            )
            return ConversationHandler.END

        if _is_bare_booklet_selection(context.user_data.get("order")):
            context.user_data.pop("order", None)

        from database import get_special_pdf_collection_by_id
        collection = get_special_pdf_collection_by_id(int(collection_id), include_inactive=False)
        if not collection:
            await update.message.reply_text(
                "این مجموعه دیگر در دسترس نیست.", reply_markup=main_keyboard()
            )
            return ConversationHandler.END
        return await _begin_special_pdf_collection_print(update.message, context, collection)

    exam_id = context.user_data.pop("pending_print_exam_id", None)
    if not exam_id:
        await update.message.reply_text("درخواست چاپ معلقی پیدا نشد.", reply_markup=main_keyboard())
        return ConversationHandler.END
    exam = get_exam(int(exam_id))
    if not exam or not exam.get("question_file_id"):
        await update.message.reply_text("فایل آزمون دیگر در دسترس نیست.", reply_markup=main_keyboard())
        return ConversationHandler.END
    return await _begin_exam_print_flow(update.message, context, exam)


async def channel_exam_print_entry(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Bridge a channel PDF button to the user's private bot conversation."""
    query = update.callback_query
    if query is None:
        return
    try:
        exam_id = int((query.data or "").split(":", 1)[1])
    except (IndexError, TypeError, ValueError):
        await query.answer("درخواست معتبر نیست.", show_alert=True)
        return
    exam = get_exam(exam_id)
    if not exam or not exam.get("question_file_id"):
        await query.answer("این فایل در سامانه ثبت نشده است.", show_alert=True)
        return

    await query.answer()
    context.user_data["pending_print_exam_id"] = exam_id
    user = query.from_user
    if get_user(user.id):
        try:
            await context.bot.send_message(
                chat_id=user.id,
                text="فایل آزمون انتخاب شد. برای ادامه سفارش چاپ، دکمه زیر را بزنید:",
                reply_markup=ReplyKeyboardMarkup([[PRINT_PENDING_FILE_BUTTON]], resize_keyboard=True),
            )
            return
        except Exception:
            logger.info("ارسال پیام خصوصی برای کاربر %s ممکن نشد؛ لینک شروع نمایش داده می‌شود", user.id)

    bot_info = await context.bot.get_me()
    deep_link = f"https://t.me/{bot_info.username}?start=print_exam_{exam_id}"
    link_markup = InlineKeyboardMarkup([[
        InlineKeyboardButton("▶️ شروع ربات و ادامه سفارش چاپ", url=deep_link)
    ]])
    target_chat = query.message.chat_id if query.message else user.id
    await context.bot.send_message(
        chat_id=target_chat,
        text="برای ادامه سفارش چاپ این فایل، ابتدا ربات را Start کنید:",
        reply_markup=link_markup,
    )


async def attach_exam_print_button_to_channel_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Copy a registered exam PDF as a bot-authored post with its print button."""
    message = update.channel_post or update.effective_message
    document = getattr(message, "document", None) if message else None
    if document is None:
        return

    from database import get_exam_by_question_file
    exam = get_exam_by_question_file(
        file_id=document.file_id,
        file_unique_id=document.file_unique_id,
    )
    if not exam:
        logger.info("فایل گروه/کانال آزمون با کاتالوگ ثبت‌شده تطبیق نداشت")
        return

    try:
        # Bot API cannot reliably add markup to a post authored by another admin.
        # Copying creates a bot-authored PDF post with the inline keyboard attached.
        await context.bot.copy_message(
            chat_id=message.chat_id,
            from_chat_id=message.chat_id,
            message_id=message.message_id,
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    "🖨 پرینت این فایل",
                    callback_data=f"channel_print_exam:{exam['id']}",
                )
            ]]),
        )
    except Exception as exc:
        logger.warning(
            "کپی فایل آزمون با دکمه چاپ ممکن نشد: %s: %s",
            type(exc).__name__, exc,
        )


async def start_exam_print_from_inline(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Use the existing exam price/quantity flow when the PDF inline button is pressed."""
    query = update.callback_query
    if query is None:
        return ConversationHandler.END
    if not query.message or query.message.chat.type != "private":
        await query.answer(
            "برای سفارش چاپ، ابتدا ربات را در گفتگوی خصوصی باز کنید.",
            show_alert=True,
        )
        return ConversationHandler.END

    try:
        exam_id = int((query.data or "").split(":", 1)[1])
    except (IndexError, TypeError, ValueError):
        await query.answer("درخواست معتبر نیست.", show_alert=True)
        return CHOOSING_EXAM_ACTION

    exam = get_exam(exam_id)
    if not exam or not exam.get("question_file_id"):
        await query.answer("این فایل دیگر در دسترس نیست.", show_alert=True)
        return CHOOSING_EXAM_ACTION

    await query.answer()
    return await _begin_exam_print_flow(query.message, context, exam)


async def choose_exam_action(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    exam = browse.get("exam")
    if not exam:
        await update.message.reply_text(
            "لطفاً ابتدا یک تاریخ آزمون انتخاب کنید.",
            reply_markup=exam_date_keyboard(browse.get("exam_rows", []))
        )
        return CHOOSING_EXAM_DATE

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "📅 تاریخ آزمون رو انتخاب کن:",
            reply_markup=exam_date_keyboard(browse["exam_rows"])
        )
        return CHOOSING_EXAM_DATE

    if text == PRINT_THIS_FILE_BUTTON:
        if not _exam_question_pages_ready(exam):
            await update.message.reply_text(
                EXAM_PAGES_MISSING_MESSAGE,
                reply_markup=exam_after_file_keyboard()
            )
            return CHOOSING_EXAM_ACTION

        if exam.get("answer_file_id"):
            await update.message.reply_text(
                "آیا پاسخنامه هم چاپ شود؟",
                reply_markup=exam_answer_keyboard()
            )
            return CHOOSING_EXAM_ANSWER_INCLUDE

        browse["answer_include"] = False
        await update.message.reply_text(
            "تعداد نسخه؟",
            reply_markup=exam_quantity_keyboard()
        )
        return CHOOSING_EXAM_QUANTITY

    await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
    return CHOOSING_EXAM_ACTION


async def choose_exam_answer_include(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "اگه می‌خوای همین آزمون رو چاپ کنیم، دکمه‌ی زیر رو بزن:",
            reply_markup=exam_after_file_keyboard()
        )
        return CHOOSING_EXAM_ACTION

    if text == WITH_ANSWER_BUTTON:
        browse["answer_include"] = True
    elif text == ONLY_QUESTION_BUTTON:
        browse["answer_include"] = False
    else:
        await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
        return CHOOSING_EXAM_ANSWER_INCLUDE

    blocker = _exam_cart_blocker(browse)

    if blocker:
        browse["answer_include"] = False
        await update.message.reply_text(
            blocker,
            reply_markup=exam_answer_keyboard()
        )
        return CHOOSING_EXAM_ANSWER_INCLUDE

    await update.message.reply_text(
        "تعداد نسخه؟",
        reply_markup=exam_quantity_keyboard()
    )
    return CHOOSING_EXAM_QUANTITY


EXAM_PAGES_MISSING_MESSAGE = (
    "⚠️ تعداد صفحات دفترچه سؤال این آزمون هنوز در سامانه ثبت نشده است، "
    "بنابراین قیمت‌گذاری و سفارش چاپ آن ممکن نیست.\n"
    "لطفاً آزمون دیگری انتخاب کنید یا بعداً دوباره تلاش کنید."
)

EXAM_ANSWER_PAGES_MISSING_MESSAGE = (
    "⚠️ تعداد صفحات پاسخنامه‌ی این آزمون هنوز ثبت نشده، بنابراین سفارش «همراه پاسخنامه» ممکن نیست.\n"
    "اگر فقط دفترچه سؤال را می‌خواهید، گزینه‌ی «فقط دفترچه سؤال» را بزنید."
)


def _positive_int(value) -> bool:
    try:
        return int(value) > 0
    except (TypeError, ValueError):
        return False


def _exam_question_pages_ready(exam: dict) -> bool:
    return _positive_int(exam.get("question_pages"))


def _exam_answer_pages_ready(exam: dict) -> bool:
    if not exam.get("answer_file_id"):
        return False
    return _positive_int(exam.get("answer_pages"))


def _exam_cart_blocker(browse: dict):
    """
    اگر آزمون انتخاب‌شده صفحه‌ی سؤال یا پاسخنامه‌ی قابل اتکا نداشته باشد، دلیلش را
    برمی‌گرداند تا آیتمی با قیمت ۰ (یا چاپ ۰ صفحه) وارد سبد نشود.
    خروجی: متن خطا یا None
    """
    exam = browse.get("exam")
    if not exam:
        return None
    if not _exam_question_pages_ready(exam):
        return EXAM_PAGES_MISSING_MESSAGE
    if browse.get("answer_include", False) and not _exam_answer_pages_ready(exam):
        return EXAM_ANSWER_PAGES_MISSING_MESSAGE
    return None


class ExamPagesNotReady(ValueError):
    """
    وقتی تعداد صفحات دفترچه سؤال (یا پاسخنامه، در صورت درخواست) برای آزمون
    انتخاب‌شده ثبت نشده باشد، این خطا پرتاب می‌شود.

    این یک «محافظ نهایی» است: حتی اگر مسیری در آینده فراموش کند قبل از
    ساخت آیتم، صفحه‌ها را چک کند، آیتمی با قیمت ۰ وارد سبد نمی‌شود.
    """

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _build_exam_item(browse: dict, quantity: int) -> dict:
    """
    ساخت آیتم سبد از آزمون انتخاب‌شده.

    محافظ قطعی: اگر question_pages ثبت نشده/صفر/منفی باشد، یا اگر پاسخنامه
    خواسته شده باشد ولی answer_pages معتبر نباشد، این تابع اجازه‌ی ساخت آیتم
    نمی‌دهد و ExamPagesNotReady پرتاب می‌کند. بنابراین قیمت صفر یا قیمت
    ناقص هرگز وارد سبد خرید نمی‌شود.
    """
    exam = browse.get("exam")
    if not exam:
        raise ExamPagesNotReady(EXAM_PAGES_MISSING_MESSAGE)

    answer_include = browse.get("answer_include", False)

    # --- محافظ ۱: دفترچه سؤال حتماً باید تعداد صفحه‌ی معتبر داشته باشد ---
    if not _exam_question_pages_ready(exam):
        raise ExamPagesNotReady(EXAM_PAGES_MISSING_MESSAGE)

    # --- محافظ ۲: اگر پاسخنامه هم خواسته شده، صفحاتش هم باید معتبر باشد ---
    if answer_include and not _exam_answer_pages_ready(exam):
        raise ExamPagesNotReady(EXAM_ANSWER_PAGES_MISSING_MESSAGE)

    side = "پشت‌ورو"

    question_pages = exam.get("question_pages") or 0

    answer_pages = 0
    if answer_include and exam.get("answer_pages"):
        answer_pages = exam["answer_pages"]

    pages = question_pages + answer_pages

    per_page = get_exam_print_price_per_page(side)
    units = math.ceil(question_pages / 2) + math.ceil(answer_pages / 2)
    price = per_page * units * quantity

    chapter = f"{exam['subject']} - {exam['exam_date']}"
    if answer_include:
        chapter += " + پاسخنامه"

    return {
        "type": "exam",
        "teacher": exam["provider"],
        "grade": exam["grade"],
        "chapter": chapter,
        "print_type": f"سیاه‌وسفید - {side}",
        "price": price,
        "pages": pages,
        "quantity": quantity,
        "exam_id": exam["id"],
        "provider": exam.get("provider"),
        "subject": exam.get("subject"),
        "exam_date": exam.get("exam_date"),
    }


async def choose_exam_quantity(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    exam = browse.get("exam")
    if not exam:
        await update.message.reply_text(
            "لطفاً ابتدا یک تاریخ آزمون انتخاب کنید.",
            reply_markup=exam_date_keyboard(browse.get("exam_rows", []))
        )
        return CHOOSING_EXAM_DATE

    if text == BACK_BUTTON:
        if browse["exam"].get("answer_file_id"):
            await update.message.reply_text(
                "آیا پاسخنامه هم چاپ شود؟",
                reply_markup=exam_answer_keyboard()
            )
            return CHOOSING_EXAM_ANSWER_INCLUDE

        await update.message.reply_text(
            "اگه می‌خوای همین آزمون رو چاپ کنیم، دکمه‌ی زیر رو بزن:",
            reply_markup=exam_after_file_keyboard()
        )
        return CHOOSING_EXAM_ACTION

    if text == CUSTOM_QUANTITY_BUTTON:
        await update.message.reply_text(
            "تعداد نسخه مورد نظر رو به‌صورت عدد بفرست:",
            reply_markup=restart_keyboard()
        )
        return WAITING_EXAM_QUANTITY_CUSTOM

    quantity = quantity_from_label(text)

    if quantity is None:
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌های زیر را انتخاب کنید.",
            reply_markup=exam_quantity_keyboard()
        )
        return CHOOSING_EXAM_QUANTITY

    blocker = _exam_cart_blocker(browse)

    if blocker:
        await update.message.reply_text(
            blocker,
            reply_markup=exam_date_keyboard(browse.get("exam_rows", []))
        )
        return CHOOSING_EXAM_DATE

    try:
        item = _build_exam_item(browse, quantity)
    except ExamPagesNotReady as exc:
        await update.message.reply_text(
            exc.message,
            reply_markup=exam_date_keyboard(browse.get("exam_rows", []))
        )
        return CHOOSING_EXAM_DATE

    context.user_data["order"] = item
    context.user_data.pop("exam_browse", None)

    return await _finish_item(update, context)


async def receive_exam_quantity_custom(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "تعداد نسخه؟",
            reply_markup=exam_quantity_keyboard()
        )
        return CHOOSING_EXAM_QUANTITY

    if not text.strip().isdigit():
        await update.message.reply_text(
            "لطفاً فقط یه عدد بفرست (مثلاً 15).",
            reply_markup=restart_keyboard()
        )
        return WAITING_EXAM_QUANTITY_CUSTOM

    quantity = int(text.strip())

    if quantity < 1 or quantity > 500:
        await update.message.reply_text(
            "عدد باید بین ۱ تا ۵۰۰ باشه. دوباره بفرست:",
            reply_markup=restart_keyboard()
        )
        return WAITING_EXAM_QUANTITY_CUSTOM

    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    blocker = _exam_cart_blocker(browse)

    if blocker:
        await update.message.reply_text(
            blocker,
            reply_markup=exam_date_keyboard(browse.get("exam_rows", []))
        )
        return CHOOSING_EXAM_DATE

    try:
        item = _build_exam_item(browse, quantity)
    except ExamPagesNotReady as exc:
        await update.message.reply_text(
            exc.message,
            reply_markup=exam_date_keyboard(browse.get("exam_rows", []))
        )
        return CHOOSING_EXAM_DATE

    context.user_data["order"] = item
    context.user_data.pop("exam_browse", None)

    return await _finish_item(update, context)


# ================================================================
# 📚 مراحل ماز (دوپینگ و جامع)
# ================================================================

async def choose_exam_maz_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "مؤسسه رو انتخاب کن:",
            reply_markup=exam_provider_keyboard()
        )
        return CHOOSING_EXAM_PROVIDER

    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    if text == "📘 دوپینگ ماز":
        browse["maz_type"] = "doping"
        _track_analytics(update, context, "exam_variant_selected", "exam", provider="ماز", item_key="دوپینگ")
        await update.message.reply_text(
            "رشته تحصیلی خود را انتخاب کنید:",
            reply_markup=exam_field_keyboard()
        )
        return CHOOSING_EXAM_MAZ_FIELD

    if text == "📚 آزمون‌های جامع":
        browse["maz_type"] = "jame"
        _track_analytics(update, context, "exam_variant_selected", "exam", provider="ماز", item_key="آزمون‌های جامع")
        await update.message.reply_text(
            "رشته تحصیلی خود را انتخاب کنید:",
            reply_markup=exam_field_keyboard()
        )
        return CHOOSING_EXAM_MAZ_FIELD

    await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
    return CHOOSING_EXAM_MAZ_TYPE


async def choose_exam_maz_field(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "نوع ماز رو انتخاب کن:",
            reply_markup=exam_maz_type_keyboard()
        )
        return CHOOSING_EXAM_MAZ_TYPE

    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    field_map = {
        "🧪 تجربی": "تجربی",
        "📐 ریاضی فیزیک": "ریاضی فیزیک",
        "📖 انسانی": "انسانی",
    }

    if text not in field_map:
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌های زیر را انتخاب کنید.",
            reply_markup=exam_field_keyboard()
        )
        return CHOOSING_EXAM_MAZ_FIELD

    field = field_map[text]
    browse["field"] = field
    _track_analytics(
        update, context, "exam_field_selected", "exam", provider="ماز", subject=field
    )

    await update.message.reply_text(
        "پایه رو انتخاب کن:",
        reply_markup=exam_maz_grade_keyboard()
    )
    return CHOOSING_EXAM_MAZ_GRADE


async def choose_exam_maz_grade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "رشته تحصیلی خود را انتخاب کنید:",
            reply_markup=exam_field_keyboard()
        )
        return CHOOSING_EXAM_MAZ_FIELD

    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    grade = exam_grade_from_label(text)
    if grade is None:
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌های زیر را انتخاب کنید.",
            reply_markup=exam_maz_grade_keyboard()
        )
        return CHOOSING_EXAM_MAZ_GRADE

    browse["grade"] = grade
    _track_analytics(
        update, context, "exam_grade_selected", "exam",
        provider="ماز", grade=grade, subject=browse.get("subject"),
    )

    maz_type = browse.get("maz_type")
    field = browse.get("field")

    if maz_type == "jame":
        browse["subject"] = f"آزمون جامع {grade}"
    else:
        subject_map = {
            "تجربی": {
                "دهم": "زیست دهم",
                "یازدهم": "زیست یازدهم",
                "دوازدهم": "زیست دوازدهم",
            },
            "ریاضی فیزیک": {
                "دهم": "ریاضی دهم",
                "یازدهم": "ریاضی یازدهم",
                "دوازدهم": "ریاضی دوازدهم",
            },
            "انسانی": {
                "دهم": "جامعه‌شناسی دهم",
                "یازدهم": "جامعه‌شناسی یازدهم",
                "دوازدهم": "جامعه‌شناسی دوازدهم",
            },
        }
        browse["subject"] = subject_map.get(field, {}).get(grade, "")

        if not browse["subject"]:
            await update.message.reply_text(
                "❌ برای این ترکیب رشته و پایه، درسی تعریف نشده است.\n"
                "لطفاً گزینه‌ی دیگری را انتخاب کنید.",
                reply_markup=exam_maz_grade_keyboard()
            )
            return CHOOSING_EXAM_MAZ_GRADE

    return await _load_exam_dates(update, context, grade=grade)


# ---------------------------------------------------------------------------
# مسیر آزمون‌های خیلی سبز
# ---------------------------------------------------------------------------

async def choose_exam_kheili_grade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "مؤسسه رو انتخاب کن:",
            reply_markup=exam_provider_keyboard()
        )
        return CHOOSING_EXAM_PROVIDER

    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    grade = exam_grade_from_label(text)
    if grade is None:
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌های زیر را انتخاب کنید.",
            reply_markup=exam_grade_keyboard()
        )
        return CHOOSING_EXAM_KHEILI_GRADE

    browse["grade"] = grade
    _track_analytics(
        update, context, "exam_grade_selected", "exam", provider="خیلی سبز", grade=grade
    )

    await update.message.reply_text(
        "رشته رو انتخاب کن:",
        reply_markup=exam_subject_keyboard("خیلی سبز")
    )
    return CHOOSING_EXAM_KHEILI_FIELD


async def choose_exam_kheili_field(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "پایه رو انتخاب کن:",
            reply_markup=exam_grade_keyboard()
        )
        return CHOOSING_EXAM_KHEILI_GRADE

    subject = subject_from_label(text, provider="خیلی سبز")
    if subject is None:
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌های زیر را انتخاب کنید.",
            reply_markup=exam_subject_keyboard("خیلی سبز")
        )
        return CHOOSING_EXAM_KHEILI_FIELD

    browse["subject"] = subject
    _track_analytics(
        update, context, "exam_subject_selected", "exam",
        provider="خیلی سبز", grade=browse.get("grade"), subject=subject,
    )
    return await _load_exam_dates(update, context, grade=browse["grade"])


# ---------------------------------------------------------------------------
# مسیر آرمان — فقط انتخاب پایه (دهم/یازدهم/دوازدهم)، بدون انتخاب درس
# ---------------------------------------------------------------------------

async def choose_exam_ahram_grade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    browse = _get_user_dict(context, "exam_browse")
    if not browse:
        await update.message.reply_text(
            "لطفاً دوباره از منوی آزمون‌ها شروع کنید.",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "موسسه رو انتخاب کن:",
            reply_markup=exam_provider_keyboard()
        )
        return CHOOSING_EXAM_PROVIDER

    grade = exam_grade_from_label(text)
    if grade is None:
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌های زیر را انتخاب کنید.",
            reply_markup=exam_grade_keyboard()
        )
        return CHOOSING_EXAM_AHRAM_GRADE

    _track_analytics(
        update, context, "exam_grade_selected", "exam", provider="آرمان", grade=grade
    )
    return await _load_exam_dates(update, context, grade=grade)


# ---------------------------------------------------------------------------
# مسیر آرشیو جامع امتحان نهایی
# ---------------------------------------------------------------------------

async def choose_final_exam_archive(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = (update.message.text or "").strip()

    # 백 버튼 텍스트의 변형(공백, 이모지 변형 등)을 모두 처리
    if text == BACK_BUTTON or text.replace(" ", "") == BACK_BUTTON.replace(" ", "") or "بازگشت" in text:
        await update.message.reply_text(
            "📚 مؤسسه رو انتخاب کن:",
            reply_markup=exam_provider_keyboard()
        )
        return CHOOSING_EXAM_PROVIDER

    subject = final_exam_archive_from_label(text)
    if subject is None:
        await update.message.reply_text(
            "لطفاً یکی از دروس زیر را انتخاب کنید.",
            reply_markup=final_exam_archive_keyboard()
        )
        return CHOOSING_EXAM_FINAL_ARCHIVE

    _track_analytics(
        update, context, "exam_subject_selected", "exam",
        provider="آرشیو امتحان نهایی", subject=subject,
    )
    from database import get_final_exam_archive

    exam = get_final_exam_archive(subject)
    if not exam or not exam.get("question_file_id"):
        await update.message.reply_text(
            f"❌ فایل آرشیو برای درس «{subject}» هنوز ثبت نشده است.",
            reply_markup=final_exam_archive_keyboard()
        )
        return CHOOSING_EXAM_FINAL_ARCHIVE

    _track_analytics(
        update, context, "exam_selected", "exam",
        provider="آرشیو امتحان نهایی", grade=exam.get("grade") or "نهایی",
        subject=subject, item_key="آرشیو جامع", item_id=exam.get("id"),
    )

    # Store exam info for print action (same as choose_exam_date)
    browse = _get_user_dict(context, "exam_browse")
    if browse is None:
        browse = {}
        context.user_data["exam_browse"] = browse
    browse["exam"] = exam

    # Send question file
    sent = await _safe_send_document(
        context.bot,
        chat_id=update.effective_chat.id,
        document=exam["question_file_id"],
        caption=f"📚 آرشیو جامع امتحان نهایی — {subject}",
        reply_markup=_exam_print_inline_keyboard(exam["id"]),
    )
    if not sent:
        await _safe_reply_text(update, FILE_SEND_FAILED_MESSAGE)
        return CHOOSING_EXAM_FINAL_ARCHIVE

    # Send answer file if exists
    if exam.get("answer_file_id"):
        sent = await _safe_send_document(
            context.bot,
            chat_id=update.effective_chat.id,
            document=exam["answer_file_id"],
            caption=f"📝 پاسخنامه آرشیو جامع امتحان نهایی — {subject}",
        )
        if not sent:
            await _safe_reply_text(update, FILE_SEND_FAILED_MESSAGE)

    # Show print button (same as other exam flows)
    await update.message.reply_text(
        "اگه می‌خوای همین فایل رو چاپ کنیم، دکمه‌ی زیر رو بزن:",
        reply_markup=exam_after_file_keyboard()
    )
    return CHOOSING_EXAM_ACTION


# ---------------------------------------------------------------------------
# مسیر ارسال جزوه دلخواه (آپلود فایل ورد / پی‌دی‌اف)
# ---------------------------------------------------------------------------

async def start_custom_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    _start_analytics_session(context)
    _track_analytics(update, context, "section_opened", "custom")
    context.user_data["order"] = {"type": "custom"}

    await update.message.reply_text(
        "📎 لطفاً فایل جزوه‌ی خودت رو به‌صورت Word (.docx) یا PDF ارسال کن.\n"
        "تعداد صفحاتش رو خودم می‌شمارم.",
        reply_markup=restart_keyboard()
    )

    return WAITING_FILE


async def receive_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    if getattr(update.message, "text", None) == BACK_BUTTON:
        await update.message.reply_text(
            "📚 نوع جزوه رو انتخاب کن:",
            reply_markup=main_keyboard()
        )
        return ORDER_ENTRY

    document = update.message.document

    if document is None:
        await update.message.reply_text(
            "لطفاً فایل رو به‌صورت Word (.docx) یا PDF ارسال کن، نه متن یا عکس.",
            reply_markup=restart_keyboard()
        )
        return WAITING_FILE

    file_name = os.path.basename((document.file_name or "file").replace("\\", "/")) or "file"

    if document.file_size and document.file_size > MAX_FILE_SIZE_BYTES:
        await update.message.reply_text(
            f"⚠️ حجم این فایل بیش از حد مجازه (حداکثر {MAX_FILE_SIZE_MB} مگابایت).\n"
            "لطفاً فایل رو فشرده (zip) کن یا به چند بخش تقسیم کن و دوباره بفرست.",
            reply_markup=restart_keyboard()
        )
        return WAITING_FILE

    with tempfile.TemporaryDirectory() as tmp_dir:
        local_path = os.path.join(tmp_dir, file_name)

        if not await _safe_download(context.bot, document.file_id, local_path):
            await _safe_reply_text(
                update, FILE_DOWNLOAD_FAILED_MESSAGE, restart_keyboard()
            )
            return WAITING_FILE

        try:
            pages = count_pages(local_path, file_name)
        except PageCountError as e:
            await update.message.reply_text(str(e))
            return WAITING_FILE

    order = _get_user_dict(context, "order")
    if order is None:
        return await _conversation_expired(update, context, WAITING_FILE)

    order["file_name"] = file_name
    order["pages"] = pages
    order["file_id"] = document.file_id

    await update.message.reply_text(
        f"📄 تعداد صفحات: {pages}\n\nنوع چاپ را انتخاب کنید:",
        reply_markup=file_option_keyboard()
    )

    return CHOOSING_FILE_OPTION


async def choose_file_option(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    order = _get_user_dict(context, "order")

    if text == BACK_BUTTON:
        if order and order.get("type") == "collection":
            await update.message.reply_text(
                "تعداد نسخه مورد نظر را به‌صورت عدد ارسال کنید:",
                reply_markup=restart_keyboard()
            )
            return WAITING_COLLECTION_QUANTITY
        await update.message.reply_text(
            "📎 لطفاً فایل جزوه‌ی خودت رو دوباره ارسال کن:",
            reply_markup=restart_keyboard()
        )
        return WAITING_FILE

    result = file_option_from_label(text)

    if result is None:
        await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
        return CHOOSING_FILE_OPTION

    color, side = result
    order = _get_user_dict(context, "order")
    pages = (order or {}).get("pages")
    if order is None or not pages:
        return await _conversation_expired(update, context, WAITING_FILE)

    quantity = max(1, _positive_count(order.get("quantity")) or 1)
    per_unit_price = get_custom_print_price(color, side)

    if side == "پشت‌ورو":
        units = math.ceil(pages / 2)
    else:
        units = pages

    price = units * per_unit_price * quantity

    order["print_type"] = f"{color} - {side}"
    order["price"] = price

    await update.message.reply_text(
        f"💰 هزینه چاپ: {format_price(price)} ({pages} صفحه)\n\n"
        "نوع صحافی رو انتخاب کن:",
        reply_markup=binding_keyboard(pages)
    )

    return CHOOSING_BINDING


async def choose_binding(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    order = _get_user_dict(context, "order")
    pages = (order or {}).get("pages")
    if order is None or not pages:
        return await _conversation_expired(update, context, WAITING_FILE)

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "نوع چاپ را انتخاب کنید:",
            reply_markup=file_option_keyboard()
        )
        return CHOOSING_FILE_OPTION

    result = binding_from_label(text, pages)

    if result is None:
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌های زیر را انتخاب کنید.",
            reply_markup=binding_keyboard(pages)
        )
        return CHOOSING_BINDING

    binding_name, binding_price = result
    order["binding"] = binding_name
    quantity = max(1, _positive_count(order.get("quantity")) or 1)
    order["price"] = order.get("price", 0) + binding_price * quantity

    return await _finish_item(update, context)


# ---------------------------------------------------------------------------
# مراحل مشترک: تحویل، آدرس، شماره تماس، رسید پرداخت
# ---------------------------------------------------------------------------

async def choose_delivery(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text

    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    if text == BACK_BUTTON:
        context.user_data.pop("checkout", None)
        return await _show_add_more_prompt(update, context)

    checkout = _get_user_dict(context, "checkout")
    if checkout is None:
        return await _conversation_expired(update, context, ORDER_ENTRY)

    cart = _get_cart(context)
    has_emami = any(item.get("teacher") == "امامی" for item in cart)

    if text == "🏪 تحویل حضوری":
        checkout["delivery"] = "تحویل حضوری"
        checkout["address"] = None
        checkout["delivery_fee"] = 0
        _recompute_price(checkout)
        checkout["_phone_back"] = "delivery"

        await update.message.reply_text(
            "☎️ لطفاً شماره تماس خودتون رو ارسال کنید:",
            reply_markup=restart_keyboard()
        )
        return WAITING_PHONE

    if text.startswith("🚚 ارسال"):
        await update.message.reply_text(
            "توجه: هزینه ارسال جداگانه است و بعد از هماهنگی اعلام می‌شود.\n\n"
            "محل ارسال را انتخاب کنید:",
            reply_markup=delivery_location_keyboard("امامی" if has_emami else None)
        )
        return CHOOSING_DELIVERY_LOCATION

    await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
    return CHOOSING_DELIVERY


async def choose_delivery_location(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text

    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "روش دریافت سفارش را انتخاب کنید:",
            reply_markup=delivery_keyboard()
        )
        return CHOOSING_DELIVERY

    checkout = _get_user_dict(context, "checkout")
    if checkout is None:
        return await _conversation_expired(update, context, CHOOSING_DELIVERY)

    if text.startswith("🏫 ارسال به آموزشگاه پگاه و پویا"):
        fee = get_delivery_fee()
        checkout["delivery"] = "ارسال به آموزشگاه پگاه و پویا"
        checkout["address"] = "آموزشگاه پگاه و پویا"
        checkout["delivery_fee"] = fee
        _recompute_price(checkout)
        checkout["_phone_back"] = "delivery_location"

        await update.message.reply_text(
            f"💰 مبلغ نهایی سفارش شما: {format_price(checkout.get('price'))}\n"
            f"🚚 هزینه ارسال: {format_price(fee)}\n\n"
            "☎️ لطفاً شماره تماس خودتون رو ارسال کنید:",
            reply_markup=restart_keyboard()
        )
        return WAITING_PHONE

    if text == "🏠 ارسال به آدرس شخصی (هزینه ارسال با خود شماست)":
        checkout["delivery"] = "ارسال به آدرس شخصی"
        checkout["delivery_fee"] = 0
        _recompute_price(checkout)

        await update.message.reply_text(
            f"💰 مبلغ نهایی سفارش شما: {format_price(checkout.get('price'))}\n"
            "ℹ️ هزینه ارسال با خود شماست\n\n"
            "لطفاً آدرس کامل خود را ارسال کنید:",
            reply_markup=restart_keyboard()
        )
        return WAITING_ADDRESS

    await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
    return CHOOSING_DELIVERY_LOCATION


async def receive_address(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    cart = _get_cart(context)
    has_emami = any(item.get("teacher") == "امامی" for item in cart)

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "محل ارسال را انتخاب کنید:",
            reply_markup=delivery_location_keyboard("امامی" if has_emami else None)
        )
        return CHOOSING_DELIVERY_LOCATION

    checkout = _get_user_dict(context, "checkout")
    if checkout is None:
        return await _conversation_expired(update, context, CHOOSING_DELIVERY)

    checkout["address"] = text
    checkout["_phone_back"] = "address"

    await update.message.reply_text(
        "☎️ لطفاً شماره تماس خودتون رو ارسال کنید:",
        reply_markup=restart_keyboard()
    )

    return WAITING_PHONE


PHONE_RE = re.compile(r"^[\d۰-۹+\s-]{8,15}$")


async def receive_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    text = update.message.text
    checkout = _get_user_dict(context, "checkout")
    if checkout is None:
        return await _conversation_expired(update, context, CHOOSING_DELIVERY)

    if text == BACK_BUTTON:
        origin = checkout.get("_phone_back")
        cart = _get_cart(context)
        has_emami = any(item.get("teacher") == "امامی" for item in cart)

        if origin == "address":
            await update.message.reply_text(
                "لطفاً آدرس کامل خود را دوباره ارسال کنید:",
                reply_markup=restart_keyboard()
            )
            return WAITING_ADDRESS

        if origin == "delivery_location":
            checkout["delivery"] = None
            checkout["delivery_fee"] = 0
            checkout["address"] = None
            _recompute_price(checkout)
            await update.message.reply_text(
                "محل ارسال را انتخاب کنید:",
                reply_markup=delivery_location_keyboard("امامی" if has_emami else None)
            )
            return CHOOSING_DELIVERY_LOCATION

        checkout["delivery"] = None
        checkout["delivery_fee"] = 0
        _recompute_price(checkout)
        await update.message.reply_text(
            "روش دریافت سفارش را انتخاب کنید:",
            reply_markup=delivery_keyboard()
        )
        return CHOOSING_DELIVERY

    phone = text.strip()

    if not PHONE_RE.match(phone):
        await update.message.reply_text(
            "شماره تماس معتبر نیست، لطفاً دوباره ارسال کنید (مثال: 09123456789)",
            reply_markup=restart_keyboard()
        )
        return WAITING_PHONE

    user = update.effective_user
    checkout["phone"] = phone

    update_user_phone(user.id, phone)

    await _send_payment_prompt(update.message, context, user_id=update.effective_user.id)
    return WAITING_RECEIPT


def _format_cart_summary(user_row, cart: list, checkout: dict) -> str:
    full_name = user_row[3] if user_row else "-"
    username = user_row[2] if user_row else None
    phone = checkout.get("phone", "-")

    lines = [
        "🧾 سفارش جدید",
        f"👤 نام: {full_name}",
        f"🔗 یوزرنیم: @{username}" if username else "🔗 یوزرنیم: ندارد",
        f"☎️ تلفن: {phone}",
        "",
        "📦 آیتم‌های سفارش:",
    ]

    lines.extend(_item_line(item) for item in cart)

    lines.append("")

    if checkout.get("discount_amount"):
        lines.append(f"🧾 جمع قبل از تخفیف: {format_price(checkout.get('base_price'))}")
        lines.append(f"🎟️ تخفیف ({checkout.get('discount_code')}): -{format_price(checkout.get('discount_amount'))}")

    lines.append(f"💰 جمع کل: {format_price(checkout.get('price'))}")
    lines.append(f"🚚 تحویل: {checkout.get('delivery')}")

    delivery_fee = checkout.get("delivery_fee")
    if delivery_fee is not None:
        if delivery_fee == 0:
            lines.append("🚚 هزینه ارسال: هزینه ارسال با خود شماست")
        else:
            lines.append(f"🚚 هزینه ارسال: {format_price(delivery_fee)}")

    if checkout.get("address"):
        lines.append(f"📍 آدرس: {checkout.get('address')}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# ارسال رسید پرداخت به ادمین
#
# نکته‌ی مهم: «ارسال رسید به ادمین» فقط یعنی فایل به گروه رسیده. این کار به‌هیچ‌وجه
# به معنی «تأیید پرداخت» نیست؛ تأیید فقط پس از اقدام صریح ادمین با دکمه
# داخل گروه یا دستور جایگزینِ ریپلای انجام می‌شود (confirm_payment). پس تا وقتی send_photo موفق نشده، نه پرداختی
# تأییدشده حساب می‌شود و نه کاربر جواب «پرداخت تأیید شد» می‌گیرد.
# ---------------------------------------------------------------------------

RECEIPT_SEND_ATTEMPTS = 3
RECEIPT_SEND_BACKOFF = (2, 5)

RECEIPT_SENT_TO_USER = (
    "✅ رسید شما دریافت شد و برای بررسی ادمین ارسال شد.\n"
    "پرداخت پس از تأیید ادمین نهایی می‌شود."
)

RECEIPT_FAILED_TO_USER = (
    "❌ ارسال رسید ناموفق بود؛ هنوز پرداخت شما تأیید نشده است.\n"
    "لطفاً دوباره رسید را ارسال کنید."
)


def _is_retryable_send_error(exc: BaseException) -> bool:
    """
    فقط خطاهای موقتی شبکه/تلگرام دوباره تلاش می‌شوند.

    توجه: در PTB کلاس BadRequest زیرمجموعه‌ی NetworkError است، پس باید صریحاً
    کنار گذاشته شود؛ وگرنه خطاهای permanent مثل file_id نامعتبر هم بی‌جهت
    سه بار تکرار می‌شدند.
    """
    if isinstance(exc, RetryAfter):
        return True
    if isinstance(exc, BadRequest):
        return False
    if isinstance(exc, (NetworkError, httpx.TransportError)):
        return True
    return isinstance(exc, (asyncio.TimeoutError, TimeoutError))


async def _send_photo_with_retry(bot, chat_id, photo, caption):
    """
    ارسال فایل به ادمین با چند تلاش مجدد در صورت قطعی لحظه‌ای شبکه.
    اگر همه‌ی تلاش‌ها شکست بخورد، آخرین خطا را raise می‌کند.
    """
    for attempt in range(1, RECEIPT_SEND_ATTEMPTS + 1):
        try:
            return await bot.send_photo(chat_id=chat_id, photo=photo, caption=caption)
        except Exception as exc:
            if not _is_retryable_send_error(exc) or attempt == RECEIPT_SEND_ATTEMPTS:
                logger.warning(
                    "ارسال رسید به ادمین ناموفق بود (تلاش %s از %s): %s: %s",
                    attempt, RECEIPT_SEND_ATTEMPTS, type(exc).__name__, exc,
                )
                raise

            delay = RECEIPT_SEND_BACKOFF[min(attempt, len(RECEIPT_SEND_BACKOFF)) - 1]
            logger.warning(
                "خطای شبکه در ارسال رسید (تلاش %s از %s): %s: %s — %s ثانیه بعد دوباره تلاش می‌کنیم",
                attempt, RECEIPT_SEND_ATTEMPTS, type(exc).__name__, exc, delay,
            )
            await asyncio.sleep(delay)


FILE_SEND_FAILED_MESSAGE = (
    "❌ ارسال این فایل برای شما ممکن نشد.\n"
    "ممکن است فایل در تلگرام منقضی شده باشد؛ لطفاً دوباره تلاش کنید یا از "
    "گزینه‌ی «فقط دفترچه سؤال» استفاده کنید."
)

FILE_DOWNLOAD_FAILED_MESSAGE = (
    "❌ دریافت این فایل ممکن نشد؛ احتمالاً اتصال اینترنت قطع شده یا فایل در "
    "تلگرام معتبر نیست.\nلطفاً فایل را دوباره ارسال کنید."
)


async def _safe_send_document(bot, chat_id, document=None, filename=None,
                              caption=None, file_obj=None, reply_markup=None) -> bool:
    """
    ارسال سند با تحمل خطا.

    خطاهای تلگرام (BadRequest مثل file reference expired یا NetworkError) و
    خطاهای فایلِ بسته/پاک‌شده به‌جای crash کردن هندلر، فقط لاگ و False برمی‌گردانند.
    """
    try:
        await bot.send_document(
            chat_id=chat_id,
            document=file_obj if file_obj is not None else document,
            filename=filename,
            caption=caption,
            reply_markup=reply_markup,
        )
        return True
    except Exception as exc:
        logger.warning(
            "ارسال سند ناموفق بود (chat=%s): %s: %s", chat_id, type(exc).__name__, exc
        )
        return False


async def _safe_download(bot, file_id, local_path) -> bool:
    """
    دانلود فایل از تلگرام با تحمل خطا.

    هر خطای تلگرام/شبکه به‌جای crash کردن، لاگ و False برمی‌گرداند تا هندلر
    بتواند پیام مناسب فارسی به کاربر بدهد.
    """
    try:
        tg_file = await bot.get_file(file_id)
        await tg_file.download_to_drive(local_path)
        return True
    except Exception as exc:
        logger.warning(
            "دانلود فایل ناموفق بود (%s): %s: %s", file_id, type(exc).__name__, exc
        )
        return False


async def _conversation_expired(update: Update, context: ContextTypes.DEFAULT_TYPE,
                                fallback_state):
    """
    وقتی داده‌ی لازم در user_data نیست (گفتگوی ناقص، منقضی‌شده یا پاک‌شده)،
    به کاربر پیام روشن می‌دهد و state پیشنهادی را برمی‌گرداند.

    این تابع جای KeyError را می‌گیرد و هیچ جزئیات فنی نشان نمی‌دهد.
    """
    message = getattr(update, "effective_message", None)
    if message is not None:
        try:
            await message.reply_text(
                "🔄 این مرحله از سفارش دیگه معتبر نیست و از دست رفته است.\n"
                f"برای شروع دوباره، دکمهٔ «{RESTART_BUTTON}» را بزنید یا پیام "
                "/start را بفرستید.",
                reply_markup=main_keyboard(),
            )
        except Exception as exc:
            logger.error(
                "ارسال پیام «گفتگوی منقضی» ناموفق بود: %s: %s", type(exc).__name__, exc
            )
    return fallback_state


def _get_user_dict(context: ContextTypes.DEFAULT_TYPE, key: str):
    """
    خواندن امن یک دیکشنری از user_data.

    به‌جای user_data[key] که KeyError می‌دهد، اگر کلید نبود یا نوعش دیکشنری
    نبود، None برمی‌گرداند تا هندلر با _conversation_expired مسیر امن را برود.
    """
    value = context.user_data.get(key)
    return value if isinstance(value, dict) else None


def _get_cart(context: ContextTypes.DEFAULT_TYPE) -> list:
    """خواندن امن سبد خرید؛ همیشه یک لیست از دیکشنری‌ها برمی‌گرداند."""
    value = context.user_data.get("cart")
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _ensure_admin_exam(context: ContextTypes.DEFAULT_TYPE) -> dict:
    """
    خودترمیمی گفتگوی ثبت آزمون.

    اگر admin_exam وجود نداشته باشد (مثلاً حافظه‌ی دائمی پاک شده یا گفتگو از
    جای دیگری باز شده)، یک دیکشنری تازه می‌سازد تا ادمین بتواند ادامه دهد،
    به‌جای اینکه با KeyError یا پیام «شروع دوباره» روبه‌رو شود.
    """
    data = _get_user_dict(context, "admin_exam")
    if data is None:
        data = {}
        context.user_data["admin_exam"] = data
    return data


async def _safe_reply_text(update, text, reply_markup=None):
    """
    ارسال پیام به کاربر، با چند تلاش مجدد در صورت قطعی شبکه.

    اگر این پیام هم به هر دلیلی ارسال نشد، خطا را لاگ می‌کند و False برمی‌گرداند
    تا گفتگو crash نکند. داده‌های لازم برای retry دست‌نخورده می‌ماند.
    """
    for attempt in range(1, RECEIPT_SEND_ATTEMPTS + 1):
        try:
            await update.message.reply_text(text, reply_markup=reply_markup)
            return True
        except Exception as exc:
            if not _is_retryable_send_error(exc) or attempt == RECEIPT_SEND_ATTEMPTS:
                logger.error(
                    "ارسال پیام به کاربر ناموفق بود (تلاش %s از %s): %s: %s",
                    attempt, RECEIPT_SEND_ATTEMPTS, type(exc).__name__, exc,
                )
                return False

            delay = RECEIPT_SEND_BACKOFF[min(attempt, len(RECEIPT_SEND_BACKOFF)) - 1]
            logger.warning(
                "ارسال پیام به کاربر به‌خاطر شبکه ناموفق بود (تلاش %s از %s): %s — %s ثانیه بعد دوباره تلاش می‌کنیم",
                attempt, RECEIPT_SEND_ATTEMPTS, type(exc).__name__, delay,
            )
            await asyncio.sleep(delay)


async def receive_receipt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    if getattr(update.message, "text", None) == BACK_BUTTON:
        # با خروج از مرحله‌ی انتظار فیش، تایمر پرداخت متوقف می‌شود.
        for key in ("payment_prompt_started_at", "payment_prompt_expires_at",
                    "payment_prompt_expired", "payment_prompt_notified",
                    "payment_prompt_expiry_tracked"):
            context.user_data.pop(key, None)
        context.user_data["draft_last_activity_at"] = datetime.now().timestamp()
        await update.message.reply_text(
            "☎️ لطفاً شماره تماس خودتون رو دوباره ارسال کنید:",
            reply_markup=restart_keyboard()
        )
        return WAITING_PHONE

    if _checkout_is_expired(context.user_data):
        context.user_data["payment_prompt_expired"] = True
        if not context.user_data.get("payment_prompt_notified"):
            context.user_data["payment_prompt_notified"] = True
            _record_checkout_cart_events(
                update.effective_user.id, context.user_data, "payment_prompt_expired",
                cycle=context.user_data.get("payment_prompt_cycle"),
            )
        await update.message.reply_text(
            "⏰ مهلت ارسال فیش این سفارش تمام شده است. برای ادامه، دکمهٔ زیر را بزنید.",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    "ادامه سفارش قبلی",
                    callback_data=f"{CHECKOUT_RESUME_CALLBACK}:{context.user_data.get('payment_prompt_cycle') or 1}",
                )
            ]]),
        )
        return WAITING_RECEIPT

    photo = update.message.photo

    if not photo:
        await update.message.reply_text(
            "لطفاً عکس فیش واریزی رو ارسال کنید (نه متن یا فایل).",
            reply_markup=restart_keyboard()
        )
        return WAITING_RECEIPT

    # در فاصله‌ی کوتاه پردازش عکس، جاب انقضا نباید هم‌زمان سبد را منقضی کند.
    context.user_data["receipt_processing_at"] = datetime.now().timestamp()
    user = update.effective_user
    cart = _get_cart(context)
    checkout = context.user_data.get("checkout")

    if not checkout:
        # داده‌ی لازم برای ثبت سفارش نیست (مثلاً گفتگو از قبل ری‌استارت شده)
        context.user_data.pop("receipt_processing_at", None)
        await _safe_reply_text(
            update,
            "اطلاعات سفارش در دسترس نیست. لطفاً دوباره از ابتدا سفارشتون رو ثبت کنید.",
            reply_markup=main_keyboard(),
        )
        return ConversationHandler.END

    from database import get_payment_by_order

    # شماره سفارش در تلاش‌های قبلی ساخته شده و ذخیره شده تا با هر بار ارسال دوباره‌ی
    # فیش، سفارش تکراری در دیتابیس ثبت نشود.
    order_id = context.user_data.get("receipt_order_id")

    if order_id is not None:
        # اگر قبلاً رسید همین سفارش با موفقیت ثبت شده، دوباره به گروه ارسال نمی‌کنیم
        # تا پیام تکراری و رکورد پرداخت دوم ساخته نشود.
        existing_payment = get_payment_by_order(order_id)
        if existing_payment:
            logger.info(
                "رسید سفارش %s قبلاً ثبت شده بود (پرداخت #%s)؛ ارسال دوباره به ادمین انجام نشد.",
                order_id, existing_payment[0],
            )
            await _safe_reply_text(update, f"{RECEIPT_SENT_TO_USER}\n📌 شماره سفارش شما: #{order_id}", main_keyboard())
            _clear_receipt_data(context)
            return ConversationHandler.END

    if order_id is None:
        order_id = save_order_with_items(
            user_id=user.id,
            items=cart,
            delivery=checkout.get("delivery"),
            address=checkout.get("address"),
            phone=checkout.get("phone"),
            price=checkout.get("price"),
            discount_code=checkout.get("discount_code"),
            discount_amount=checkout.get("discount_amount", 0),
        )
        context.user_data["receipt_order_id"] = order_id
        try:
            record_order_analytics(user.id, order_id, checkout.get("price"), cart)
        except Exception:
            logger.exception("ثبت آمار سفارش %s ناموفق بود", order_id)

    user_row = get_user(user.id)
    caption = _format_cart_summary(user_row, cart, checkout)
    caption += (
        f"\n\n📌 شماره سفارش: {order_id}\n"
        "برای بررسی پرداخت از دکمه‌های زیر استفاده کنید.\n"
        "پس از تأیید پرداخت، مراحل آماده‌سازی و تحویل جداگانه ثبت می‌شوند."
    )

    file_id = photo[-1].file_id

    try:
        sent = await _send_photo_with_retry(
            context.bot, GROUP_ID, file_id, caption
        )
    except Exception:
        # رسید به ادمین نرسیده ⇒ پرداخت تأیید نشده است. سبد و اطلاعات سفارش
        # دست‌نخورده می‌ماند تا کاربر بتواند دوباره فیش را بفرستد.
        context.user_data.pop("receipt_processing_at", None)
        await _safe_reply_text(update, RECEIPT_FAILED_TO_USER, restart_keyboard())
        return WAITING_RECEIPT

    # از این لحظه رسید رسیده‌ی گروه است؛ فقط حالا رکورد پرداخت ساخته می‌شود
    # (confirmed=0 ⇒ هنوز تأیید نشده).
    try:
        payment_id = save_payment(order_id, user.id, sent.message_id)
    except Exception as exc:
        logger.error("ثبت پرداخت سفارش %s ناموفق بود: %s: %s", order_id, type(exc).__name__, exc)
        context.user_data.pop("receipt_processing_at", None)
        await _safe_reply_text(
            update,
            "⚠️ رسید شما به ادمین رسید، اما ثبت آن در سامانه با مشکل مواجه شد.\n"
            "لطفاً به ادمین اطلاع دهید تا پیگیری شود." + _support_contact_suffix(),
            restart_keyboard(),
        )
        return WAITING_RECEIPT
    try:
        await sent.edit_reply_markup(reply_markup=_payment_action_keyboard(payment_id))
    except Exception as exc:
        logger.error("افزودن دکمه‌های بررسی به پیام پرداخت %s ناموفق بود: %s", payment_id, exc)

    # برگه‌های چاپی فقط در گروه مدیریت ارسال می‌شوند؛ خطای تولید/ارسال آن‌ها
    # نباید ثبت رسید یا سفارش را برگرداند.
    try:
        from order_documents import create_order_documents
        customer_name = user_row[3] if user_row and len(user_row) > 3 else (user.full_name or "")
        customer_phone = checkout.get("phone") or (
            user_row[4] if user_row and len(user_row) > 4 else ""
        )
        with tempfile.TemporaryDirectory() as output_dir:
            documents = create_order_documents(
                order_id=order_id,
                customer_name=customer_name,
                phone=customer_phone,
                items=cart,
                delivery=checkout.get("delivery") or "",
                address=checkout.get("address"),
                output_dir=output_dir,
            )
            for document_kind, document_path in documents.items():
                with open(document_path, "rb") as document_file:
                    await _safe_send_document(
                        context.bot,
                        chat_id=GROUP_ID,
                        filename=os.path.basename(document_path),
                        caption=(
                            f"🧾 {'برگه داخل بسته' if document_kind == 'packing_slip' else 'برچسب ارسال'} "
                            f"— سفارش #{order_id}"
                        ),
                        file_obj=document_file,
                    )
    except Exception:
        logger.exception("تولید یا ارسال برگه‌های چاپی سفارش %s ناموفق بود", order_id)

    context.user_data.pop("receipt_order_id", None)
    context.user_data.pop("receipt_processing_at", None)
    _record_checkout_cart_events(user.id, context.user_data, "receipt_submitted")

    for item in cart:
        if item.get("type") == "custom" and item.get("file_id"):
            await _safe_send_document(
                context.bot,
                chat_id=GROUP_ID,
                document=item["file_id"],
                caption=f"📎 فایل جزوه دلخواه ({item.get('file_name')}) — سفارش {order_id}",
            )
        elif item.get("type") == "collection":
            from database import get_special_pdf_collection_by_id
            collection = get_special_pdf_collection_by_id(item.get("collection_id"))
            if collection and collection.get("archive_channel_id") and collection.get("archive_message_id"):
                try:
                    await context.bot.forward_message(
                        chat_id=GROUP_ID,
                        from_chat_id=collection["archive_channel_id"],
                        message_id=collection["archive_message_id"],
                    )
                except Exception:
                    logger.exception(
                        "Forwarding archived collection %s to management group failed",
                        item.get("collection_id"),
                    )
            elif item.get("source_file_id") or item.get("file_id"):
                await _safe_send_document(
                    context.bot,
                    chat_id=GROUP_ID,
                    document=item.get("source_file_id") or item.get("file_id"),
                    caption=(
                        f"📚 فایل مجموعه ویژه: {item.get('title') or item.get('chapter')} "
                        f"— سفارش {order_id}"
                    ),
                )

    delivered = await _safe_reply_text(update, f"{RECEIPT_SENT_TO_USER}\n📌 شماره سفارش شما: #{order_id}", main_keyboard())
    if not delivered:
        # رسید دست ادمین است و در دیتابیس ثبت شده؛ فقط اطلاع‌رسانی به کاربر نرسید.
        # داده‌ها پاک می‌شوند تا شماره سفارش بعداً با سفارش جدید اشتباه نشود.
        logger.error(
            "رسید سفارش %s به ادمین رسید و ثبت شد، ولی پیام تأییدیه به کاربر ارسال نشد.",
            order_id,
        )

    _clear_receipt_data(context)

    return ConversationHandler.END


def _clear_receipt_data(context: ContextTypes.DEFAULT_TYPE):
    for key in (
        "order", "cart", "checkout", "receipt_order_id", "receipt_processing_at",
        "payment_prompt_started_at", "payment_prompt_expires_at",
        "payment_prompt_expired", "payment_prompt_notified",
        "payment_prompt_expiry_tracked", "payment_prompt_cycle",
        "draft_created_at", "draft_last_activity_at",
    ):
        context.user_data.pop(key, None)


async def cancel_incomplete_checkout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Confirm cancellation, then clear only the matching unpaid draft."""
    query = update.callback_query
    if query is None:
        return ConversationHandler.END

    try:
        action, cycle_text = (query.data or "").split(":", 1)
        requested_cycle = int(cycle_text)
    except (ValueError, TypeError):
        await query.answer("درخواست معتبر نیست.", show_alert=True)
        return ConversationHandler.END

    if action not in {"checkout_cancel", "checkout_cancel_confirm", "checkout_cancel_keep"}:
        await query.answer("درخواست معتبر نیست.", show_alert=True)
        return ConversationHandler.END

    if (
        query.message is None
        or query.message.chat.type != "private"
        or query.message.chat_id != query.from_user.id
    ):
        await query.answer("این دکمه فقط در گفتگوی خصوصی صاحب سفارش معتبر است.", show_alert=True)
        return ConversationHandler.END

    data = context.user_data
    current_cycle = int(data.get("payment_prompt_cycle") or 0)
    if (
        requested_cycle <= 0
        or requested_cycle != current_cycle
        or not data.get("payment_prompt_expired")
        or not data.get("payment_prompt_notified")
    ):
        await query.answer("این دکمه مربوط به سفارش قبلی است.", show_alert=True)
        try:
            await query.message.edit_reply_markup(reply_markup=None)
        except Exception:
            logger.debug("حذف دکمه لغو قدیمی ناموفق بود", exc_info=True)
        return ConversationHandler.END

    if data.get("receipt_order_id") is not None or data.get("receipt_processing_at"):
        await query.answer("این سفارش وارد مرحله ثبت رسید شده و از این دکمه قابل لغو نیست.", show_alert=True)
        return ConversationHandler.END

    if not isinstance(data.get("cart"), list) or not data.get("cart"):
        await query.answer("سبد سفارش قبلاً پاک شده است.", show_alert=True)
        try:
            await query.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        return ConversationHandler.END

    if action == "checkout_cancel":
        await query.answer()
        confirmation = InlineKeyboardMarkup([
            [InlineKeyboardButton("بله، سفارش لغو شود", callback_data=f"checkout_cancel_confirm:{requested_cycle}")],
            [InlineKeyboardButton("نه، سفارش باقی بماند", callback_data=f"checkout_cancel_keep:{requested_cycle}")],
        ])
        try:
            await query.message.edit_reply_markup(reply_markup=confirmation)
        except Exception:
            logger.exception("نمایش تأیید لغو سفارش ناموفق بود")
            await query.message.reply_text("برای لغو سفارش دوباره تلاش کنید.")
            return ConversationHandler.END
        await query.message.reply_text(
            "⚠️ آیا مطمئن هستید که می‌خواهید فقط پیش‌فاکتور پرداخت‌نشده را لغو کنید؟ "
            "سفارش‌ها و پرداخت‌های ثبت‌شده قبلی شما دست‌نخورده می‌مانند."
        )
        return ConversationHandler.END

    if action == "checkout_cancel_keep":
        await query.answer("سفارش شما حفظ شد.")
        try:
            await query.message.edit_reply_markup(reply_markup=None)
        except Exception:
            logger.debug("حذف دکمه‌های تأیید لغو ناموفق بود", exc_info=True)
        return ConversationHandler.END

    await query.answer("سفارش پرداخت‌نشده لغو شد.")
    _clear_receipt_data(context)
    try:
        await query.message.edit_reply_markup(reply_markup=None)
    except Exception:
        logger.debug("حذف دکمه‌های یادآوری پس از لغو ناموفق بود", exc_info=True)

    await query.message.reply_text(
        "✅ سفارش پرداخت‌نشدهٔ قبلی لغو شد. سفارش‌ها و پرداخت‌های ثبت‌شدهٔ قبلی شما تغییری نکردند.",
        reply_markup=main_keyboard(),
    )
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("order", None)
    context.user_data.pop("cart", None)
    context.user_data.pop("checkout", None)
    context.user_data.pop("resubmit_order_id", None)
    context.user_data.pop("resubmit_payment_id", None)
    for key in (
        "receipt_processing_at", "payment_prompt_started_at", "payment_prompt_expires_at",
        "payment_prompt_expired", "payment_prompt_notified",
        "payment_prompt_expiry_tracked", "payment_prompt_cycle",
        "draft_created_at", "draft_last_activity_at",
    ):
        context.user_data.pop(key, None)
    await update.message.reply_text(
        "سفارش لغو شد.",
        reply_markup=main_keyboard()
    )
    return ConversationHandler.END


# ---------------------------------------------------------------------------
# مدیریت پرداخت و تحویل سفارش توسط ادمین
# ---------------------------------------------------------------------------

PAYMENT_REJECTION_REASONS = {
    "unreadable": "فیش ناخوانا",
    "invalid": "فیش نامعتبر",
    "amount_less": "مبلغ کمتر",
    "amount_more": "مبلغ بیشتر",
}


def _payment_rejection_customer_message(reason_key: str, order_id: int) -> str:
    """پیام محترمانه و متناسب با علت رد رسید برای مشتری."""
    explanations = {
        "unreadable": (
            "تصویر رسید واضح نیست یا بخشی از اطلاعات آن خوانا نیست. "
            "لطفاً تصویر روشن‌تر و کامل‌تری از رسید ارسال کنید."
        ),
        "amount_less": (
            "مبلغ درج‌شده در رسید با مبلغ سفارش مطابقت ندارد و کمتر است. "
            "لطفاً مبلغ را بررسی کنید؛ اگر پرداخت را در چند مرحله انجام داده‌اید، "
            "پیش از ارسال رسید جدید با پشتیبانی هماهنگ کنید."
        ),
        "invalid": (
            "این رسید برای تأیید پرداخت این سفارش قابل استفاده نیست. "
            "لطفاً رسید مربوط به همین سفارش را بررسی و تصویر صحیح را ارسال کنید. "
            "اگر فکر می‌کنید پرداخت را درست انجام داده‌اید، با پشتیبانی هماهنگ کنید."
        ),
        "amount_more": (
            "مبلغ درج‌شده در رسید از مبلغ سفارش بیشتر است. "
            "لطفاً پیش از ارسال رسید جدید، مبلغ را با پشتیبانی هماهنگ کنید."
        ),
    }
    explanation = explanations.get(reason_key, "لطفاً اطلاعات پرداخت را بررسی و با پشتیبانی هماهنگ کنید.")
    return (
        f"درخواست تأیید پرداخت سفارش شماره #{order_id} بررسی شد، "
        "اما متأسفانه رسید ارسالی قابل تأیید نبود.\n\n"
        f"{explanation}\n\n"
        "برای ارسال رسید اصلاح‌شده، از دکمهٔ «ارسال مجدد فیش» استفاده کنید. "
        "اگر در این مورد سؤالی دارید، پشتیبانی چاپ آلما در خدمت شماست."
        + _support_contact_suffix()
    )


def _payment_action_keyboard(payment_id: int):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ تأیید پرداخت", callback_data=f"pay:confirm:{payment_id}")],
        [InlineKeyboardButton("❌ عدم تأیید پرداخت", callback_data=f"pay:reject:{payment_id}")],
    ])


def _payment_rejection_keyboard(payment_id: int):
    keys = list(PAYMENT_REJECTION_REASONS.items())
    rows = []
    for index in range(0, len(keys), 2):
        rows.append([
            InlineKeyboardButton(label, callback_data=f"pay:reason:{payment_id}:{key}")
            for key, label in keys[index:index + 2]
        ])
    return InlineKeyboardMarkup(rows)


def _first_order_id(order_id_value):
    try:
        return int(str(order_id_value).split(",", 1)[0])
    except (TypeError, ValueError):
        return None


def _payment_fulfillment_keyboard(payment_id: int, delivery: str, ready: bool = False):
    """دکمه‌های مرحله‌ی بعد، متناسب با روش دریافت سفارش."""
    if delivery == "تحویل حضوری":
        if ready:
            button = InlineKeyboardButton(
                "✅ تحویل حضوری انجام شد",
                callback_data=f"fulfill:handover:{payment_id}",
            )
        else:
            button = InlineKeyboardButton(
                "📦 آماده تحویل",
                callback_data=f"fulfill:ready:{payment_id}",
            )
    elif delivery in {"ارسال به آموزشگاه پگاه و پویا", "ارسال به آدرس شخصی"}:
        button = InlineKeyboardButton(
            "🚚 ارسال شد",
            callback_data=f"fulfill:ship:{payment_id}",
        )
    else:
        return None
    return InlineKeyboardMarkup([[button]])


async def _notify_customer(context, chat_id, text, reply_markup=None):
    try:
        await context.bot.send_message(
            chat_id=chat_id, text=text, reply_markup=reply_markup
        )
        return True
    except Exception as exc:
        logger.warning("ارسال پیام مشتری ناموفق بود: %s", exc)
        return False


async def handle_payment_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دکمه‌های تأیید/رد فیش؛ فقط ادمین و فقط در گروه ثبت‌شده مجاز است."""
    query = update.callback_query
    if query is None:
        return
    if not await _require_admin(update):
        await query.answer("دسترسی مجاز نیست.", show_alert=True)
        return
    if not query.message or query.message.chat_id != GROUP_ID:
        await query.answer("این عملیات فقط در گروه مدیریت مجاز است.", show_alert=True)
        return

    parts = (query.data or "").split(":")
    if len(parts) < 3 or parts[0] != "pay":
        await query.answer()
        return

    from database import get_payment_by_id, confirm_payment, reject_payment, get_order_by_id
    try:
        payment_id = int(parts[2])
    except ValueError:
        await query.answer("شناسه پرداخت معتبر نیست.", show_alert=True)
        return

    payment = get_payment_by_id(payment_id)
    if not payment:
        await query.answer("پرداخت پیدا نشد.", show_alert=True)
        return
    if query.message.message_id != payment["group_message_id"]:
        await query.answer("این دکمه به پیام رسید مربوط نیست.", show_alert=True)
        return

    # Callback را پیش از عملیات دیتابیس/شبکه تأیید می‌کنیم تا منقضی نشود.
    await query.answer()

    action = parts[1]
    order_id = _first_order_id(payment.get("order_id"))
    order = (
        get_order_by_id(order_id)
        if action == "confirm" and order_id is not None
        else None
    )

    if action == "confirm":
        changed = confirm_payment(payment_id)
        if not changed:
            await query.message.reply_text("این پرداخت قبلاً بررسی شده یا رد شده است.")
            return
        try:
            if order_id is not None:
                record_order_payment_analytics(order_id)
        except Exception:
            logger.exception("ثبت آمار پرداخت تأییدشده سفارش %s ناموفق بود", order_id)

        notified = await _notify_customer(
            context,
            payment["user_chat_id"],
            f"✅ پرداخت سفارش شماره #{order_id} تأیید شد.\nممنون از خریدتون 🌸",
        )
        delivery = order.get("delivery") if order else None
        next_keyboard = _payment_fulfillment_keyboard(payment_id, delivery)
        try:
            await query.edit_message_reply_markup(reply_markup=next_keyboard)
        except Exception as exc:
            logger.warning("به‌روزرسانی دکمه‌های سفارش %s ناموفق بود: %s", order_id, exc)

        result = "پرداخت تأیید شد."
        result += " پیام تأیید برای مشتری ارسال شد." if notified else " ⚠️ ارسال پیام تأیید برای مشتری ناموفق بود."
        if next_keyboard is None:
            result += " روش تحویل سفارش شناسایی نشد؛ مرحله‌ی تحویل به‌صورت دکمه‌ای نمایش داده نشد."
        await query.message.reply_text(result)
        return

    if action == "reject":
        if payment.get("confirmed") or payment.get("rejected"):
            await query.message.reply_text("این پرداخت قبلاً بررسی شده است.")
            return
        try:
            await query.edit_message_reply_markup(reply_markup=_payment_rejection_keyboard(payment_id))
        except Exception as exc:
            logger.error("نمایش علت‌های رد پرداخت %s ناموفق بود: %s", payment_id, exc)
            await query.message.reply_text("نمایش علت‌ها ناموفق بود.")
            return
        return

    if action == "reason" and len(parts) == 4:
        reason_key = parts[3]
        reason_label = PAYMENT_REJECTION_REASONS.get(reason_key)
        if not reason_label:
            await query.message.reply_text("علت انتخاب‌شده معتبر نیست.")
            return
        changed = reject_payment(payment_id, reason_label)
        if not changed:
            await query.message.reply_text("این پرداخت قبلاً بررسی شده است.")
            return

        customer_text = _payment_rejection_customer_message(reason_key, order_id)
        markup = None
        if order_id is not None:
            markup = InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    "🔁 ارسال مجدد فیش",
                    callback_data=f"resubmit:{order_id}:{payment_id}",
                )
            ]])
        notified = await _notify_customer(
            context, payment["user_chat_id"], customer_text, reply_markup=markup
        )
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except Exception as exc:
            logger.warning("حذف دکمه‌های فیش ردشده ناموفق بود: %s", exc)

        result = f"فیش سفارش #{order_id} رد شد؛ علت: {reason_label}."
        result += " پیام مشتری ارسال شد." if notified else " ⚠️ ارسال پیام به مشتری ناموفق بود."
        await query.message.reply_text(result)
        return

    await query.message.reply_text("عملیات ناشناخته است.")


async def handle_fulfillment_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """دکمه‌های مراحل تحویل پس از تأیید پرداخت."""
    query = update.callback_query
    if query is None:
        return
    if not await _require_admin(update):
        await query.answer("دسترسی مجاز نیست.", show_alert=True)
        return
    if not query.message or query.message.chat_id != GROUP_ID:
        await query.answer("این عملیات فقط در گروه مدیریت مجاز است.", show_alert=True)
        return

    parts = (query.data or "").split(":")
    if len(parts) != 3 or parts[0] != "fulfill":
        await query.answer()
        return
    action = parts[1]
    try:
        payment_id = int(parts[2])
    except ValueError:
        await query.answer("شناسه پرداخت معتبر نیست.", show_alert=True)
        return

    from database import (
        get_payment_by_id,
        get_order_by_id,
        mark_order_ready_for_pickup,
        mark_order_handed_over,
        mark_order_shipped,
    )
    payment = get_payment_by_id(payment_id)
    if not payment or query.message.message_id != payment.get("group_message_id"):
        await query.answer("پرداخت یا پیام مربوط به آن پیدا نشد.", show_alert=True)
        return
    if not payment.get("confirmed") or payment.get("rejected"):
        await query.answer("ابتدا باید پرداخت تأیید شده باشد.", show_alert=True)
        return

    order_id = _first_order_id(payment.get("order_id"))
    order = get_order_by_id(order_id) if order_id is not None else None
    if not order:
        await query.answer("اطلاعات سفارش پیدا نشد.", show_alert=True)
        return

    if action == "ready":
        changed = mark_order_ready_for_pickup(payment_id)
        if not changed:
            await query.answer("این مرحله برای این سفارش مجاز نیست یا قبلاً ثبت شده است.", show_alert=True)
            return
        notified = await _notify_customer(
            context,
            payment["user_chat_id"],
            f"📦 سفارش شماره #{order_id} آماده تحویل حضوری است. برای دریافت سفارش می‌توانید مراجعه کنید. 🌸",
        )
        next_keyboard = _payment_fulfillment_keyboard(payment_id, order.get("delivery"), ready=True)
        try:
            await query.edit_message_reply_markup(reply_markup=next_keyboard)
        except Exception as exc:
            logger.warning("به‌روزرسانی دکمه تحویل سفارش %s ناموفق بود: %s", order_id, exc)
        result = f"سفارش #{order_id} آماده تحویل ثبت شد."
        result += " پیام مشتری ارسال شد." if notified else " ⚠️ پیام مشتری ارسال نشد."
        await query.message.reply_text(result)
        await query.answer("آماده تحویل ثبت شد.")
        return

    if action == "handover":
        changed = mark_order_handed_over(payment_id)
        if not changed:
            await query.answer("ابتدا باید سفارش آماده تحویل شده باشد.", show_alert=True)
            return
        notified = await _notify_customer(
            context,
            payment["user_chat_id"],
            f"✅ سفارش شماره #{order_id} به‌صورت حضوری تحویل داده شد. ممنون از خریدتون 🌸",
        )
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except Exception as exc:
            logger.warning("حذف دکمه تحویل سفارش %s ناموفق بود: %s", order_id, exc)
        result = f"تحویل حضوری سفارش #{order_id} ثبت شد."
        result += " پیام مشتری ارسال شد." if notified else " ⚠️ پیام مشتری ارسال نشد."
        await query.message.reply_text(result)
        await query.answer("تحویل حضوری ثبت شد.")
        return

    if action == "ship":
        changed = mark_order_shipped(payment_id)
        if not changed:
            await query.answer("این مرحله برای این سفارش مجاز نیست یا قبلاً ثبت شده است.", show_alert=True)
            return
        notified = await _notify_customer(
            context,
            payment["user_chat_id"],
            f"🚚 سفارش شماره #{order_id} ارسال شد! به‌زودی به دستتان می‌رسد. ممنون از خریدتون 🌸",
        )
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except Exception as exc:
            logger.warning("حذف دکمه ارسال سفارش %s ناموفق بود: %s", order_id, exc)
        result = f"ارسال سفارش #{order_id} ثبت شد."
        result += " پیام مشتری ارسال شد." if notified else " ⚠️ پیام مشتری ارسال نشد."
        await query.message.reply_text(result)
        await query.answer("ارسال سفارش ثبت شد.")
        return

    await query.answer("عملیات ناشناخته است.", show_alert=True)


# متن‌های ریپلای‌شونده در گروه برای مراحل تحویل. تأیید پرداخت نیز به‌عنوان
# راه جایگزین دکمه، برای سازگاری با روال فعلی باقی می‌ماند.
GROUP_CONFIRM_COMMANDS = (
    "تایید", "تایید پرداخت", "تأیید", "تأیید پرداخت", "آماده تحویل", "تحویل حضوری انجام شد", "ارسال شد"
)


async def handle_group_confirmation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    if not message or not message.reply_to_message:
        return
    if not await _require_admin(update):
        return

    text = (message.text or "").strip()
    if text not in GROUP_CONFIRM_COMMANDS:
        return

    from database import (
        get_payment_by_group_message, confirm_payment, mark_order_ready_for_pickup,
        mark_order_handed_over, mark_order_shipped,
    )
    payment = get_payment_by_group_message(message.reply_to_message.message_id)
    if not payment:
        return

    payment_id = payment["id"]
    user_chat_id = payment["user_chat_id"]
    confirmed = payment["confirmed"]
    rejected = payment["rejected"] if "rejected" in payment.keys() else 0

    if text in ("تایید", "تایید پرداخت", "تأیید", "تأیید پرداخت"):
        if rejected:
            await message.reply_text("این فیش رد شده است؛ فیش جایگزین باید بررسی شود.")
            return
        if not confirm_payment(payment_id):
            await message.reply_text("این پرداخت قبلاً تأیید شده یا دیگر قابل تأیید نیست.")
            return
        try:
            order_id = _first_order_id(payment.get("order_id"))
            if order_id is not None:
                record_order_payment_analytics(order_id)
        except Exception:
            logger.exception("ثبت آمار پرداخت تأییدشده ناموفق بود")
        try:
            await context.bot.send_message(
                chat_id=user_chat_id,
                text="✅ پرداخت شما تأیید شد.\nممنون از خریدتون 🌸",
            )
        except Exception:
            pass
        await message.reply_text("پرداخت تأیید شد؛ هنوز هیچ مرحله‌ای از تحویل ثبت نشده است. ✅")
        return

    if not confirmed or rejected:
        await message.reply_text("⚠️ ابتدا باید فیش همین سفارش تأیید شده باشد.")
        return

    if text == "آماده تحویل":
        changed = mark_order_ready_for_pickup(payment_id)
        if not changed:
            await message.reply_text("این مرحله فقط برای سفارش تحویل حضوری و قبل از ثبت تحویل نهایی مجاز است.")
            return
        await context.bot.send_message(
            chat_id=user_chat_id,
            text="📦 سفارش شما آماده تحویل حضوری است. برای دریافت سفارش می‌توانید مراجعه کنید. 🌸",
        )
        await message.reply_text("وضعیت سفارش به «آماده تحویل» تغییر کرد. ✅")
        return

    if text == "تحویل حضوری انجام شد":
        changed = mark_order_handed_over(payment_id)
        if not changed:
            await message.reply_text("ابتدا سفارش باید «آماده تحویل» شده باشد و روش تحویل آن حضوری باشد.")
            return
        await context.bot.send_message(
            chat_id=user_chat_id,
            text="✅ سفارش شما به‌صورت حضوری تحویل داده شد. ممنون از خریدتون 🌸",
        )
        await message.reply_text("تحویل حضوری ثبت شد. ✅")
        return

    if text == "ارسال شد":
        changed = mark_order_shipped(payment_id)
        if not changed:
            await message.reply_text("این مرحله فقط برای سفارش ارسال‌شدنی و پس از تأیید پرداخت مجاز است.")
            return
        await context.bot.send_message(
            chat_id=user_chat_id,
            text="📦 سفارش شما ارسال شد! به‌زودی بهتون می‌رسه، ممنون از خریدتون 🌸",
        )
        await message.reply_text("ارسال سفارش ثبت شد. 📦")
        return


async def start_resubmission(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query is None:
        return ConversationHandler.END
    parts = (query.data or "").split(":")
    if len(parts) != 3:
        await query.answer("درخواست معتبر نیست.", show_alert=True)
        return ConversationHandler.END
    try:
        order_id, rejected_payment_id = int(parts[1]), int(parts[2])
    except ValueError:
        await query.answer("درخواست معتبر نیست.", show_alert=True)
        return ConversationHandler.END

    from database import get_payment_by_id, get_payment_by_order, get_order_by_id
    rejected_payment = get_payment_by_id(rejected_payment_id)
    latest_payment = get_payment_by_order(order_id)
    order = get_order_by_id(order_id)
    if (not order or not rejected_payment or not latest_payment
            or query.from_user.id != rejected_payment["user_chat_id"]
            or _first_order_id(rejected_payment["order_id"]) != order_id
            or not rejected_payment.get("rejected")
            or latest_payment["id"] != rejected_payment_id):
        await query.answer("این درخواست منقضی شده یا متعلق به شما نیست.", show_alert=True)
        return ConversationHandler.END

    context.user_data["resubmit_order_id"] = order_id
    context.user_data["resubmit_payment_id"] = rejected_payment_id
    await query.answer()
    await query.message.reply_text(
        f"لطفاً عکس فیش جایگزین برای سفارش شماره #{order_id} را ارسال کنید.\nاین فیش به همان سفارش قبلی وصل می‌شود و سفارش جدیدی ساخته نمی‌شود."
    )
    return WAITING_RESUBMITTED_RECEIPT


async def receive_resubmitted_receipt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    if not message or not message.photo:
        if message:
            await message.reply_text("لطفاً عکس فیش جدید را به‌صورت تصویر ارسال کنید.")
        return WAITING_RESUBMITTED_RECEIPT

    order_id = context.user_data.get("resubmit_order_id")
    rejected_payment_id = context.user_data.get("resubmit_payment_id")
    user = update.effective_user
    from database import (
        get_payment_by_id, get_payment_by_order, get_order_by_id, get_user,
        get_order_items, save_payment,
    )
    rejected_payment = get_payment_by_id(rejected_payment_id) if rejected_payment_id else None
    latest_payment = get_payment_by_order(order_id) if order_id else None
    order = get_order_by_id(order_id) if order_id else None
    if (not order or not rejected_payment or not latest_payment
            or user.id != rejected_payment["user_chat_id"]
            or not rejected_payment.get("rejected")
            or latest_payment["id"] != rejected_payment_id):
        await message.reply_text("اطلاعات این درخواست در دسترس نیست. لطفاً با پشتیبانی تماس بگیرید." + _support_contact_suffix(), reply_markup=main_keyboard())
        context.user_data.pop("resubmit_order_id", None)
        context.user_data.pop("resubmit_payment_id", None)
        return ConversationHandler.END

    user_row = get_user(user.id)
    full_name = user_row[3] if user_row else "-"
    username = user_row[2] if user_row and user_row[2] else "ندارد"
    items = get_order_items(order_id)
    lines = [
        "🧾 فیش جایگزین",
        f"👤 نام: {full_name}",
        f"🔗 یوزرنیم: @{username}" if username != "ندارد" else "🔗 یوزرنیم: ندارد",
        f"☎️ تلفن: {order.get('phone') or '-'}",
        f"📌 شماره سفارش: {order_id}",
        f"💰 مبلغ سفارش: {format_price(order.get('price'))}",
        f"🚚 تحویل: {order.get('delivery') or '-'}",
    ]
    if order.get("address"):
        lines.append(f"📍 آدرس: {order['address']}")
    if items:
        lines.append("\n📦 آیتم‌های سفارش:")
        for item in items:
            lines.append(
                f"• {item[2] or '-'} — {item[3] or '-'} — {item[4] or '-'}"
                f" — {item[5] or 'نوع چاپ ثبت نشده'}"
            )
    lines.append("\n🔁 این فیش مربوط به همان سفارش قبلی است؛ سفارش جدید نسازید.")
    caption = "\n".join(lines)

    try:
        sent = await _send_photo_with_retry(context.bot, GROUP_ID, message.photo[-1].file_id, caption)
    except Exception:
        await message.reply_text(RECEIPT_FAILED_TO_USER)
        return WAITING_RESUBMITTED_RECEIPT

    try:
        new_payment_id = save_payment(order_id, user.id, sent.message_id)
    except Exception as exc:
        logger.error("ثبت فیش جایگزین سفارش %s ناموفق بود: %s: %s", order_id, type(exc).__name__, exc)
        await message.reply_text("فیش به گروه رسید، اما ثبت آن با مشکل مواجه شد. لطفاً به ادمین اطلاع دهید." + _support_contact_suffix())
        return WAITING_RESUBMITTED_RECEIPT
    try:
        await sent.edit_reply_markup(reply_markup=_payment_action_keyboard(new_payment_id))
    except Exception as exc:
        logger.error("افزودن دکمه‌های بررسی به فیش جایگزین %s ناموفق بود: %s", new_payment_id, exc)

    await message.reply_text(
        "✅ فیش جایگزین دریافت و برای بررسی ارسال شد. این فیش به همان سفارش قبلی متصل است.",
        reply_markup=main_keyboard(),
    )
    context.user_data.pop("resubmit_order_id", None)
    context.user_data.pop("resubmit_payment_id", None)
    return ConversationHandler.END


# ---------------------------------------------------------------------------
# گزارش سفارش‌های یک روز، به‌صورت فایل اکسل (فقط داخل گروه) — /orders [YYYY-MM-DD]
# ---------------------------------------------------------------------------

async def cmd_orders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return

    args = context.args

    if args:
        date_str = args[0].strip()
        if date_str in ("امروز", "today"):
            date_str = datetime.now().strftime("%Y-%m-%d")
    else:
        date_str = datetime.now().strftime("%Y-%m-%d")

    try:
        datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        await update.message.reply_text(
            "❌ فرمت تاریخ درست نیست.\n"
            "استفاده صحیح: /orders 2026-07-26 (میلادی)، یا فقط /orders برای امروز."
        )
        return

    from export_excel import build_orders_excel

    with tempfile.TemporaryDirectory() as tmp_dir:
        path = os.path.join(tmp_dir, f"orders_{date_str}.xlsx")
        count = build_orders_excel(path, date_str=date_str)

        if count == 0:
            await update.message.reply_text(f"📭 هیچ سفارشی برای تاریخ {date_str} ثبت نشده.")
            return

        encrypted_path = path + ".enc"
        from security_utils import encrypt_file
        encrypt_file(path, encrypted_path)
        with open(encrypted_path, "rb") as f:
            ok = await _safe_send_document(
                context.bot,
                chat_id=update.effective_chat.id,
                filename=f"orders_{date_str}.xlsx.enc",
                caption=f"🔐 گزارش رمزگذاری‌شده سفارش‌های {date_str} — {count} سفارش",
                file_obj=f,
            )
        if not ok:
            await _safe_reply_text(update, FILE_SEND_FAILED_MESSAGE)


# ---------------------------------------------------------------------------
# پیگیری سفارش توسط خود مشتری — /myorders
# ---------------------------------------------------------------------------

async def cmd_my_orders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    entries = get_orders_by_user(user.id, limit=5)

    if not entries:
        await update.message.reply_text("هنوز سفارشی برای شما ثبت نشده.")
        return

    blocks = []
    for entry in entries:
        order = entry["order"]
        items = entry["items"]

        lines = [f"📌 سفارش #{order['id']} — {order.get('status')}"]
        for item in items:
            title = item.get("chapter") or item.get("file_name") or "-"
            lines.append(f"  • {title} — {format_price(item.get('price'))}")
        lines.append(f"💰 جمع: {format_price(order.get('price'))}")
        lines.append(f"📅 تاریخ ثبت: {order.get('created_at')}")

        blocks.append("\n".join(lines))

    await update.message.reply_text(
        "🧾 آخرین سفارش‌های شما:\n\n" + "\n\n".join(blocks)
    )


# ---------------------------------------------------------------------------
# آمار ربات — فقط برای مالک ربات: /stats
# ---------------------------------------------------------------------------

async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_owner(update):
        return

    today = get_local_date()

    total_users = count_total_users()
    users_with_phone = count_users_with_phone()
    new_today = count_new_users(today)
    total_orders = count_total_orders()
    orders_today = count_orders_today()
    dau = count_dau(today)
    mau = count_mau(today)

    text = (
        f"📊 آمار ربات — {today}\n\n"
        f"👥 کل کاربران ثبت‌شده: {total_users}\n"
        f"📞 کاربران دارای شماره تلفن: {users_with_phone}\n"
        f"🆕 کاربران جدید امروز: {new_today}\n"
        f"📋 کل سفارش‌ها: {total_orders}\n"
        f"📅 سفارش‌های امروز: {orders_today}\n"
        f"🟢 کاربران فعال امروز (DAU): {dau}\n"
        f"📅 کاربران فعال ۳۰ روزه (MAU): {mau}"
    )

    await update.message.reply_text(text)


# ---------------------------------------------------------------------------
# گزارش تحلیل رفتار مشتری و فروش — فقط برای مالک: /analytics [days]
# ---------------------------------------------------------------------------

async def cmd_analytics(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_owner(update):
        return

    try:
        days = int(context.args[0]) if context.args else 30
        if days < 1 or days > 3650:
            raise ValueError
    except (TypeError, ValueError):
        await update.message.reply_text("نحوه استفاده: /analytics یا /analytics 7 (حداکثر 3650 روز)")
        return

    try:
        recovery = recover_missing_order_analytics(days)
        report = get_analytics_report(days)
    except Exception:
        logger.exception("تهیه گزارش تحلیل ناموفق بود")
        await update.message.reply_text("⚠️ تهیه گزارش آمار در حال حاضر ممکن نشد.")
        return

    def amount_text(value):
        return format_price(int(value or 0))

    section_names = {"booklet": "جزوه", "exam": "آزمون", "custom": "فایل دلخواه", "other": "سایر"}
    lines = [f"📊 گزارش رفتار مشتری و فروش — {days} روز اخیر", ""]

    sections = {row["section"]: row for row in report["sections"]}
    lines.append("🔹 ورود به بخش‌ها")
    for section in ("booklet", "exam", "custom", "other"):
        row = sections.get(section, {})
        lines.append(
            f"• {section_names[section]}: {row.get('clicks', 0)} بار ورود | "
            f"{row.get('users', 0)} کاربر یکتا"
        )

    lines.extend(["", "📚 جزوه — انتخاب استاد"])
    if report["booklet_teachers"]:
        for row in report["booklet_teachers"][:10]:
            lines.append(f"• {row.get('teacher') or 'نامشخص'}: {row['clicks']} انتخاب | {row['users']} کاربر")
    else:
        lines.append("• هنوز داده‌ای ثبت نشده است.")

    lines.extend(["", "🎓 جزوه — انتخاب پایه"])
    if report["booklet_grades"]:
        for row in report["booklet_grades"][:12]:
            lines.append(f"• {row.get('teacher') or 'نامشخص'} / {row.get('grade') or 'نامشخص'}: {row['selections']} انتخاب | {row['users']} کاربر")
    else:
        lines.append("• هنوز داده‌ای ثبت نشده است.")

    lines.extend(["", "📖 جزوه — فصل‌ها و عنوان‌های انتخاب‌شده (۱۲ مورد پرتکرار)"])
    if report["booklet_items"]:
        for row in report["booklet_items"]:
            lines.append(
                f"• {row.get('teacher') or 'نامشخص'} / {row.get('grade') or 'نامشخص'}"
                f" / {row.get('item_key') or 'جزوه'}: {row['selections']} انتخاب | {row['users']} کاربر"
            )
    else:
        lines.append("• هنوز داده‌ای ثبت نشده است.")

    lines.extend(["", "📝 آزمون — انتخاب مؤسسه/منبع"])
    if report["exam_providers"]:
        for row in report["exam_providers"][:12]:
            lines.append(f"• {row.get('provider') or 'نامشخص'}: {row['selections']} انتخاب | {row['users']} کاربر")
    else:
        lines.append("• هنوز داده‌ای ثبت نشده است.")

    lines.extend(["", "🎓 آزمون — انتخاب پایه"])
    if report["exam_grades"]:
        for row in report["exam_grades"][:12]:
            lines.append(f"• {row.get('provider') or 'نامشخص'} / {row.get('grade') or 'بدون پایه'}: {row['selections']} انتخاب | {row['users']} کاربر")
    else:
        lines.append("• هنوز داده‌ای ثبت نشده است.")

    lines.extend(["", "📅 آزمون‌های انتخاب‌شده (۱۲ مورد پرتکرار)"])
    if report["exam_items"]:
        for row in report["exam_items"]:
            detail = " — ".join(str(value) for value in (row.get("subject"), row.get("item_key")) if value)
            lines.append(
                f"• {row.get('provider') or 'نامشخص'} / {row.get('grade') or 'بدون پایه'}"
                f" / {detail or 'آزمون'}: {row['selections']} انتخاب | {row['users']} کاربر"
            )
    else:
        lines.append("• هنوز آزمونی انتخاب نشده است.")

    lines.extend(["", "🛒 قیف پرداخت و سبدهای رهاشده"])
    if report.get("checkout_funnel"):
        for row in report["checkout_funnel"]:
            section = section_names.get(row["section"], row["section"])
            prompts = row.get("payment_prompt_sessions", 0)
            receipts = row.get("receipt_submitted_sessions", 0)
            prompt_rate = (100.0 * receipts / prompts) if prompts else 0.0
            resumed = row.get("resumed_sessions", 0)
            resumed_receipts = row.get("resumed_receipt_sessions", 0)
            lines.append(
                f"• {section}: شروع checkout {row.get('checkout_started_sessions', 0)} | "
                f"نمایش پرداخت {prompts} | انقضا {row.get('expired_sessions', 0)} | "
                f"بازگشت {resumed} | دریافت فیش {receipts} ({prompt_rate:.1f}٪ از نمایش پرداخت) | "
                f"فیش پس از بازگشت {resumed_receipts} | رهاشده {row.get('abandoned_sessions', 0)}"
            )
    else:
        lines.append("• هنوز رویداد پرداختی برای این بازه ثبت نشده است.")

    lines.extend(["", "📦 سبدهای رهاشده به تفکیک محصول"])
    if report.get("abandoned_checkouts_by_product"):
        for row in report["abandoned_checkouts_by_product"][:15]:
            section = section_names.get(row["section"], row["section"])
            detail = " / ".join(str(value) for value in (
                row.get("teacher") or row.get("provider"),
                row.get("grade"), row.get("subject"), row.get("item_key")
            ) if value)
            lines.append(
                f"• {section} — {detail or 'محصول نامشخص'}: "
                f"{row['abandoned_sessions']} سبد رهاشده"
            )
    else:
        lines.append("• سبد رهاشده‌ای در این بازه ثبت نشده است.")

    lines.extend(["", "💰 سفارش و پرداخت تأییدشده"])
    if report["sales"]:
        for row in report["sales"]:
            section = section_names.get(row["section"], row["section"])
            lines.append(
                f"• {section}: {row['orders']} سفارش ثبت‌شده | {row['paid_orders']} سفارش پرداخت‌شده\n"
                f"  مبلغ سفارش‌ها: {amount_text(row['ordered_amount'])} | "
                f"مبلغ پرداخت تأییدشده: {amount_text(row['paid_amount'])}"
            )
    else:
        lines.append("• هنوز سفارش تحلیلی ثبت نشده است.")

    lines.extend(["", "📈 نرخ تبدیل نشست به سفارش"])
    if report.get("conversion"):
        for row in report["conversion"]:
            section = section_names.get(row["section"], row["section"])
            sessions = row.get("sessions", 0)
            ordered_sessions = row.get("ordered_sessions", 0)
            paid_sessions = row.get("paid_sessions", 0)
            order_rate = (100.0 * ordered_sessions / sessions) if sessions else 0.0
            paid_rate = (100.0 * paid_sessions / sessions) if sessions else 0.0
            lines.append(
                f"• {section}: {ordered_sessions} نشستِ دارای سفارش از {sessions} نشست "
                f"({order_rate:.1f}٪)؛ نشستِ دارای پرداخت تأییدشده: "
                f"{paid_sessions} ({paid_rate:.1f}٪)"
            )
    else:
        lines.append("• هنوز داده کافی برای محاسبه وجود ندارد.")

    lines.extend(["", "💵 درآمد به تفکیک محصول (تا ۴۰ مورد برتر)"])
    if report.get("sales_by_product"):
        for row in report["sales_by_product"][:20]:
            section = section_names.get(row["section"], row["section"])
            details = []
            if row.get("teacher"):
                details.append(str(row["teacher"]))
            if row.get("provider"):
                details.append(str(row["provider"]))
            if row.get("grade"):
                details.append(str(row["grade"]))
            if row.get("subject"):
                details.append(str(row["subject"]))
            if row.get("item_key"):
                details.append(str(row["item_key"]))
            label = " / ".join(dict.fromkeys(details)) or "محصول نامشخص"
            lines.append(
                f"• {section} — {label}: {row['paid_orders']} سفارش پرداخت‌شده | "
                f"فروش تأییدشده: {amount_text(row['paid_amount'])}"
            )
    else:
        lines.append("• هنوز فروش تحلیلی ثبت نشده است.")

    lines.extend([
        "",
        f"🔧 بازیابی آمار: {recovery['recovered_orders']} سفارش و "
        f"{recovery['recovered_items']} آیتم بازیابی شد؛ "
        f"{recovery['skipped_orders']} سفارش قدیمی/ناقص قابل بازسازی نبود.",
        "ℹ️ آمار از زمان نصب نسخه دارای تحلیل ثبت می‌شود؛ اطلاعات قدیمی فاقد جزئیات ذخیره‌شده قابل بازسازی دقیق نیست.",
        "مبلغ سفارش چندآیتمی با نسبت قیمت اولیه آیتم‌ها بین آن‌ها تقسیم شده است.",
        "شناسه تلگرام برای محاسبه کاربران یکتا ذخیره می‌شود؛ نام، شماره تماس و متن پیام وارد جدول تحلیل نمی‌شود.",
    ])
    text = "\n".join(lines)
    # تلگرام برای هر پیام محدودیت طول دارد؛ گزارش را در قطعه‌های امن می‌فرستیم.
    for start in range(0, len(text), 3800):
        await update.message.reply_text(text[start:start + 3800])


# ---------------------------------------------------------------------------
# اطلاع‌رسانی به کسانی که منتظر یک فصل قفل‌شده بودن — فقط داخل گروه
# /notify_available <استاد> <پایه> <فصل>
# ---------------------------------------------------------------------------

async def _notify_chapter_interested_users(bot, teacher, grade, chapter):
    """ارسال یک پیام به هر کاربر؛ فقط درخواست‌های ارسال موفق را می‌بندد."""
    interested = get_uninotified_interest(teacher, grade, chapter)
    if not interested:
        return {"requests": 0, "users": 0, "sent": 0, "failed": 0}

    by_user = {}
    for row in interested:
        by_user.setdefault(row["user_id"], []).append(row["id"])

    successful_ids = []
    sent = 0
    for user_id, interest_ids in by_user.items():
        try:
            await bot.send_message(
                chat_id=user_id,
                text=(
                    f"🎉 خبر خوب! جزوه استاد {teacher} - پایه {grade} - {chapter} "
                    "الان موجود شد و می‌تونی سفارشش بدی.\n"
                    "برای سفارش، دوباره به ربات پیام بده و از منو انتخابش کن."
                ),
            )
            sent += 1
            successful_ids.extend(interest_ids)
        except Exception as exc:
            logger.warning(
                "اعلان موجودشدن جزوه برای user_id=%s ناموفق بود: %s: %s",
                user_id, type(exc).__name__, exc,
            )

    mark_interest_notified(successful_ids)
    return {
        "requests": len(interested),
        "users": len(by_user),
        "sent": sent,
        "failed": len(by_user) - sent,
    }


async def cmd_notify_available(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return

    args = context.args
    if len(args) < 3:
        await update.message.reply_text(
            "استفاده:\n/notify_available <استاد> <پایه> <فصل>\n"
            "مثال: /notify_available امامی دهم فصل ۲"
        )
        return

    teacher, grade = args[0], args[1]
    chapter = " ".join(args[2:])
    try:
        result = await _notify_chapter_interested_users(
            context.bot, teacher, grade, chapter
        )
    except Exception:
        logger.exception("اجرای اعلان دستی موجودشدن جزوه ناموفق بود")
        await update.message.reply_text("⚠️ ارسال اعلان‌ها با خطای دیتابیس مواجه شد.")
        return

    if not result["users"]:
        await update.message.reply_text("کسی برای این فصل ثبت علاقه نکرده بود.")
        return

    await update.message.reply_text(
        f"📨 نتیجه اعلان {teacher} / {grade} / {chapter}:\n"
        f"✅ ارسال موفق: {result['sent']} نفر\n"
        f"⚠️ ارسال ناموفق: {result['failed']} نفر\n"
        f"👥 کل کاربران منتظر: {result['users']} نفر\n"
        f"🗂️ درخواست‌های ثبت‌شده: {result['requests']} مورد"
    )


# ---------------------------------------------------------------------------
# ثبت آزمون جدید توسط ادمین — فقط داخل گروه: /addexam
# ================================================================

async def cmd_add_exam(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    context.user_data["admin_exam"] = {}

    await update.message.reply_text(
        "➕ ثبت آزمون جدید\n\nمؤسسه رو انتخاب کن:",
        reply_markup=exam_provider_keyboard()
    )
    return ADMIN_EXAM_PROVIDER


async def admin_cancel_exam(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("admin_exam", None)
    await update.message.reply_text("لغو شد.", reply_markup=remove_keyboard())
    return ConversationHandler.END


async def admin_choose_provider(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    text = update.message.text

    if text == BACK_BUTTON:
        return await admin_cancel_exam(update, context)

    provider = provider_from_label(text)

    if provider is None:
        clean_text = re.sub(r'[^\w\s]', '', text).strip()
        for p in EXAM_PROVIDERS:
            if clean_text == p:
                provider = p
                break

    if provider is None:
        await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
        return ADMIN_EXAM_PROVIDER

    data = _ensure_admin_exam(context)

    if is_final_exam_provider(provider):
        data["provider"] = "نهایی"
        data["grade"] = FINAL_EXAM_GRADE
        await update.message.reply_text(
            "درس رو انتخاب کن:",
            reply_markup=exam_subject_keyboard(provider, grade=FINAL_EXAM_GRADE)
        )
        return ADMIN_EXAM_SUBJECT

    data["provider"] = provider
    await update.message.reply_text(
        "پایه رو انتخاب کن:",
        reply_markup=exam_grade_keyboard()
    )
    return ADMIN_EXAM_GRADE


async def admin_choose_grade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    text = update.message.text
    data = _ensure_admin_exam(context)

    if not data.get("provider"):
        await update.message.reply_text(
            "اول مؤسسه را انتخاب کنید:", reply_markup=exam_provider_keyboard()
        )
        return ADMIN_EXAM_PROVIDER

    provider = data["provider"]

    if text == BACK_BUTTON:
        await update.message.reply_text("مؤسسه رو انتخاب کن:", reply_markup=exam_provider_keyboard())
        return ADMIN_EXAM_PROVIDER

    grade = exam_grade_from_label(text)
    if grade is None:
        await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
        return ADMIN_EXAM_GRADE

    data["grade"] = grade
    await update.message.reply_text(
        "درس رو انتخاب کن:",
        reply_markup=exam_subject_keyboard(provider, grade=grade)
    )
    return ADMIN_EXAM_SUBJECT


async def admin_choose_subject(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    text = update.message.text
    data = _ensure_admin_exam(context)

    if not data.get("provider"):
        await update.message.reply_text(
            "اول مؤسسه را انتخاب کنید:", reply_markup=exam_provider_keyboard()
        )
        return ADMIN_EXAM_PROVIDER

    provider = data["provider"]
    grade = data.get("grade")

    if text == BACK_BUTTON:
        if is_final_exam_provider(provider):
            await update.message.reply_text("مؤسسه رو انتخاب کن:", reply_markup=exam_provider_keyboard())
            return ADMIN_EXAM_PROVIDER
        else:
            await update.message.reply_text("پایه رو انتخاب کن:", reply_markup=exam_grade_keyboard())
            return ADMIN_EXAM_GRADE

    subject = subject_from_label(text, provider, grade=grade)
    if subject is None:
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌های زیر را انتخاب کنید.",
            reply_markup=exam_subject_keyboard(provider, grade=grade)
        )
        return ADMIN_EXAM_SUBJECT

    if provider == "ماز":
        for g in ["دهم", "یازدهم", "دوازدهم"]:
            if subject.endswith(f" {g}"):
                subject = subject.replace(f" {g}", "")
                break

    data["subject"] = subject
    await update.message.reply_text(
        "تاریخ آزمون رو به‌صورت متن بفرست (مثلاً «۲۸ فروردین ۱۴۰۵»):",
        reply_markup=restart_keyboard()
    )
    return ADMIN_EXAM_DATE


async def admin_receive_date(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    text = update.message.text
    data = _ensure_admin_exam(context)

    if not data.get("provider"):
        await update.message.reply_text(
            "اول مؤسسه را انتخاب کنید:", reply_markup=exam_provider_keyboard()
        )
        return ADMIN_EXAM_PROVIDER

    provider = data["provider"]

    if text == BACK_BUTTON:
        if is_final_exam_provider(provider):
            await update.message.reply_text("درس رو انتخاب کن:", reply_markup=exam_subject_keyboard(provider))
            return ADMIN_EXAM_SUBJECT

        await update.message.reply_text("پایه رو انتخاب کن:", reply_markup=exam_grade_keyboard())
        return ADMIN_EXAM_GRADE

    data["exam_date"] = text.strip()

    await update.message.reply_text(
        "📄 فایل PDF دفترچه سؤال رو بفرست:",
        reply_markup=restart_keyboard()
    )
    return ADMIN_EXAM_QUESTION_FILE


async def admin_receive_question_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    text = getattr(update.message, "text", None)

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "تاریخ آزمون رو به‌صورت متن بفرست:",
            reply_markup=restart_keyboard()
        )
        return ADMIN_EXAM_DATE

    document = update.message.document

    if document is None:
        await update.message.reply_text("لطفاً فایل PDF دفترچه سؤال رو ارسال کن.")
        return ADMIN_EXAM_QUESTION_FILE

    if document.file_size and document.file_size > MAX_FILE_SIZE_BYTES:
        await update.message.reply_text(
            f"⚠️ حجم این فایل بیش از حد مجازه (حداکثر {MAX_FILE_SIZE_MB} مگابایت)."
        )
        return ADMIN_EXAM_QUESTION_FILE

    file_name = os.path.basename((document.file_name or "question.pdf").replace("\\", "/")) or "question.pdf"

    with tempfile.TemporaryDirectory() as tmp_dir:
        local_path = os.path.join(tmp_dir, file_name)

        if not await _safe_download(context.bot, document.file_id, local_path):
            await _safe_reply_text(
                update, FILE_DOWNLOAD_FAILED_MESSAGE, admin_skip_keyboard()
            )
            return ADMIN_EXAM_QUESTION_FILE

        try:
            pages = count_pages(local_path, file_name)
        except PageCountError as e:
            await update.message.reply_text(str(e))
            return ADMIN_EXAM_QUESTION_FILE

    data = _get_user_dict(context, "admin_exam")
    if data is None:
        return await _conversation_expired(update, context, ADMIN_EXAM_PROVIDER)

    data["question_file_id"] = document.file_id
    data["question_file_unique_id"] = document.file_unique_id
    data["question_pages"] = pages

    await update.message.reply_text(
        f"✅ دفترچه سؤال ثبت شد ({pages} صفحه).\n\n"
        "📝 فایل PDF پاسخنامه رو بفرست (اگه نداری، دکمه‌ی زیر رو بزن):",
        reply_markup=admin_skip_keyboard()
    )
    return ADMIN_EXAM_ANSWER_FILE


async def _save_admin_exam(update: Update, context: ContextTypes.DEFAULT_TYPE,
                            answer_file_id, answer_pages):
    data = _ensure_admin_exam(context)

    missing = [f for f in ("provider", "subject", "grade", "exam_date") if not data.get(f)]
    if missing:
        await update.message.reply_text(
            "اطلاعات آزمون کامل نیست؛ لطفاً از ابتدا دوباره /addexam را بفرستید."
        )
        return ADMIN_EXAM_PROVIDER

    exam_id = save_exam(
        provider=data["provider"],
        subject=data["subject"],
        grade=data["grade"],
        exam_date=data["exam_date"],
        question_file_id=data.get("question_file_id"),
        question_pages=data.get("question_pages"),
        answer_file_id=answer_file_id,
        question_file_unique_id=data.get("question_file_unique_id"),
        answer_pages=answer_pages,
    )

    summary = (
        f"✅ آزمون ثبت شد (شماره {exam_id}):\n"
        f"{data['provider']} - {data['subject']} - {data['grade']} - {data['exam_date']}\n"
        f"📄 صفحات سؤال: {data.get('question_pages')}\n"
    )
    if answer_pages:
        summary += f"📝 صفحات پاسخنامه: {answer_pages}\n"
    else:
        summary += "بدون پاسخنامه\n"

    await update.message.reply_text(summary, reply_markup=remove_keyboard())

    context.user_data.pop("admin_exam", None)
    return ConversationHandler.END


async def admin_receive_answer_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    text = getattr(update.message, "text", None)

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "📄 فایل PDF دفترچه سؤال رو بفرست:",
            reply_markup=restart_keyboard()
        )
        return ADMIN_EXAM_QUESTION_FILE

    if text == ADMIN_SKIP_BUTTON:
        return await _save_admin_exam(update, context, answer_file_id=None, answer_pages=None)

    document = update.message.document

    if document is None:
        await update.message.reply_text("لطفاً فایل PDF پاسخنامه رو بفرست، یا دکمه‌ی «رد کردن» رو بزن.")
        return ADMIN_EXAM_ANSWER_FILE

    if document.file_size and document.file_size > MAX_FILE_SIZE_BYTES:
        await update.message.reply_text(
            f"⚠️ حجم این فایل بیش از حد مجازه (حداکثر {MAX_FILE_SIZE_MB} مگابایت)."
        )
        return ADMIN_EXAM_ANSWER_FILE

    file_name = os.path.basename((document.file_name or "answer.pdf").replace("\\", "/")) or "answer.pdf"

    with tempfile.TemporaryDirectory() as tmp_dir:
        local_path = os.path.join(tmp_dir, file_name)

        if not await _safe_download(context.bot, document.file_id, local_path):
            await _safe_reply_text(
                update, FILE_DOWNLOAD_FAILED_MESSAGE, admin_skip_keyboard()
            )
            return ADMIN_EXAM_ANSWER_FILE

        try:
            pages = count_pages(local_path, file_name)
        except PageCountError as e:
            await update.message.reply_text(str(e))
            return ADMIN_EXAM_ANSWER_FILE

    return await _save_admin_exam(update, context, answer_file_id=document.file_id, answer_pages=pages)


# ---------------------------------------------------------------------------
# لیست/خلاصه‌ی آزمون‌های ثبت‌شده — فقط داخل گروه: /examlist
# ---------------------------------------------------------------------------

async def cmd_exam_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return
    from export_excel import build_exams_excel

    with tempfile.TemporaryDirectory() as tmp_dir:
        path = os.path.join(tmp_dir, "exams_export.xlsx")
        count = build_exams_excel(path)

        with open(path, "rb") as f:
            await _safe_send_document(
                context.bot,
                chat_id=update.effective_chat.id,
                filename="exams_export.xlsx",
                caption=(
                    f"📚 لیست آزمون‌های ثبت‌شده — {count} آزمون\n\n"
                    "شیت «خلاصه پوشش» نشون می‌ده کدوم ترکیب مؤسسه/درس/پایه هنوز "
                    "هیچ آزمونی نداره."
                ),
                file_obj=f,
            )




# ---------------------------------------------------------------------------
# 🎓 هندلرهای کنکور سراسری
# گزینه‌های «داخلی/خارجی» فقط و فقط وقتی نمایش داده می‌شوند که کاربر در همین
# مکالمه «🎓 کنکور سراسری» را انتخاب کرده باشد. اگر کاربر با دکمه‌های باقی‌مانده
# از یک مسیر دیگر (مثلاً خیلی سبز) به این مرحله رسیده باشد، به منوی مؤسسه برمی‌گردد.
# ---------------------------------------------------------------------------

async def _konkur_guard(update: Update, context: ContextTypes.DEFAULT_TYPE, need=("exam_type",)):
    """اگر کاربر از مسیر «کنکور سراسری» نیامده باشد، به منوی مؤسسه هدایت می‌کند."""
    konkur = context.user_data.get("konkur")

    if isinstance(konkur, dict) and all(konkur.get(k) for k in need):
        return None

    context.user_data.pop("konkur", None)
    await update.message.reply_text(
        "لطفاً از بخش «📚 آزمون‌ها» گزینه‌ی «🎓 کنکور سراسری» را انتخاب کنید.",
        reply_markup=exam_provider_keyboard()
    )
    return CHOOSING_EXAM_PROVIDER


async def choose_konkur_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    konkur_state = await _konkur_guard(update, context, need=())
    if konkur_state is not None:
        return konkur_state

    text = update.message.text

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "📚 آزمون‌ها\n\nمؤسسه رو انتخاب کن:",
            reply_markup=exam_provider_keyboard()
        )
        return CHOOSING_EXAM_PROVIDER

    konkur_type = konkur_type_from_label(text)
    if konkur_type is None:
        await update.message.reply_text(
            "لطفاً نوع کنکور را انتخاب کنید.",
            reply_markup=konkur_type_keyboard()
        )
        return CHOOSING_KONKUR_TYPE

    konkur = _get_user_dict(context, "konkur")
    if konkur is None:
        konkur = {}
        context.user_data["konkur"] = konkur

    konkur["exam_type"] = konkur_type
    _track_analytics(
        update, context, "exam_variant_selected", "exam",
        provider="کنکور سراسری", item_key=konkur_type,
    )
    konkur.pop("year", None)
    konkur.pop("session", None)
    konkur.pop("needs_session", None)
    konkur.pop("subject", None)
    await update.message.reply_text(
        "سال کنکور را انتخاب کنید:",
        reply_markup=konkur_year_keyboard(konkur_type)
    )
    return CHOOSING_KONKUR_YEAR


async def choose_konkur_year(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    konkur_state = await _konkur_guard(update, context)
    if konkur_state is not None:
        return konkur_state

    text = update.message.text

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "نوع کنکور را انتخاب کنید:",
            reply_markup=konkur_type_keyboard()
        )
        return CHOOSING_KONKUR_TYPE

    year = konkur_year_from_label(text)
    konkur = _get_user_dict(context, "konkur")
    if konkur is None:
        return await _conversation_expired(update, context, CHOOSING_EXAM_PROVIDER)

    if year is None:
        await update.message.reply_text(
            "لطفاً سال را انتخاب کنید.",
            reply_markup=konkur_year_keyboard(konkur["exam_type"])
        )
        return CHOOSING_KONKUR_YEAR

    konkur["year"] = year
    _track_analytics(
        update, context, "exam_year_selected", "exam", provider="کنکور سراسری",
        item_key=str(year),
    )
    sessions = get_konkur_sessions(konkur["exam_type"], year)

    if sessions:
        konkur["needs_session"] = True
        konkur.pop("session", None)
        await update.message.reply_text(
            "نوبت را انتخاب کنید:",
            reply_markup=konkur_session_keyboard()
        )
        return CHOOSING_KONKUR_SESSION

    konkur.pop("needs_session", None)
    konkur.pop("session", None)
    return await _go_to_konkur_subject(update, context)


async def choose_konkur_session(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    konkur_state = await _konkur_guard(update, context)
    if konkur_state is not None:
        return konkur_state

    text = update.message.text

    if text == BACK_BUTTON:
        konkur = context.user_data.get("konkur") or {}
        await update.message.reply_text(
            "سال کنکور را انتخاب کنید:",
            reply_markup=konkur_year_keyboard(konkur.get("exam_type", KONKUR_TYPES[0]))
        )
        return CHOOSING_KONKUR_YEAR

    session = get_konkur_session_value(text)
    if session is None:
        await update.message.reply_text(
            "لطفاً نوبت را انتخاب کنید.",
            reply_markup=konkur_session_keyboard()
        )
        return CHOOSING_KONKUR_SESSION

    konkur = _get_user_dict(context, "konkur")
    if konkur is None:
        return await _conversation_expired(update, context, CHOOSING_EXAM_PROVIDER)

    konkur["session"] = session
    _track_analytics(
        update, context, "exam_session_selected", "exam", provider="کنکور سراسری",
        item_key=str(session),
    )
    return await _go_to_konkur_subject(update, context)


async def _go_to_konkur_subject(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "رشته را انتخاب کنید:",
        reply_markup=konkur_subject_keyboard()
    )
    return CHOOSING_KONKUR_SUBJECT


async def choose_konkur_subject(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    konkur_state = await _konkur_guard(update, context, need=("exam_type", "year"))
    if konkur_state is not None:
        return konkur_state

    text = update.message.text

    if text == BACK_BUTTON:
        konkur = context.user_data.get("konkur") or {}
        if konkur.get("needs_session"):
            await update.message.reply_text(
                "نوبت را انتخاب کنید:",
                reply_markup=konkur_session_keyboard()
            )
            return CHOOSING_KONKUR_SESSION
        await update.message.reply_text(
            "سال کنکور را انتخاب کنید:",
            reply_markup=konkur_year_keyboard(konkur.get("exam_type", KONKUR_TYPES[0]))
        )
        return CHOOSING_KONKUR_YEAR

    subject = konkur_subject_from_label(text)
    if subject is None:
        await update.message.reply_text(
            "لطفاً رشته را انتخاب کنید.",
            reply_markup=konkur_subject_keyboard()
        )
        return CHOOSING_KONKUR_SUBJECT

    konkur = _get_user_dict(context, "konkur")
    if konkur is None:
        return await _conversation_expired(update, context, CHOOSING_EXAM_PROVIDER)

    konkur["subject"] = subject
    _track_analytics(
        update, context, "exam_subject_selected", "exam",
        provider="کنکور سراسری", subject=subject,
    )

    exam = get_konkur_exam(
        konkur["exam_type"],
        konkur["year"],
        konkur.get("session"),
        subject
    )

    if not exam:
        await update.message.reply_text(
            "❌ هنوز این آزمون ثبت نشده است.",
            reply_markup=main_keyboard()
        )
        context.user_data.pop("konkur", None)
        return ConversationHandler.END

    _track_analytics(
        update, context, "exam_selected", "exam",
        provider="کنکور سراسری", grade=None, subject=subject,
        item_key=" / ".join(
            str(value) for value in (
                konkur.get("exam_type"), konkur.get("year"),
                konkur.get("session"), subject,
            ) if value
        ),
        item_id=exam.get("id"),
    )

    has_answer = bool(exam.get("answer_file_id"))
    await update.message.reply_text(
        "آزمون پیدا شد. چه کاری می‌خواهید انجام دهید؟",
        reply_markup=konkur_action_keyboard(has_answer=has_answer)
    )
    return CHOOSING_KONKUR_ACTION


async def choose_konkur_action(update: Update, context: ContextTypes.DEFAULT_TYPE):
    restart_state = await _handle_restart(update, context)
    if restart_state is not None:
        return restart_state

    konkur_state = await _konkur_guard(update, context, need=("exam_type", "year"))
    if konkur_state is not None:
        return konkur_state

    text = update.message.text

    if text == BACK_BUTTON:
        return await _go_to_konkur_subject(update, context)

    action = konkur_action_from_label(text)
    if action is None:
        konkur = context.user_data.get("konkur")
        exam = get_konkur_exam(
            konkur["exam_type"],
            konkur["year"],
            konkur.get("session"),
            konkur["subject"]
        )
        has_answer = bool(exam.get("answer_file_id")) if exam else False
        await update.message.reply_text(
            "لطفاً یکی از گزینه‌ها را انتخاب کنید.",
            reply_markup=konkur_action_keyboard(has_answer=has_answer)
        )
        return CHOOSING_KONKUR_ACTION

    konkur = _get_user_dict(context, "konkur")
    if konkur is None or not konkur.get("subject"):
        return await _conversation_expired(update, context, CHOOSING_EXAM_PROVIDER)

    exam = get_konkur_exam(
        konkur["exam_type"],
        konkur["year"],
        konkur.get("session"),
        konkur["subject"]
    )

    if not exam:
        await update.message.reply_text(
            "❌ این آزمون دیگر وجود ندارد.",
            reply_markup=main_keyboard()
        )
        context.user_data.pop("konkur", None)
        return ConversationHandler.END

    if action == "question":
        file_id = exam.get("question_file_id")
        if not file_id:
            await update.message.reply_text(
                "❌ فایل دفترچه آزمون برای این آزمون ثبت نشده است.",
                reply_markup=konkur_action_keyboard(has_answer=bool(exam.get("answer_file_id")))
            )
            return CHOOSING_KONKUR_ACTION

        await _safe_send_document(
            context.bot,
            chat_id=update.effective_chat.id,
            document=file_id,
            caption="📘 دفترچه آزمون",
            reply_markup=_exam_print_inline_keyboard(exam["id"]),
        )
    elif action == "answer":
        file_id = exam.get("answer_file_id")
        if not file_id:
            await update.message.reply_text(
                "❌ فایل کلیدنامه برای این آزمون ثبت نشده است.",
                reply_markup=konkur_action_keyboard(has_answer=bool(exam.get("answer_file_id")))
            )
            return CHOOSING_KONKUR_ACTION

        await _safe_send_document(
            context.bot,
            chat_id=update.effective_chat.id,
            document=file_id,
            caption="📕 کلیدنامه",
        )

    return CHOOSING_KONKUR_ACTION


# ================================================================
# ثبت جزوه جدید توسط ادمین — فقط داخل گروه: /booklet
# ================================================================

async def cmd_add_booklet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    context.user_data["admin_booklet"] = {}

    await update.message.reply_text(
        "➕ ثبت جزوه جدید\n\nاستاد رو انتخاب کن:",
        reply_markup=main_keyboard()
    )
    return ADMIN_BOOKLET_TEACHER


async def admin_cancel_booklet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("admin_booklet", None)
    await update.message.reply_text("لغو شد.", reply_markup=remove_keyboard())
    return ConversationHandler.END


async def admin_choose_booklet_teacher(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    text = update.message.text

    if text == BACK_BUTTON:
        return await admin_cancel_booklet(update, context)

    teacher = teacher_from_label(text)
    if teacher is None:
        await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
        return ADMIN_BOOKLET_TEACHER

    data = _ensure_admin_booklet(context)
    data["teacher"] = teacher

    # برای استاد نظری، درس‌های از پیش تعریف شده هستند
    if teacher == "نظری":
        data["subject"] = "نظری"
        await update.message.reply_text(
            "پایه رو انتخاب کن:",
            reply_markup=grade_keyboard()
        )
        return ADMIN_BOOKLET_GRADE

    # برای امامی و کوشکی، درس انتخاب می‌شود
    await update.message.reply_text(
        "درس رو انتخاب کن:",
        reply_markup=ReplyKeyboardMarkup(
            [[s] for s in ["ریاضی", "فیزیک", "شیمی", "زیست", "زمین", "تجربی", "انسانی"]] + _nav_rows(),
            resize_keyboard=True
        )
    )
    return ADMIN_BOOKLET_SUBJECT


async def admin_choose_booklet_subject(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    text = update.message.text
    data = _ensure_admin_booklet(context)

    if not data.get("teacher"):
        await update.message.reply_text("اول استاد را انتخاب کنید:", reply_markup=main_keyboard())
        return ADMIN_BOOKLET_TEACHER

    if text == BACK_BUTTON:
        await update.message.reply_text("استاد رو انتخاب کن:", reply_markup=main_keyboard())
        return ADMIN_BOOKLET_TEACHER

    data["subject"] = text

    await update.message.reply_text(
        "پایه رو انتخاب کن:",
        reply_markup=grade_keyboard()
    )
    return ADMIN_BOOKLET_GRADE


async def admin_choose_booklet_grade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    text = update.message.text
    data = _ensure_admin_booklet(context)

    if not data.get("teacher") or not data.get("subject"):
        await update.message.reply_text(
            "اول استاد و درس را انتخاب کنید:", reply_markup=main_keyboard()
        )
        return ADMIN_BOOKLET_TEACHER

    if text == BACK_BUTTON:
        teacher = data["teacher"]
        if teacher == "نظری":
            await update.message.reply_text("استاد رو انتخاب کن:", reply_markup=main_keyboard())
            return ADMIN_BOOKLET_TEACHER
        else:
            await update.message.reply_text(
                "درس رو انتخاب کن:",
                reply_markup=ReplyKeyboardMarkup(
                    [[s] for s in ["ریاضی", "فیزیک", "شیمی", "زیست", "زمین", "تجربی", "انسانی"]] + _nav_rows(),
                    resize_keyboard=True
                )
            )
            return ADMIN_BOOKLET_SUBJECT

    grade = grade_from_label(text)
    if grade is None:
        await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
        return ADMIN_BOOKLET_GRADE

    data["grade"] = grade

    await update.message.reply_text(
        "فصل رو انتخاب کن:",
        reply_markup=chapter_keyboard(grade=grade, teacher=data["teacher"])
    )
    return ADMIN_BOOKLET_CHAPTER


async def admin_choose_booklet_chapter(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    text = update.message.text
    data = _ensure_admin_booklet(context)

    if not data.get("teacher") or not data.get("grade"):
        await update.message.reply_text(
            "اطلاعات ناقص است؛ لطفاً از ابتدا /booklet را بفرستید."
        )
        return ADMIN_BOOKLET_TEACHER

    if text == BACK_BUTTON:
        await update.message.reply_text("پایه رو انتخاب کن:", reply_markup=grade_keyboard())
        return ADMIN_BOOKLET_GRADE

    # Extract chapter from label (e.g., "📄 فصل ۱ دهم" -> "فصل ۱")
    chapter = None
    for c in chapters_for_teacher_grade(data["teacher"], data["grade"]):
        if c in text:
            chapter = c
            break
    
    if not chapter or chapter not in chapters_for_teacher_grade(data["teacher"], data["grade"]):
        await update.message.reply_text("لطفاً یکی از گزینه‌های زیر را انتخاب کنید.")
        return ADMIN_BOOKLET_CHAPTER

    data["chapter"] = chapter

    await update.message.reply_text(
        "عنوان جزوه رو به‌صورت متن بفرست (مثلاً «فصل اول — جبر و هندسه»):",
        reply_markup=restart_keyboard()
    )
    return ADMIN_BOOKLET_TITLE


async def admin_receive_booklet_title(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    text = update.message.text
    data = _ensure_admin_booklet(context)

    if not data.get("chapter"):
        await update.message.reply_text("اول فصل را انتخاب کنید.")
        return ADMIN_BOOKLET_CHAPTER

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "فصل رو انتخاب کن:",
            reply_markup=chapter_keyboard(grade=data["grade"], teacher=data["teacher"])
        )
        return ADMIN_BOOKLET_CHAPTER

    data["title"] = text.strip()

    # Check duplicate
    if booklet_exists(data["teacher"], data["subject"], data["grade"], data["chapter"], data["title"]):
        await update.message.reply_text(
            f"❌ این جزوه قبلاً ثبت شده است:\n"
            f"{data['teacher']} - {data['subject']} - {data['grade']} - {data['chapter']} - {data['title']}"
        )
        return await admin_cancel_booklet(update, context)

    await update.message.reply_text(
        "کدوم نسخه‌ها موجوده؟ (هر دو رو می‌تونی انتخاب کنی)",
        reply_markup=ReplyKeyboardMarkup(
            [
                ["✅ سیاه‌وسفید"],
                ["✅ رنگی"],
                ["✅ هر دو"],
            ] + _nav_rows(),
            resize_keyboard=True
        )
    )
    return ADMIN_BOOKLET_VERSIONS


async def admin_choose_booklet_versions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    text = update.message.text
    data = _ensure_admin_booklet(context)

    if not data.get("title"):
        await update.message.reply_text("اول عنوان را وارد کنید.")
        return ADMIN_BOOKLET_TITLE

    # اگر قبلاً از ادمین قیمت خواسته شده، ورودی فعلی (عدد یا «بازگشت»)
    # مربوط به قیمت است نه انتخاب نسخه
    # (admin_receive_booklet_price به‌صورت مستقیم در
    # admin_booklet_conv ثبت نشده، پس از اینجا نمایندگی می‌کنیم)
    if "awaiting_price_for" in data:
        return await admin_receive_booklet_price(update, context)

    if text == BACK_BUTTON:
        await update.message.reply_text(
            "عنوان جزوه رو بفرست:",
            reply_markup=restart_keyboard()
        )
        return ADMIN_BOOKLET_TITLE

    has_bw = "سیاه‌وسفید" in text or "هر دو" in text
    has_color = "رنگی" in text or "هر دو" in text

    if not has_bw and not has_color:
        await update.message.reply_text("لطفاً یکی از گزینه‌ها را انتخاب کنید.")
        return ADMIN_BOOKLET_VERSIONS

    data["has_bw"] = has_bw
    data["has_color"] = has_color

    # Get prices
    prices_needed = []
    if has_bw:
        prices_needed.append("سیاه‌وسفید")
    if has_color:
        prices_needed.append("رنگی")

    if not prices_needed:
        await update.message.reply_text("لطفاً حداقل یک نسخه را انتخاب کنید.")
        return ADMIN_BOOKLET_VERSIONS

    # Ask for price(s)
    if len(prices_needed) == 1:
        data["awaiting_price_for"] = prices_needed[0]
        await update.message.reply_text(
            f"قیمت نسخه {prices_needed[0]} رو به تومان بفرست (مثلاً 380000):",
            reply_markup=restart_keyboard()
        )
    else:
        data["awaiting_price_for"] = prices_needed[0]
        await update.message.reply_text(
            f"قیمت نسخه {prices_needed[0]} رو به تومان بفرست (مثلاً 380000):",
            reply_markup=restart_keyboard()
        )
    return ADMIN_BOOKLET_VERSIONS


async def admin_receive_booklet_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _require_admin(update):
        return ConversationHandler.END

    text = update.message.text
    data = _ensure_admin_booklet(context)

    if "awaiting_price_for" not in data:
        await update.message.reply_text("اطلاعات ناقص است؛ لطفاً از ابتدا /booklet را بفرستید.")
        return ADMIN_BOOKLET_TEACHER

    if text == BACK_BUTTON:
        # Go back to version selection
        data.pop("awaiting_price_for", None)
        await update.message.reply_text(
            "کدوم نسخه‌ها موجوده؟",
            reply_markup=ReplyKeyboardMarkup(
                [
                    ["✅ سیاه‌وسفید"],
                    ["✅ رنگی"],
                    ["✅ هر دو"],
                ] + _nav_rows(),
                resize_keyboard=True
            )
        )
        return ADMIN_BOOKLET_VERSIONS

    try:
        price = int(text.strip().replace(",", "").replace("٬", ""))
    except ValueError:
        await update.message.reply_text("لطفاً قیمت رو به عدد بفرست (مثلاً 380000).")
        return ADMIN_BOOKLET_VERSIONS

    color_key = data["awaiting_price_for"]
    if color_key == "سیاه‌وسفید":
        data["price_bw"] = price
    else:
        data["price_color"] = price

    # Check if more prices needed
    remaining = []
    if data.get("has_bw") and "price_bw" not in data:
        remaining.append("سیاه‌وسفید")
    if data.get("has_color") and "price_color" not in data:
        remaining.append("رنگی")

    if remaining:
        data["awaiting_price_for"] = remaining[0]
        await update.message.reply_text(
            f"قیمت نسخه {remaining[0]} رو به تومان بفرست (مثلاً 580000):",
            reply_markup=restart_keyboard()
        )
        return ADMIN_BOOKLET_VERSIONS

    # All prices received, save booklet
    return await _save_admin_booklet(update, context)


async def _save_admin_booklet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = _ensure_admin_booklet(context)

    required = ["teacher", "subject", "grade", "chapter", "title", "has_bw", "has_color"]
    missing = [f for f in required if f not in data]
    if missing:
        await update.message.reply_text(
            "اطلاعات جزوه کامل نیست؛ لطفاً از ابتدا دوباره /booklet را بفرستید."
        )
        return ADMIN_BOOKLET_TEACHER

    booklet_id = save_booklet(
        teacher=data["teacher"],
        subject=data["subject"],
        grade=data["grade"],
        chapter=data["chapter"],
        title=data["title"],
        has_bw=data["has_bw"],
        has_color=data["has_color"],
        price_bw=data.get("price_bw"),
        price_color=data.get("price_color"),
    )

    if booklet_id is None:
        await update.message.reply_text(
            "این جزوه قبلاً ثبت شده است؛ ثبت تکراری انجام نشد.",
            reply_markup=remove_keyboard(),
        )
        context.user_data.pop("admin_booklet", None)
        return ConversationHandler.END

    notification_result = None
    if booklet_id:
        try:
            notification_result = await _notify_chapter_interested_users(
                context.bot, data["teacher"], data["grade"], data["chapter"]
            )
        except Exception:
            # ثبت جزوه موفق است؛ خطای اعلان نباید نتیجه ثبت را برگرداند.
            logger.exception("اعلان خودکار پس از ثبت جزوه %s ناموفق بود", booklet_id)

    summary = (
        f"✅ جزوه ثبت شد (شماره {booklet_id}):\n"
        f"استاد: {data['teacher']}\n"
        f"درس: {data['subject']}\n"
        f"پایه: {data['grade']}\n"
        f"فصل: {data['chapter']}\n"
        f"عنوان: {data['title']}\n"
    )
    if data.get("has_bw"):
        summary += f"✅ سیاه‌وسفید: {data.get('price_bw', 'تعیین نشده'):,} تومان\n".replace(",", "٬")
    if data.get("has_color"):
        summary += f"✅ رنگی: {data.get('price_color', 'تعیین نشده'):,} تومان\n".replace(",", "٬")
    if notification_result and notification_result["users"]:
        summary += (
            f"\n📨 اعلان خودکار: {notification_result['sent']} موفق، "
            f"{notification_result['failed']} ناموفق از {notification_result['users']} نفر."
        )

    await update.message.reply_text(summary, reply_markup=remove_keyboard())

    context.user_data.pop("admin_booklet", None)
    return ConversationHandler.END


def _ensure_admin_booklet(context: ContextTypes.DEFAULT_TYPE):
    if "admin_booklet" not in context.user_data:
        context.user_data["admin_booklet"] = {}
    return context.user_data["admin_booklet"]
