"""
جاب‌های زمان‌بندی‌شده‌ی ربات:
- بک‌آپ روزانه‌ی دیتابیس (ارسال به گروه)
- گزارش فروش روزانه (ارسال به گروه)
- یادآوری پرداخت‌های تاییدنشده
- پاک‌سازی سفارش‌های یتیم (بدون پرداخت و قدیمی)

این جاب‌ها با JobQueue (بخشی از python-telegram-bot) اجرا می‌شن.
نکته: JobQueue به‌صورت پیش‌فرض ساعت‌ها رو بر اساس UTC حساب می‌کنه، نه ساعت ایران.
ایران (تهران) UTC+3:30 هست، پس اگه می‌خوای یه جاب ساعت ۲۳:۵۹ به وقت تهران اجرا بشه،
باید توی bot.py مقدار time رو با احتساب همین اختلاف تنظیم کنی.
"""

import logging
import os
import tempfile
import sqlite3
from datetime import datetime

from config import GROUP_ID
from database import (
    DB_NAME,
    get_unconfirmed_payments_older_than,
    mark_payment_reminded,
    get_orphan_orders_older_than,
    delete_order_if_orphan,
    claim_checkout_reminder,
    release_checkout_reminder,
)

logger = logging.getLogger(__name__)

# حداقل سن سفارش برای اینکه «یتیمِ رهاشده» حساب شود (ساعت).
# از ۲۴ به ۷۲ ساعت افزایش یافت: کاربر ممکن است فیش را با تأخیر بفرستد و
# کاربری که سریع فیش می‌فرستد نباید به‌خاطر تأخیر چند ساعته، سفارشش پاک شود.
ORPHAN_ORDER_MIN_AGE_HOURS = 72

# سقف تعداد حذف در هر اجرا، تا یک باگ در شرط‌ها کل جدول را خالی نکند
ORPHAN_ORDER_MAX_DELETE_PER_RUN = 200

# حالت خشک (dry-run).
#
# تا وقتی این True است، هیچ سطری از دیتابیس واقعی حذف نمی‌شود و جاب فقط
# نامزدها را گزارش می‌کند. برای فعال‌کردن حذف واقعی، بعد از تأیید صریح
# مالک پروژه این را False کنید.
#
# توجه: حتی با dry-run=False هم شرط‌های سخت‌گیرانه‌ی توابع database اعمال
# می‌شود، یعنی سفارشی که آیتم یا اطلاعات مشتری دارد حذف نمی‌شود.
ORPHAN_CLEANUP_DRY_RUN = True


async def daily_backup(context):
    """Encrypt the database before sending it to the management group."""
    if not os.path.exists(DB_NAME):
        return

    key = os.getenv("BACKUP_ENCRYPTION_KEY", "").strip()
    if not key:
        logger.error(
            "ارسال بک‌آپ متوقف شد: BACKUP_ENCRYPTION_KEY تنظیم نشده است؛ "
            "از ارسال دیتابیس خام حاوی اطلاعات مشتریان خودداری شد."
        )
        return

    today = datetime.now().strftime("%Y-%m-%d")
    try:
        from cryptography.fernet import Fernet
        cipher = Fernet(key.encode("ascii"))
        with tempfile.TemporaryDirectory() as tmp_dir:
            # SQLite backup API produces a consistent snapshot while writes continue.
            snapshot_path = os.path.join(tmp_dir, f"snapshot_{today}.db")
            source_conn = sqlite3.connect(DB_NAME)
            snapshot_conn = sqlite3.connect(snapshot_path)
            try:
                source_conn.backup(snapshot_conn)
            finally:
                snapshot_conn.close()
                source_conn.close()

            with open(snapshot_path, "rb") as snapshot_file:
                encrypted = cipher.encrypt(snapshot_file.read())
            encrypted_path = os.path.join(tmp_dir, f"backup_{today}.db.enc")
            with open(encrypted_path, "wb") as target:
                target.write(encrypted)
            with open(encrypted_path, "rb") as encrypted_file:
                await context.bot.send_document(
                    chat_id=GROUP_ID,
                    document=encrypted_file,
                    filename=f"backup_{today}.db.enc",
                    caption=f"🔐 بک‌آپ رمزگذاری‌شده دیتابیس — {today}",
                )
    except (ValueError, UnicodeEncodeError):
        logger.error("کلید BACKUP_ENCRYPTION_KEY معتبر نیست؛ بک‌آپ ارسال نشد.")
    except Exception as exc:
        logger.error(
            "ارسال بک‌آپ رمزگذاری‌شده ناموفق بود: %s: %s", type(exc).__name__, exc
        )


async def daily_report(context):
    """هر شب خلاصه‌ی فروش امروز رو به‌صورت فایل اکسل به گروه می‌فرسته."""
    from export_excel import build_orders_excel

    today = datetime.now().strftime("%Y-%m-%d")

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = os.path.join(tmp_dir, f"report_{today}.xlsx")
            encrypted_path = path + ".enc"
            count = build_orders_excel(path, date_str=today)

            if count == 0:
                await context.bot.send_message(
                    chat_id=GROUP_ID,
                    text=f"📭 امروز ({today}) هیچ سفارشی ثبت نشده."
                )
                return

            # گزارش روزانه شامل نام، تلفن و نشانی مشتریان است؛ خام ارسال نشود.
            from security_utils import encrypt_file
            encrypt_file(path, encrypted_path)
            with open(encrypted_path, "rb") as f:
                await context.bot.send_document(
                    chat_id=GROUP_ID,
                    document=f,
                    filename=f"report_{today}.xlsx.enc",
                    caption=f"🔐 گزارش رمزگذاری‌شده پایان روز — {today} ({count} سفارش)"
                )
    except Exception as exc:
        logger.error(
            "ارسال گزارش پایان روز ناموفق بود: %s: %s", type(exc).__name__, exc
        )


async def check_unconfirmed_payments(context):
    """اگه یه فیش بیش از حد معینی (مثلاً ۲ ساعت) بدون تایید مونده، یه یادآوری می‌فرسته."""
    pending = get_unconfirmed_payments_older_than(hours=2)

    if not pending:
        return

    lines = ["⏰ یادآوری: این پرداخت‌ها هنوز تایید نشدن:"]
    for p in pending:
        lines.append(f"• سفارش {p['order_id']} (ثبت‌شده: {p['created_at']})")
        mark_payment_reminded(p["id"])

    try:
        await context.bot.send_message(chat_id=GROUP_ID, text="\n".join(lines))
    except Exception as exc:
        logger.error(
            "ارسال یادآوری پرداخت به گروه ناموفق بود: %s: %s", type(exc).__name__, exc
        )


# ---------------------------------------------------------------------------
# پاک‌سازی سفارش‌های یتیم
# ---------------------------------------------------------------------------

def _active_receipt_order_ids(application):
    """
    شماره‌ی سفارش‌هایی که همین الان در جریان فعال یک کاربر هستند.

    این‌ها را عمداً محافظه‌کارانه محافظت می‌کنیم: تا وقتی کاربر فیشش را دوباره
    نفرستاده، نباید سفارشش پاک شود؛ چون اگر پاک شود و کاربر بعداً فیش بفرستد،
    رکورد پرداخت به سفارش ناموجود وصل می‌شود.

    فقط خواندنی است؛ هیچ تغییری در user_data داده نمی‌شود.
    """
    active = set()

    try:
        user_data = application.user_data
    except AttributeError:
        return active

    for _user_id, data in list(user_data.items()):
        if not data:
            continue
        try:
            order_id = data.get("receipt_order_id")
        except AttributeError:
            continue
        if order_id is None:
            continue
        try:
            active.add(int(order_id))
        except (TypeError, ValueError):
            continue

    return active


async def cleanup_orphan_orders(context):
    """
    سفارش‌های قدیمیِ بدون پرداخت را پاک می‌کند.

    شرط‌های حذف (همه باید برقرار باشند — در database تعریف شده‌اند):
      ۱) وضعیت سفارش «در انتظار پرداخت» باشد،
      ۲) قدیمی‌تر از ORPHAN_ORDER_MIN_AGE_HOURS (۷۲ ساعت) باشد،
      ۳) هیچ رکورد پرداختی نداشته باشد — حتی confirmed=0 هم پرداخت محسوب می‌شود،
      ۴) هیچ آیتمی در order_items نداشته باشد،
      ۵) هیچ اطلاعات مشتری/سفارشی نداشته باشد (تلفن، آدرس، ارسال، مبلغ،
         تعداد، نام فایل، صفحه، کد تخفیف) — یعنی یک پوسته‌ی خالی و بی‌مصرف،
      ۶) در PROTECTED_ORDER_IDS نباشد (سفارش‌های ۲ و ۳ هرگز حذف نمی‌شوند)،
      ۷) در user_data هیچ کاربری همین حالا در حال ارسال فیش آن سفارش نیست.

    بنابراین یک سفارش واقعیِ مشتری — که آیتم یا مشخصات دارد — صرفاً به
    دلیل «پرداخت‌نشدن» هرگز حذف نمی‌شود.

    اگر ORPHAN_CLEANUP_DRY_RUN فعال باشد، هیچ حذفی انجام نمی‌شود و فقط
    گزارش خشک تولید می‌شود.

    توجه: این کار «تأیید/رد پرداخت» نیست؛ فقط رکوردهای بلااستفاده‌ی قدیمی را
    از دیتابیس جمع می‌کند. اگر خطایی پیش بیاید، نباید JobQueue را بشکند.
    """
    try:
        candidates = get_orphan_orders_older_than(hours=ORPHAN_ORDER_MIN_AGE_HOURS)
    except Exception as exc:
        logger.error("پیدا کردن سفارش‌های یتیم ناموفق بود: %s: %s", type(exc).__name__, exc)
        return

    if not candidates:
        logger.info("پاک‌سازی سفارش‌های یتیم: موردی برای بررسی نبود.")
        return

    protected = _active_receipt_order_ids(context.application)

    deleted = []
    skipped_active = []
    skipped_race = []
    skipped_dry_run = []

    for order in candidates:
        # سقف ایمنی: در یک اجرا بیش از این تعداد حذف نمی‌شود تا یک خطای منطقی
        # در شرط‌ها به از دست رفتن دسته‌ای داده منجر نشود.
        if len(deleted) >= ORPHAN_ORDER_MAX_DELETE_PER_RUN:
            logger.warning(
                "پاک‌سازی سفارش‌های یتیم به سقف %s رسید؛ %s نامزد دیگر در اجرای بعدی بررسی می‌شود.",
                ORPHAN_ORDER_MAX_DELETE_PER_RUN, len(candidates) - len(deleted),
            )
            break

        if order["id"] in protected:
            skipped_active.append(order["id"])
            continue

        if ORPHAN_CLEANUP_DRY_RUN:
            skipped_dry_run.append(order["id"])
            continue

        try:
            result = delete_order_if_orphan(order["id"], hours=ORPHAN_ORDER_MIN_AGE_HOURS)
        except Exception as exc:
            logger.error(
                "حذف سفارش یتیم %s ناموفق بود: %s: %s",
                order["id"], type(exc).__name__, exc,
            )
            continue

        if result["deleted"]:
            deleted.append(order)
            # فعلاً هیچ چیزی در discount_codes تغییر نمی‌کند؛ فقط ثبت می‌شود
            # تا بعداً بتوان تصمیم گرفت. علت: increment_discount_usage موقع وارد
            # کردن کد اجرا می‌شود، نه موقع ساخت سفارش.
            if order.get("discount_code"):
                logger.warning(
                    "سفارش یتیم %s کد تخفیف «%s» داشت (مبلغ تخفیف: %s) و حذف شد؛ "
                    "used_count کد تخفیف تغییر نکرد.",
                    order["id"], order["discount_code"], order.get("discount_amount"),
                )
        else:
            skipped_race.append(order["id"])

    logger.info(
        "پاک‌سازی سفارش‌های یتیم (dry_run=%s) — نامزد: %s | حذف‌شده: %s | "
        "رد‌شده (کاربر فعال): %s | رد‌شده (شرط تغییر کرده): %s | رد‌شده (dry-run): %s",
        ORPHAN_CLEANUP_DRY_RUN, len(candidates), [o["id"] for o in deleted],
        skipped_active, skipped_race, skipped_dry_run,
    )

    if not deleted and not skipped_dry_run:
        return

    mode = "گزارش خشک (چیزی حذف نشد)" if ORPHAN_CLEANUP_DRY_RUN else "حذف واقعی"

    lines = [
        f"🧹 پاک‌سازی سفارش‌های یتیم — حالت: {mode}",
        f"شرط: قدیمی‌تر از {ORPHAN_ORDER_MIN_AGE_HOURS} ساعت، وضعیت «در انتظار پرداخت»، "
        "بدون پرداخت، بدون آیتم و بدون اطلاعات مشتری.",
    ]
    if deleted:
        lines.append(
            f"حذف‌شده: {len(deleted)} سفارش — شماره‌ها: "
            f"{', '.join(str(o['id']) for o in deleted)}"
        )
    if skipped_dry_run:
        lines.append(
            f"نامزدهایی که به‌دلیل حالت خشک حذف نشدند: {', '.join(map(str, skipped_dry_run))}"
        )
    if skipped_active:
        lines.append(f"محافظت‌شده چون کاربرشان در جریان ارسال فیش است: {', '.join(map(str, skipped_active))}")

    try:
        await context.bot.send_message(chat_id=GROUP_ID, text="\n".join(lines))
    except Exception as exc:
        logger.error("ارسال گزارش پاک‌سازی به گروه ناموفق بود: %s: %s", type(exc).__name__, exc)


# ---------------------------------------------------------------------------
# مهلت پرداخت و پاک‌سازی سبدهای رهاشده (بدون دست‌زدن به سفارش/پرداخت واقعی)
# ---------------------------------------------------------------------------

PAYMENT_PROMPT_TIMEOUT_SECONDS = 60 * 60
ABANDONED_DRAFT_TTL_SECONDS = 7 * 24 * 60 * 60
CHECKOUT_RESUME_CALLBACK = "checkout_resume"


async def checkout_draft_maintenance(context):
    """انقضای مهلت فیش و حذف محدود سبدهای بدون رسید پس از ۷ روز عدم بازگشت."""
    now = datetime.now().timestamp()
    try:
        user_data_map = context.application.user_data
    except Exception:
        logger.exception("خواندن user_data برای مدیریت پیش‌فاکتور ناموفق بود")
        return

    for user_id, data in list(user_data_map.items()):
        if not isinstance(data, dict):
            continue
        cart = data.get("cart")
        checkout = data.get("checkout")
        if not isinstance(cart, list) or not cart or not isinstance(checkout, dict):
            continue

        # اگر رسید قبلاً سفارش واقعی ساخته، این سبد دیگر پیش‌فاکتور نیست و محافظت می‌شود.
        if data.get("receipt_order_id") is not None:
            continue
        processing_at = float(data.get("receipt_processing_at") or 0)
        if processing_at and now - processing_at < 300:
            continue

        last_activity = float(data.get("draft_last_activity_at") or data.get("draft_created_at") or 0)
        if last_activity and now - last_activity >= ABANDONED_DRAFT_TTL_SECONDS:
            for key in (
                "order", "cart", "checkout", "receipt_processing_at", "payment_prompt_started_at",
                "payment_prompt_expires_at", "payment_prompt_expired",
                "payment_prompt_notified", "payment_prompt_expiry_tracked",
                "payment_prompt_cycle", "draft_created_at", "draft_last_activity_at",
            ):
                data.pop(key, None)
            logger.info("سبد پرداخت‌نشده کاربر %s پس از ۷ روز عدم بازگشت پاک شد", user_id)
            try:
                await context.bot.send_message(
                    chat_id=user_id,
                    text="سبد سفارش قبلی به‌دلیل ۷ روز عدم بازگشت پاک شد. برای شروع سفارش جدید /start را بفرستید.",
                )
            except Exception as exc:
                logger.warning("اطلاع‌رسانی پاک‌سازی سبد کاربر %s ناموفق بود: %s", user_id, exc)
            continue

        expires_at = data.get("payment_prompt_expires_at")
        if not expires_at or now < float(expires_at) or data.get("payment_prompt_notified"):
            continue

        data["payment_prompt_expired"] = True
        if not data.get("payment_prompt_expiry_tracked"):
            try:
                from database import record_analytics_event
                base_session = data.get("analytics_session_id") or str(user_id)
                session_id = base_session
                for index, item in enumerate(cart):
                    if not isinstance(item, dict):
                        continue
                    item_type = item.get("type")
                    section = ("exam" if item_type == "exam" else
                               "booklet" if item_type in ("jozve", "nazari") else
                               "custom" if item_type == "custom" else "other")
                    record_analytics_event(
                        telegram_id=user_id, session_id=session_id,
                        event_type="payment_prompt_expired", section=section,
                        teacher=item.get("teacher"), provider=item.get("provider"),
                        grade=item.get("grade"), subject=item.get("subject"),
                        item_key=item.get("exam_date") or item.get("chapter") or item.get("file_name"),
                        item_id=item.get("exam_id"), item_index=index,
                        amount=item.get("price") or 0,
                    )
            except Exception:
                logger.exception("ثبت رویداد انقضای پرداخت کاربر %s ناموفق بود", user_id)
            finally:
                # خطای ارسال اعلان نباید باعث ثبت چندبارهٔ رویداد انقضا شود.
                data["payment_prompt_expiry_tracked"] = True

        cycle = int(data.get("payment_prompt_cycle") or 0)
        try:
            claimed = claim_checkout_reminder(int(user_id), cycle)
        except Exception:
            logger.exception("ثبت ادعای یادآوری پرداخت برای کاربر %s ناموفق بود", user_id)
            continue
        if not claimed:
            # رکورد پایدار نشان می‌دهد این چرخه قبلاً برای ارسال یادآوری claim شده است.
            data["payment_prompt_notified"] = True
            continue

        # قبل از تماس با Telegram علامت را در حافظه پایدار ربات هم فعال می‌کنیم.
        # جدول SQLite مانع ارسال تکراری پس از restart یا اجرای مجدد JobQueue می‌شود.
        data["payment_prompt_notified"] = True
        try:
            from telegram import InlineKeyboardButton, InlineKeyboardMarkup
            await context.bot.send_message(
                chat_id=user_id,
                text="⏰ مهلت ۶۰ دقیقه‌ای ارسال فیش این سفارش تمام شد. اگر هنوز قصد تکمیل سفارش را دارید، می‌توانید سبد قبلی را ادامه دهید.",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        "ادامه سفارش قبلی",
                        callback_data=f"{CHECKOUT_RESUME_CALLBACK}:{cycle}",
                    ),
                    InlineKeyboardButton(
                        "لغو سفارش",
                        callback_data=f"checkout_cancel:{cycle}",
                    ),
                ]]),
            )
        except Exception as exc:
            # اگر Telegram خطا برگرداند، claim آزاد می‌شود تا اجرای بعدی job
            # بتواند دوباره تلاش کند. پس از ارسال موفق، claim در SQLite باقی می‌ماند.
            data["payment_prompt_notified"] = False
            try:
                release_checkout_reminder(int(user_id), cycle)
            except Exception:
                logger.exception("آزادسازی claim یادآوری پرداخت برای کاربر %s ناموفق بود", user_id)
            logger.warning("ارسال یادآوری پرداخت به کاربر %s ناموفق بود؛ تلاش بعدی انجام می‌شود: %s", user_id, exc)
