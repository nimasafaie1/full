import asyncio
import logging
import os
import pickle
import re
import shutil
import socket
from datetime import time

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ConversationHandler,
    MessageHandler,
    TypeHandler,
    filters,
)
from telegram.request import HTTPXRequest

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)

# کنسول ویندوز به‌صورت پیش‌فرض cp1252 است و چاپ متن فارسی/ایموجی باعث
# UnicodeEncodeError و کرش شدن ربات می‌شد. خروجی را به UTF-8 تغییر می‌دهیم.
import sys as _sys

for _stream in (_sys.stdout, _sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError, OSError):
        pass

from config import BOT_TOKEN, GROUP_ID, EXAM_CHANNEL_ID, DROP_PENDING_UPDATES, PERSISTENCE_FILE
from database import create_tables
from prices import TEACHERS
from keyboards import teacher_label, CUSTOM_FILE_BUTTON, EXAMS_BUTTON, RESTART_BUTTON, PRINT_PENDING_FILE_BUTTON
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
from handlers import (
    start,
    restart_order,
    get_name,
    start_order_flow,
    error_handler,
    choose_grade,
    choose_chapter,
    choose_color,
    choose_nazari_grade,
    choose_nazari_booklet,
    choose_koushki_booklet,
    choose_koushki_booklet_color,
    choose_add_more,
    receive_file,
    choose_file_option,
    choose_binding,
    choose_delivery,
    choose_delivery_location,
    receive_address,
    receive_phone,
    receive_receipt,
    resume_checkout,
    cancel_incomplete_checkout,
    cancel,
    handle_group_confirmation,
    handle_payment_callback,
    handle_fulfillment_callback,
    start_resubmission,
    receive_resubmitted_receipt,
    GROUP_CONFIRM_COMMANDS,
    cmd_orders,
    cmd_exam_list,
    cmd_my_orders,
    cmd_notify_available,
    cmd_stats,
    cmd_analytics,
    choose_exam_provider,
    choose_exam_subject,
    choose_exam_grade,
    choose_exam_date,
    choose_exam_action,
    start_exam_print_from_inline,
    start_pending_exam_print,
    channel_exam_print_entry,
    attach_exam_print_button_to_channel_post,
    choose_exam_answer_include,
    choose_exam_quantity,
    receive_exam_quantity_custom,
    start_special_pdf_collection_print,
    receive_special_collection_quantity,
    cmd_add_special_pdf_collection,
    receive_special_collection_metadata,
    receive_special_collection_file,
    cancel_special_pdf_collection,
    choose_exam_maz_type,
    choose_exam_maz_field,
    choose_exam_maz_grade,
    choose_exam_kheili_grade,
    choose_exam_kheili_field,
    choose_konkur_type,
    choose_konkur_year,
    choose_konkur_session,
    choose_konkur_subject,
    choose_konkur_action,
    choose_final_exam_archive,
    choose_exam_ahram_grade,
    cmd_add_exam,
    admin_cancel_exam,
    admin_choose_provider,
    admin_choose_grade,
    admin_choose_subject,
    admin_receive_date,
    admin_receive_question_file,
    admin_receive_answer_file,
    cmd_add_booklet,
    admin_cancel_booklet,
    admin_choose_booklet_teacher,
    admin_choose_booklet_subject,
    admin_choose_booklet_grade,
    admin_choose_booklet_chapter,
    admin_receive_booklet_title,
    admin_choose_booklet_versions,
    admin_receive_booklet_price,
    start_emami_chemistry_print,
    cmd_start_emami_chemistry_upload,
    admin_receive_emami_chemistry_file,
    admin_cancel_emami_chemistry_upload,
)
from jobs import (
    daily_backup,
    daily_report,
    check_unconfirmed_payments,
    cleanup_orphan_orders,
    checkout_draft_maintenance,
)




# ---------------------------------------------------------------------------
# Workaround: принудительно используем IPv4 для DNS-разрешения غیرهمزمان
#
# مشکل: وقتی ربات از طریق asyncio/httpx به api.telegram.org متصل می‌شود،
# DNS ممکن است هم IPv4 و هم IPv6 برگرداند. آدرس IPv6 اغلب از طریق VPN
# قابل مسیریابی نیست و باعث httpx.ConnectError می‌شود.
# درخواست‌های همزمان (httpx.get مستقیم) کار می‌کند، چون مسیر DNS متفاوتی دارند.
#
# راه‌حل: asyncio.BaseEventLoop.getaddrinfo را پچ می‌کنیم تا فقط از
# family=AF_INET (IPv4) استفاده کند. این فقط روی فرآیند فعلی پایتون اعمال
# می‌شود و تنظیمات سراسری شبکهٔ ویندوز را تغییر نمی‌دهد.
# ---------------------------------------------------------------------------

_original_loop_getaddrinfo = asyncio.BaseEventLoop.getaddrinfo


async def _ipv4_getaddrinfo(self, host, port, *, family=0, type=0, proto=0, flags=0):
    return await _original_loop_getaddrinfo(
        self, host, port, family=socket.AF_INET, type=type, proto=proto, flags=flags
    )


asyncio.BaseEventLoop.getaddrinfo = _ipv4_getaddrinfo


builder = Application.builder().token(BOT_TOKEN)

# --------------------------------------------------------------------------
# حافظه‌ی دائمی: وضعیت مکالمه‌ها روی دیسک ذخیره میشه، پس اگه ربات ری‌استارت
# بشه (کرش، آپدیت، قطعی برق)، مشتری‌هایی که وسط سفارش بودن از همون‌جا ادامه
# می‌دن، نه از اول.
# --------------------------------------------------------------------------
try:
    from telegram.ext import PicklePersistence
    persistence = PicklePersistence(filepath=PERSISTENCE_FILE, update_interval=5)
    builder = builder.persistence(persistence)
    HAS_PERSISTENCE = True
except ImportError as exc:
    # Persistent user_data is required for safe checkout continuation and
    # one-time reminder semantics; silently running without it is unsafe.
    raise RuntimeError(
        "PicklePersistence is required. Install the declared python-telegram-bot dependency."
    ) from exc

app = builder.build()


async def log_incoming_update(update, context):
    """ثبت دریافت آپدیت بدون ذخیره متن پیام یا اطلاعات شخصی کاربر."""
    message = getattr(update, "effective_message", None)
    chat = getattr(update, "effective_chat", None)
    logger.info(
        "TELEGRAM_UPDATE_RECEIVED update_id=%s message_id=%s chat_type=%s chat_id=%s",
        getattr(update, "update_id", None),
        getattr(message, "message_id", None),
        getattr(chat, "type", None),
        getattr(chat, "id", None),
    )


# گروه منفی فقط برای مشاهده‌ی ورود آپدیت است و پردازش عادی گروه‌های بعدی را متوقف نمی‌کند.
app.add_handler(TypeHandler(Update, log_incoming_update), group=-1)

async def reply_to_unhandled_private_text(update, context):
    """هیچ متن خصوصیِ بی‌هندلر نباید بی‌پاسخ بماند."""
    message = getattr(update, "effective_message", None)
    if message is not None:
        await message.reply_text(
            "متوجه این پیام نشدم. لطفاً از دکمه‌های منو استفاده کنید یا /start را بفرستید."
        )



# ---------------------------------------------------------------------------
# مدیریت مراحل تحویل با ریپلای متنی؛ بررسی اولیه پرداخت با دکمه‌های خود پیام فیش
# ---------------------------------------------------------------------------
#
# چرا این هندلر باید *اول* ثبت شود؟
#
# در PTB، در هر گروه هندلر فقط اولین هندلری که پیام را بگیرد اجرا می‌شود و
# بقیه‌ی هندلرهای همان گروه دیده نمی‌شوند. هر سه ConversationHandler پروژه
# (order_conv، admin_exam_conv و admin_booklet_conv) در وضعیت‌های میانی خود
# هر پیام متنیِ گروه را می‌گیرند (فیلترشان filters.TEXT است).
#
# نتیجه: اگر ادمین همان لحظه داخل یکی از آن گفتگوها (مثلاً در حال ثبت آزمون با
# /addexam یا ثبت جزوه با /booklet) باشد، پیامِ «تایید» روی پیام رسید، توسط همان
# گفتگو بلعیده می‌شد و سفارش هرگز تأیید نمی‌شد؛ بدون هیچ پیام خطایی برای ادمین.
# ثبت این هندلر پیش از ConversationHandlerها این اولویت را تضمین می‌کند.
#
# چرا فیلتر روی متنِ دقیقِ دستورها می‌چسبد؟
#
# چون این هندلر حالا زودتر از همه ثبت می‌شود، نباید پیام‌های متنیِ عادی گروه را
# هم ببلعد (مثلاً نام استاد در جریان /booklet). پس فیلتر فقط پیام‌هایی را
# قبول می‌کند که دقیقاً یکی از دستورهای تأیید باشند. فهرست دستورها از
# handlers.GROUP_CONFIRM_COMMANDS می‌آید تا فیلتر و منطقِ هندلر یکی بمانند.
group_confirm_regex = re.compile(
    r"^\s*(?:%s)\s*$" % "|".join(re.escape(cmd) for cmd in GROUP_CONFIRM_COMMANDS)
)

app.add_handler(
    MessageHandler(
        filters.Chat(chat_id=GROUP_ID)
        & filters.REPLY
        & filters.TEXT
        & filters.Regex(group_confirm_regex),
        handle_group_confirmation,
    )
)

# callbackهای مدیریت پرداخت باید پیش از ConversationHandlerها ثبت شوند.
app.add_handler(CallbackQueryHandler(handle_payment_callback, pattern=r"^pay:"))
app.add_handler(CallbackQueryHandler(handle_fulfillment_callback, pattern=r"^fulfill:"))

# ---------------------------------------------------------------------------
# ثبت‌نام کاربر جدید
# ---------------------------------------------------------------------------
registration_conv = ConversationHandler(
    entry_points=[CommandHandler("start", start)],
    states={
        NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)]
    },
    fallbacks=[CommandHandler("start", start)],
    name="registration_conv",
    persistent=HAS_PERSISTENCE,
)
# ---------------------------------------------------------------------------
# سفارش (جزوه آماده یا جزوه دلخواه) تا پرداخت
#
# نکته: ورودی‌های این گفتگو فقط چت خصوصی (PM با ربات) فعال هستند.
# گروه مخصوص دستورهای ادمین (/booklet، /addexam، ...) و تایید پرداخت است؛
# بدون این فیلتر، هنگامی که ادمین داخل گروه در جریان /booklet دکمه‌ی یکی
# از اساتید را می‌زند، نقطه‌ی ورود order_conv (که زودتر ثبت شده و فیلتر
# چت ندارد) آن پیام را می‌رباید و مکالمه‌ی ثبت جزوه خراب می‌شود.
# ---------------------------------------------------------------------------
teacher_regex = "^(" + "|".join(re.escape(teacher_label(t)) for t in TEACHERS) + ")$"

order_conv = ConversationHandler(
    entry_points=[
        MessageHandler(
            filters.ChatType.PRIVATE & filters.Regex(f"^{re.escape(RESTART_BUTTON)}$"),
            restart_order,
        ),
        MessageHandler(
            filters.ChatType.PRIVATE & filters.Regex(f"^{re.escape(PRINT_PENDING_FILE_BUTTON)}$"),
            start_pending_exam_print,
        ),
        MessageHandler(filters.ChatType.PRIVATE & filters.Regex(teacher_regex), start_order_flow),
        MessageHandler(filters.ChatType.PRIVATE & filters.Regex(f"^{re.escape(CUSTOM_FILE_BUTTON)}$"), start_order_flow),
        MessageHandler(filters.ChatType.PRIVATE & filters.Regex(f"^{re.escape(EXAMS_BUTTON)}$"), start_order_flow),
    ],
    states={
        CHOOSING_GRADE: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_grade)],
        CHOOSING_CHAPTER: [
            CallbackQueryHandler(start_emami_chemistry_print, pattern=r"^print_emami_chemistry:\d+$"),
            CallbackQueryHandler(start_special_pdf_collection_print, pattern=r"^print_collection:\d+$"),
            MessageHandler(filters.TEXT & ~filters.COMMAND, choose_chapter),
        ],
        WAITING_COLLECTION_QUANTITY: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, receive_special_collection_quantity)
        ],
        CHOOSING_COLOR: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_color)],
        CHOOSING_NAZARI_GRADE: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_nazari_grade)],
        CHOOSING_NAZARI_BOOKLET: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_nazari_booklet)],
        CHOOSING_KOUSHKI_BOOKLET: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_koushki_booklet)],
        CHOOSING_KOUSHKI_COLOR: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_koushki_booklet_color)],
        CHOOSING_ADD_MORE: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_add_more)],
        ORDER_ENTRY: [MessageHandler(filters.TEXT & ~filters.COMMAND, start_order_flow)],

        WAITING_FILE: [MessageHandler(filters.ALL & ~filters.COMMAND, receive_file)],
        CHOOSING_FILE_OPTION: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_file_option)],
        CHOOSING_BINDING: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_binding)],

        CHOOSING_EXAM_PROVIDER: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_exam_provider)],
        CHOOSING_EXAM_SUBJECT: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_exam_subject)],
        CHOOSING_EXAM_GRADE: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_exam_grade)],
        CHOOSING_EXAM_DATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_exam_date)],
        CHOOSING_EXAM_ACTION: [
            CallbackQueryHandler(start_exam_print_from_inline, pattern=r"^print_exam:\d+$"),
            MessageHandler(filters.TEXT & ~filters.COMMAND, choose_exam_action),
        ],
        CHOOSING_EXAM_ANSWER_INCLUDE: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_exam_answer_include)],
        CHOOSING_EXAM_QUANTITY: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_exam_quantity)],
        WAITING_EXAM_QUANTITY_CUSTOM: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_exam_quantity_custom)],

        CHOOSING_EXAM_MAZ_TYPE: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_exam_maz_type)],
        CHOOSING_EXAM_MAZ_FIELD: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_exam_maz_field)],
        CHOOSING_EXAM_MAZ_GRADE: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_exam_maz_grade)],

        CHOOSING_EXAM_KHEILI_GRADE: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_exam_kheili_grade)],
        CHOOSING_EXAM_KHEILI_FIELD: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_exam_kheili_field)],

        CHOOSING_KONKUR_TYPE: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_konkur_type)],
        CHOOSING_KONKUR_YEAR: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_konkur_year)],
        CHOOSING_KONKUR_SESSION: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_konkur_session)],
        CHOOSING_KONKUR_SUBJECT: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_konkur_subject)],
        CHOOSING_KONKUR_ACTION: [
            CallbackQueryHandler(start_exam_print_from_inline, pattern=r"^print_exam:\d+$"),
            MessageHandler(filters.TEXT & ~filters.COMMAND, choose_konkur_action),
        ],

        CHOOSING_EXAM_FINAL_ARCHIVE: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_final_exam_archive)],

        CHOOSING_EXAM_AHRAM_GRADE: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_exam_ahram_grade)],

        CHOOSING_DELIVERY: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_delivery)],
        CHOOSING_DELIVERY_LOCATION: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_delivery_location)],
        WAITING_ADDRESS: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_address)],
        WAITING_PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_phone)],
        WAITING_RECEIPT: [
            MessageHandler(filters.ALL & ~filters.COMMAND, receive_receipt),
        ],
    },
    fallbacks=[
        CommandHandler("start", restart_order),
        CommandHandler("cancel", cancel),
        MessageHandler(
            filters.ChatType.PRIVATE & filters.Regex(f"^{re.escape(RESTART_BUTTON)}$"),
            restart_order,
        ),
    ],
    name="order_conv",
    persistent=HAS_PERSISTENCE,
)
# دکمهٔ ادامهٔ سبد باید مستقل از وضعیت ConversationHandler کار کند؛
# چون پس از ری‌استارت/پاک‌سازی وضعیت مکالمه ممکن است دیگر WAITING_RECEIPT فعال نباشد.
# این هندلر باید قبل از order_conv ثبت شود تا callback در هر دو حالت دریافت شود.
app.add_handler(
    CallbackQueryHandler(resume_checkout, pattern=r"^checkout_resume(?::\d+)?$")
)

# لغو امن پیش‌فاکتور منقضی؛ مستقل از سفارش‌ها و پرداخت‌های ثبت‌شده.
app.add_handler(
    CallbackQueryHandler(
        cancel_incomplete_checkout,
        pattern=r"^checkout_cancel(?::\d+|_(?:confirm|keep):\d+)$",
    )
)

# دکمه کانال آزمون باید پیش از ConversationHandler خصوصی دریافت شود.
app.add_handler(
    CallbackQueryHandler(channel_exam_print_entry, pattern=r"^channel_print_exam:\d+$")
)
if EXAM_CHANNEL_ID:
    app.add_handler(
        MessageHandler(
            filters.Chat(chat_id=EXAM_CHANNEL_ID) & filters.Document.ALL,
            attach_exam_print_button_to_channel_post,
        )
    )

app.add_handler(order_conv)

# مسیر مستقل ارسال مجدد فیش؛ فقط با دکمه‌ای که پس از رد فیش برای همان مشتری
# فرستاده می‌شود آغاز خواهد شد. این مسیر هیچ سفارش جدیدی ایجاد نمی‌کند.
resubmit_conv = ConversationHandler(
    entry_points=[CallbackQueryHandler(start_resubmission, pattern=r"^resubmit:")],
    states={
        WAITING_RESUBMITTED_RECEIPT: [MessageHandler(filters.ALL & ~filters.COMMAND, receive_resubmitted_receipt)],
    },
    fallbacks=[
        CommandHandler("start", restart_order),
        CommandHandler("cancel", cancel),
        MessageHandler(
            filters.ChatType.PRIVATE & filters.Regex(f"^{re.escape(RESTART_BUTTON)}$"),
            restart_order,
        ),
    ],
    name="resubmit_conv",
    persistent=HAS_PERSISTENCE,
)
app.add_handler(resubmit_conv)

# registration_conv بعد از order/resubmit ثبت می‌شود تا /start در گفتگوی
# فعال ابتدا به fallback همان گفتگو برسد و state قبلی را واقعاً خاتمه دهد.
app.add_handler(registration_conv)


# ---------------------------------------------------------------------------
# ثبت آزمون جدید توسط ادمین — داخل گروه و فقط برای ADMIN_IDS: /addexam
#
# نکته‌ی امنیتی: فیلترِ Chat فقط مشخص می‌کند دستور از کدام گروه پذیرفته شود.
# مجوز واقعی بر اساس Telegram user ID و در خودِ هندلر بررسی می‌شود
# (handlers._require_admin). این کار عمداً انجام شده تا کاربر غیرادمین به‌جای
# سکوت، پیام مناسب دریافت کند و هیچ اطلاعاتی افشا نشود.
# ============================ ترتیب اصلاح‌شده ============================
admin_exam_conv = ConversationHandler(
    entry_points=[
        CommandHandler("addexam", cmd_add_exam, filters=filters.Chat(chat_id=GROUP_ID))
    ],
    states={
        ADMIN_EXAM_PROVIDER: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_choose_provider)],
        ADMIN_EXAM_GRADE: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_choose_grade)],
        ADMIN_EXAM_SUBJECT: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_choose_subject)],
        ADMIN_EXAM_DATE: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_receive_date)],
        ADMIN_EXAM_QUESTION_FILE: [MessageHandler(filters.ALL & ~filters.COMMAND, admin_receive_question_file)],
        ADMIN_EXAM_ANSWER_FILE: [MessageHandler(filters.ALL & ~filters.COMMAND, admin_receive_answer_file)],
    },
    fallbacks=[CommandHandler("cancel", admin_cancel_exam)],
    name="admin_exam_conv",
    persistent=HAS_PERSISTENCE,
)
app.add_handler(admin_exam_conv)


# ---------------------------------------------------------------------------
# ثبت جزوه جدید توسط ادمین — داخل گروه و فقط برای ADMIN_IDS: /booklet
# ---------------------------------------------------------------------------
admin_booklet_conv = ConversationHandler(
    entry_points=[
        CommandHandler("booklet", cmd_add_booklet, filters=filters.Chat(chat_id=GROUP_ID))
    ],
    states={
        ADMIN_BOOKLET_TEACHER: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_choose_booklet_teacher)],
        ADMIN_BOOKLET_SUBJECT: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_choose_booklet_subject)],
        ADMIN_BOOKLET_GRADE: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_choose_booklet_grade)],
        ADMIN_BOOKLET_CHAPTER: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_choose_booklet_chapter)],
        ADMIN_BOOKLET_TITLE: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_receive_booklet_title)],
        ADMIN_BOOKLET_VERSIONS: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_choose_booklet_versions)],
    },
    fallbacks=[CommandHandler("cancel", admin_cancel_booklet)],
    name="admin_booklet_conv",
    persistent=HAS_PERSISTENCE,
)
app.add_handler(admin_booklet_conv)

# بارگذاری مستقل فایل مجموعه سوالات نهایی شیمی فصل اول پایه دوازدهم — فقط ادمین.
emami_collection_conv = ConversationHandler(
    entry_points=[
        CommandHandler(
            "emami_chemistry_upload",
            cmd_start_emami_chemistry_upload,
            filters=filters.Chat(chat_id=GROUP_ID),
        )
    ],
    states={
        ADMIN_EMAMI_CHEMISTRY_FILE: [
            MessageHandler(filters.ALL & ~filters.COMMAND, admin_receive_emami_chemistry_file)
        ],
    },
    fallbacks=[CommandHandler("cancel", admin_cancel_emami_chemistry_upload)],
    name="emami_collection_conv",
    persistent=HAS_PERSISTENCE,
)
app.add_handler(emami_collection_conv)

# ثبت مجموعه‌های PDF ویژه — مستقل از دستور /booklet و جزوه‌های معمولی.
special_collection_conv = ConversationHandler(
    entry_points=[
        CommandHandler(
            "addcollection",
            cmd_add_special_pdf_collection,
            filters=filters.Chat(chat_id=GROUP_ID),
        )
    ],
    states={
        ADMIN_SPECIAL_COLLECTION_METADATA: [
            MessageHandler(filters.TEXT & ~filters.COMMAND, receive_special_collection_metadata)
        ],
        ADMIN_SPECIAL_COLLECTION_FILE: [
            MessageHandler(filters.ALL & ~filters.COMMAND, receive_special_collection_file)
        ],
    },
    fallbacks=[CommandHandler("cancel", cancel_special_pdf_collection)],
    name="special_collection_conv",
    persistent=HAS_PERSISTENCE,
)
app.add_handler(special_collection_conv)

# آخرین لایه‌ی محافظ: متن خصوصی‌ای که هیچ مکالمه‌ای آن را مصرف نکرده،
# پاسخ راهنما می‌گیرد؛ این هندلر پیام‌های معتبر و دستورات را نمی‌رباید.
app.add_handler(
    MessageHandler(
        filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND,
        reply_to_unhandled_private_text,
    )
)

# /cancel باید بیرون از مکالمه فعال هم پاسخ داشته باشد؛ مکالمه‌های فعال
# ابتدا fallback اختصاصی خودشان را دریافت می‌کنند.
app.add_handler(CommandHandler("cancel", cancel))


# ---------------------------------------------------------------------------
# پاک‌سازی خودکار conversation های گیرکرده در حافظه‌ی دائمی
#
# ریشه‌ی مشکل: اگر هندلری در یک ConversationHandler مقداری برگرداند که آن
# ConversationHandler هیچ هندلری برایش ندارد (مثلاً order_conv که حالت NAME=1
# registration را برمی‌گرداند)، آن کاربر برای همیشه در آن مرحله گیر می‌کند و
# هیچ پیامی هم جواب نمی‌گیرد.
#
# این تابع فقط وضعیت‌هایی را حذف می‌کند که «نامعتبر» هستند؛ وضعیت‌های معتبر
# (مثلاً WAITING_RECEIPT برای سفارش در جریان) و user_data (سبد، checkout)
# دست‌نخورده می‌مانند تا اطلاعات سفارش واقعی از دست نرود.
# ---------------------------------------------------------------------------

def sanitize_pickled_conversations(conversations: dict, allowed_states: dict,
                                   user_data: dict = None):
    """
    ورودی: conversations (همان دیکشنری داخل pickle) و نگاشت نام گفتگو -> حالت‌های مجاز.

    خروجی: (conversations پاک‌شده, فهرست کلیدهای حذف‌شده)
    """
    cleaned = {}
    removed = []

    for name, entries in conversations.items():
        if not isinstance(entries, dict):
            cleaned[name] = entries
            continue

        allowed = allowed_states.get(name)
        if allowed is None:
            # گفتگویی که اصلاً در برنامه ثبت نشده (مثلاً نسخه‌ی قدیمی‌تر ربات)
            cleaned[name] = {}
            removed.extend((name, key, state) for key, state in entries.items())
            continue

        kept = {}
        for key, state in entries.items():
            if state in allowed:
                kept[key] = state
            else:
                removed.append((name, key, state))
        cleaned[name] = kept

    # user_data اصلاً دست نمی‌خورد؛ این فقط برای اطمینان و برای تست است.
    if user_data is not None:
        assert isinstance(user_data, dict)

    return cleaned, removed


def sanitize_persistence_file(filepath, allowed_states, backup_suffix="_pre_repair"):
    """
    فایل pickle حافظه‌ی دائمی را می‌خواند، conversation های نامعتبر را حذف می‌کند
    و در صورت تغییر، از نسخه‌ی اصلی یک بک‌آپ می‌گیرد.

    هیچ خطایی نباید اجرای ربات را متوقف کند.
    """
    # در PTB 22.8 مقدار پیش‌فرض single_file=True است؛ همه داده‌ها از جمله
    # conversations در یک pickle و زیر کلید conversations ذخیره می‌شوند.
    if not os.path.exists(filepath):
        return []

    try:
        with open(filepath, "rb") as fh:
            data = pickle.load(fh)
    except Exception as exc:
        print(f"⚠️ خواندن حافظه‌ی دائمی ناموفق بود (نادیده گرفته شد): {type(exc).__name__}")
        return []

    if not isinstance(data, dict) or not isinstance(data.get("conversations"), dict):
        return []

    cleaned, removed = sanitize_pickled_conversations(
        data["conversations"], allowed_states, user_data=data.get("user_data")
    )

    if not removed:
        return []

    data["conversations"] = cleaned

    backup = f"{filepath}{backup_suffix}.bak"
    try:
        shutil.copy2(filepath, backup)
    except OSError as exc:
        print(f"⚠️ بک‌آپ گرفتن از حافظه‌ی دائمی ناموفق بود: {type(exc).__name__}")
        return []

    try:
        temporary_path = f"{filepath}.tmp"
        with open(temporary_path, "wb") as fh:
            pickle.dump(data, fh, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(temporary_path, filepath)
    except Exception as exc:
        print(f"⚠️ ذخیره‌ی حافظه‌ی دائمی ناموفق بود: {type(exc).__name__}")
        return []
    for name, key, state in removed:
        user_part = key[-1] if isinstance(key, tuple) and key else "?"
        print(f"🧹 conversation گیرکرده پاک شد: {name} | user={user_part} | state={state}")

    return removed


def _collect_allowed_states() -> dict:
    """حالت‌های معتبر هر ConversationHandler را از خودِ هندلرها استخراج می‌کند."""
    return {
        "registration_conv": set(registration_conv.states.keys()),
        "order_conv": set(order_conv.states.keys()) | {ORDER_ENTRY},
        "resubmit_conv": set(resubmit_conv.states.keys()),
        "admin_exam_conv": set(admin_exam_conv.states.keys()),
        "admin_booklet_conv": set(admin_booklet_conv.states.keys()),
        "emami_collection_conv": set(emami_collection_conv.states.keys()),
        "special_collection_conv": set(special_collection_conv.states.keys()),
    }


# پیش از ساخت اپلیکیشن، حافظه‌ی دائمی از conversation های نامعتبر پاک می‌شود.
# حالت‌های معتبر (سفارش در جریان، در انتظار فیش) حذف نمی‌شوند.
if os.path.exists(PERSISTENCE_FILE):
    sanitize_persistence_file(PERSISTENCE_FILE, _collect_allowed_states())


# ---------------------------------------------------------------------------
# گزارش سفارش‌های یک روز — داخل گروه و فقط برای ADMIN_IDS
# /orders یا /orders 2026-07-26
# مجوز بر اساس Telegram user ID در handlers.cmd_orders بررسی می‌شود.
# ---------------------------------------------------------------------------
app.add_handler(
    CommandHandler("orders", cmd_orders, filters=filters.Chat(chat_id=GROUP_ID))
)

# ---------------------------------------------------------------------------
# لیست/خلاصه‌ی آزمون‌های ثبت‌شده — فقط داخل گروه: /examlist
# ---------------------------------------------------------------------------
app.add_handler(
    CommandHandler("examlist", cmd_exam_list, filters=filters.Chat(chat_id=GROUP_ID))
)

# ---------------------------------------------------------------------------
# پیگیری سفارش توسط خود مشتری — /myorders (توی چت خصوصی با ربات)
# ---------------------------------------------------------------------------
app.add_handler(CommandHandler("myorders", cmd_my_orders))

# ---------------------------------------------------------------------------
# اطلاع‌رسانی وقتی یه فصل قفل‌شده باز میشه — داخل گروه و فقط برای ADMIN_IDS
# /notify_available <استاد> <پایه> <فصل>
# مجوز بر اساس Telegram user ID در handlers.cmd_notify_available بررسی می‌شود.
# ---------------------------------------------------------------------------
app.add_handler(
    CommandHandler("notify_available", cmd_notify_available, filters=filters.Chat(chat_id=GROUP_ID))
)

# ---------------------------------------------------------------------------
# آمار ربات — فقط برای مالک ربات: /stats
# مجوز بر اساس Telegram user ID در handlers._require_owner بررسی می‌شود.
# ---------------------------------------------------------------------------
app.add_handler(CommandHandler("stats", cmd_stats))

# گزارش تحلیلی رفتار مشتری، انتخاب‌ها و فروش — فقط برای مالک: /analytics [days]
app.add_handler(CommandHandler("analytics", cmd_analytics))


# ---------------------------------------------------------------------------
# error handler سراسری
#
# هر استثنای مدیریت‌نشده‌ای اینجا می‌آید: کاربر یک پیام فارسیِ ساده می‌گیرد
# (بدون traceback و بدون جزئیات فنی) و جزئیات کامل فقط در لاگ سرور ثبت می‌شود.
# ---------------------------------------------------------------------------
app.add_error_handler(error_handler)


# ---------------------------------------------------------------------------
# جاب‌های زمان‌بندی‌شده
# نکته: ساعت‌ها بر اساس UTC هستن. تهران UTC+3:30 هست، پس مثلاً برای اجرا
# ساعت ۲۳:۵۹ به وقت تهران، باید عدد ساعت رو ۳٫۵ ساعت عقب‌تر (۲۰:۲۹ UTC) بذاری.
# ---------------------------------------------------------------------------
if app.job_queue is not None:
    # بک‌آپ روزانه‌ی دیتابیس — ساعت ۲۰:۲۹ UTC (= ۲۳:۵۹ به وقت تهران)
    app.job_queue.run_daily(daily_backup, time=time(hour=20, minute=29))

    # گزارش فروش پایان روز — همون موقع، چند دقیقه بعد از بک‌آپ
    app.job_queue.run_daily(daily_report, time=time(hour=20, minute=30))

    # چک کردن پرداخت‌های تاییدنشده — هر ۳۰ دقیقه یک‌بار
    app.job_queue.run_repeating(check_unconfirmed_payments, interval=1800, first=60)

    # پاک‌سازی سفارش‌های یتیم — هر ۶ ساعت، اولین اجرا ۵ دقیقه بعد از بالا آمدن ربات.
    # فقط سفارش‌های «پوسته‌ی خالی»: بدون پرداخت، بدون آیتم، بدون اطلاعات مشتری،
    # قدیمی‌تر از ۷۲ ساعت. سفارش‌های ۲ و ۳ هرگز حذف نمی‌شوند.
    # توجه: به‌صورت پیش‌فرض در حالت dry-run است (ORPHAN_CLEANUP_DRY_RUN).
    app.job_queue.run_repeating(cleanup_orphan_orders, interval=6 * 3600, first=300)

    # مهلت ۶۰ دقیقه‌ای فیش و پاک‌سازی سبدهای بدون رسید پس از ۷ روز.
    # فقط user_data مربوط به پیش‌فاکتور بررسی می‌شود؛ سفارش/پرداخت واقعی حذف نمی‌شود.
    app.job_queue.run_repeating(checkout_draft_maintenance, interval=60, first=10)
else:
    print(
        "⚠️ JobQueue در دسترس نیست — برای فعال شدن بک‌آپ خودکار/گزارش روزانه/"
        "یادآوری پرداخت/پاک‌سازی سفارش‌های یتیم، این رو نصب کن:\n"
        "   pip install \"python-telegram-bot[job-queue]\""
    )


async def log_conversation_state_after_update(update, context):
    """ثبت وضعیت مکالمه‌ها پس از پردازش آپدیت، بدون شناسه یا متن کاربر."""
    active = []
    for handler in (
        registration_conv,
        order_conv,
        resubmit_conv,
        admin_exam_conv,
        admin_booklet_conv,
        emami_collection_conv,
    ):
        states = list(getattr(handler, "_conversations", {}).values())
        if states:
            active.append(f"{handler.name}={states}")
    logger.info(
        "TELEGRAM_UPDATE_PROCESSED update_id=%s active_conversations=%s",
        getattr(update, "update_id", None),
        active or "none",
    )


# گروه 99 بعد از گروه‌های معمول اجرا می‌شود و وضعیت نهایی مکالمه را ثبت می‌کند.
app.add_handler(TypeHandler(Update, log_conversation_state_after_update), group=99)


def main():
    """نقطه‌ی شروع ربات؛ ساخت دیتابیس فقط هنگام اجرای واقعی انجام می‌شود."""
    create_tables()
    print("🤖 ربات چاپ آلما فعال شد...")

    app.run_polling(
        drop_pending_updates=DROP_PENDING_UPDATES,
        allowed_updates=Update.ALL_TYPES,
    )


if __name__ == "__main__":
    main()