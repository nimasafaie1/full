import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

_TEST_ROOT = tempfile.TemporaryDirectory(prefix="chapalma_special_archive_")
os.environ["CHAPALMA_DB_NAME"] = str(Path(_TEST_ROOT.name) / "archive_tests.db")

import database
import handlers
from keyboards import chapter_keyboard


class SpecialPdfArchiveTests(unittest.TestCase):
    def setUp(self):
        database.DB_NAME = str(Path(_TEST_ROOT.name) / f"{self.id().split('.')[-1]}.db")
        if Path(database.DB_NAME).exists():
            Path(database.DB_NAME).unlink()
        database.create_tables()

    def test_archive_channel_and_message_ids_are_persisted(self):
        collection_id = database.save_special_pdf_collection(
            title="مجموعه آرشیوی", teacher="امامی", subject="شیمی",
            grade="دوازدهم", chapter="فصل ۱", file_id="legacy-file-id",
            pages=20, archive_channel_id=-1005667353062, archive_message_id=42,
        )
        row = database.get_special_pdf_collection_by_id(collection_id)
        self.assertEqual(row["archive_channel_id"], -1005667353062)
        self.assertEqual(row["archive_message_id"], 42)

    def test_chapter_keyboard_keeps_all_chapters_before_special_collections(self):
        database.save_special_pdf_collection(
            title="مجموعه فصل اول", teacher="امامی", subject="شیمی",
            grade="دوازدهم", chapter="فصل ۱", file_id="file-1", pages=10,
        )
        labels = [row[0].text for row in chapter_keyboard("دوازدهم", "امامی").keyboard]
        collection_label = "📚 مجموعه فصل اول — شیمی (فصل ۱)"
        chapter_positions = [
            i for i, label in enumerate(labels)
            if label.startswith("📄 فصل ") or label.startswith("🔒 فصل ")
        ]
        self.assertTrue(chapter_positions)
        self.assertGreater(labels.index(collection_label), max(chapter_positions))

    def test_collection_cart_line_shows_order_details_in_clear_sequence(self):
        line = handlers._item_line({
            "type": "collection",
            "title": "مجموعه امتحانات شیمی فصل اول",
            "teacher": "امامی",
            "subject": "شیمی",
            "grade": "دوازدهم",
            "collection_chapter": "فصل ۱",
            "print_type": "سیاه‌وسفید - پشت‌ورو",
            "binding": "سیمی",
            "quantity": 2,
            "price": 1485000,
        })
        expected_labels = [
            "مجموعه امتحانات شیمی فصل اول",
            "استاد: امامی",
            "درس: شیمی",
            "پایه: دوازدهم",
            "فصل: فصل ۱",
            "نوع چاپ: سیاه‌وسفید - پشت‌ورو",
            "صحافی: سیمی",
            "قیمت هر نسخه:",
            "تعداد نسخه: ۲",
            "جمع ردیف:",
        ]
        positions = [line.index(label) for label in expected_labels]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("742٬500 تومان", line)
        self.assertIn("1٬485٬000 تومان", line)

    def test_collection_packing_slip_uses_readable_multiline_details(self):
        from pypdf import PdfReader
        from order_documents import _item_detail_lines, create_order_documents

        item = {
            "type": "collection",
            "title": "مجموعه امتحانات شیمی فصل اول",
            "teacher": "امامی",
            "subject": "شیمی",
            "grade": "دوازدهم",
            "collection_chapter": "فصل ۱",
            "print_type": "سیاه‌وسفید - پشت‌ورو",
            "binding": "سیمی",
            "quantity": 2,
            "price": 1485000,
        }
        details = _item_detail_lines(item)
        expected_labels = [
            "مجموعه امتحانات شیمی فصل اول",
            "استاد: امامی",
            "درس: شیمی",
            "پایه: دوازدهم",
            "فصل: فصل ۱",
            "نوع چاپ: سیاه‌وسفید - پشت‌ورو",
            "صحافی: سیمی",
            "قیمت هر نسخه:",
            "تعداد نسخه: 2",
            "جمع ردیف:",
        ]
        positions = [next(i for i, line in enumerate(details) if line.startswith(label))
                     for label in expected_labels]
        self.assertEqual(positions, sorted(positions))

        with tempfile.TemporaryDirectory() as output:
            docs = create_order_documents(
                order_id=701,
                customer_name="کاربر آزمایشی",
                phone="09120000000",
                items=[item],
                delivery="تحویل حضوری",
                address=None,
                output_dir=output,
            )
            pdf = PdfReader(docs["packing_slip"])
            self.assertEqual(len(pdf.pages), 1)
            self.assertGreater(Path(docs["packing_slip"]).stat().st_size, 0)


class SpecialPdfArchiveAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_collection_start_payload_is_saved_for_registered_user(self):
        with unittest.mock.patch("handlers.get_user", return_value={"telegram_id": 321}), \
             unittest.mock.patch("handlers.record_user_activity"):
            message = SimpleNamespace(reply_text=AsyncMock())
            update = SimpleNamespace(
                effective_user=SimpleNamespace(id=321),
                message=message,
            )
            context = SimpleNamespace(args=["collection_17"], user_data={})

            state = await handlers.start(update, context)

        self.assertEqual(state, handlers.ConversationHandler.END)
        self.assertEqual(context.user_data["pending_print_collection_id"], 17)
        message.reply_text.assert_awaited_once()

    async def test_collection_deep_link_ignores_stale_conversation_and_preserves_cart(self):
        cart = [
            {"type": "jozve", "teacher": "امامی", "grade": "دوازدهم",
             "chapter": "فصل ۱", "print_type": "رنگی", "price": 120000},
            {"type": "exam", "chapter": "آزمون آزمایشی", "price": 80000},
        ]
        context = SimpleNamespace(
            args=["collection_17"],
            user_data={"cart": cart, "checkout_generation": 6},
        )
        message = SimpleNamespace(reply_text=AsyncMock())
        update = SimpleNamespace(
            effective_chat=SimpleNamespace(id=123456),
            effective_user=SimpleNamespace(id=654321),
            message=message,
        )

        with unittest.mock.patch("handlers.get_user", return_value={"telegram_id": 654321}), \
             unittest.mock.patch("handlers.record_user_activity"):
            state = await handlers.restart_order(update, context)

        self.assertEqual(state, handlers.ConversationHandler.END)
        self.assertEqual(context.user_data["pending_print_collection_id"], 17)
        self.assertEqual(context.user_data["cart"], cart)
        self.assertEqual(context.user_data["checkout_generation"], 6)
        message.reply_text.assert_awaited_once()

    async def test_collection_deep_link_defers_when_a_real_item_is_being_configured(self):
        active_state = handlers.CHOOSING_FILE_OPTION
        persistence = SimpleNamespace(
            get_conversations=AsyncMock(return_value={(123456, 654321): active_state})
        )
        context = SimpleNamespace(
            args=["collection_17"],
            user_data={
                "cart": [{"type": "exam", "chapter": "آزمون قبلی", "price": 80000}],
                "order": {"type": "custom", "file_name": "draft.pdf", "pages": 12},
            },
            application=SimpleNamespace(persistence=persistence),
        )
        message = SimpleNamespace(reply_text=AsyncMock())
        update = SimpleNamespace(
            effective_chat=SimpleNamespace(id=123456),
            effective_user=SimpleNamespace(id=654321),
            message=message,
        )

        state = await handlers.restart_order(update, context)

        self.assertEqual(state, active_state)
        self.assertEqual(context.user_data["pending_print_collection_id"], 17)
        self.assertEqual(context.user_data["order"]["file_name"], "draft.pdf")
        self.assertEqual(len(context.user_data["cart"]), 1)
        persistence.get_conversations.assert_awaited_once_with("order_conv")
        message.reply_text.assert_awaited_once()

    async def test_collection_deep_link_defers_during_checkout_without_changing_cart(self):
        active_state = handlers.CHOOSING_DELIVERY
        cart = [{"type": "exam", "chapter": "آزمون پرداخت", "price": 90000}]
        checkout = {"price": 90000, "base_price": 90000}
        persistence = SimpleNamespace(
            get_conversations=AsyncMock(return_value={(123456, 654321): active_state})
        )
        context = SimpleNamespace(
            args=["collection_17"],
            user_data={"cart": cart, "checkout": checkout},
            application=SimpleNamespace(persistence=persistence),
        )
        message = SimpleNamespace(reply_text=AsyncMock())
        update = SimpleNamespace(
            effective_chat=SimpleNamespace(id=123456),
            effective_user=SimpleNamespace(id=654321),
            message=message,
        )

        state = await handlers.restart_order(update, context)

        self.assertEqual(state, active_state)
        self.assertEqual(context.user_data["cart"], cart)
        self.assertEqual(context.user_data["checkout"], checkout)
        self.assertEqual(context.user_data["pending_print_collection_id"], 17)
        message.reply_text.assert_awaited_once()

    async def test_archived_collection_copy_has_forwardable_deep_link_button(self):
        bot = SimpleNamespace(
            get_me=AsyncMock(return_value=SimpleNamespace(username="chapalmabot")),
            copy_message=AsyncMock(return_value=SimpleNamespace(message_id=99)),
        )
        collection = {
            "id": 7,
            "archive_channel_id": -1005667353062,
            "archive_message_id": 42,
        }

        result = await handlers._send_special_pdf_collection_message(
            bot, chat_id=123456, collection=collection
        )

        self.assertEqual(result.message_id, 99)
        bot.get_me.assert_awaited_once()
        bot.copy_message.assert_awaited_once()
        kwargs = bot.copy_message.await_args.kwargs
        self.assertEqual(kwargs["chat_id"], 123456)
        self.assertEqual(kwargs["from_chat_id"], -1005667353062)
        self.assertEqual(kwargs["message_id"], 42)
        button = kwargs["reply_markup"].inline_keyboard[0][0]
        self.assertEqual(button.text, "🖨 پرینت این فایل")
        self.assertEqual(
            button.url,
            "https://t.me/chapalmabot?start=collection_7",
        )
        self.assertIsNone(button.callback_data)

    async def test_collection_print_helper_enters_existing_quantity_flow(self):
        existing_cart = [{"type": "exam", "chapter": "آزمون قبلی", "price": 80000}]
        context = SimpleNamespace(user_data={"cart": existing_cart})
        message = SimpleNamespace(reply_text=AsyncMock())
        collection = {
            "id": 12,
            "title": "مجموعه امتحانات شیمی",
            "teacher": "امامی",
            "subject": "شیمی",
            "grade": "دوازدهم",
            "chapter": "فصل ۱",
            "file_id": "file-12",
            "pages": 18,
            "archive_channel_id": -1005667353062,
            "archive_message_id": 55,
        }

        state = await handlers._begin_special_pdf_collection_print(
            message, context, collection
        )

        self.assertEqual(state, handlers.WAITING_COLLECTION_QUANTITY)
        self.assertEqual(context.user_data["order"]["collection_id"], 12)
        self.assertEqual(context.user_data["order"]["type"], "collection")
        self.assertEqual(context.user_data["order"]["pages"], 18)
        self.assertEqual(context.user_data["cart"], existing_cart)
        message.reply_text.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
