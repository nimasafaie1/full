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
    async def test_archived_collection_is_copied_with_inline_print_button(self):
        reply_markup = object()
        bot = SimpleNamespace(copy_message=AsyncMock(return_value=SimpleNamespace(message_id=99)))
        collection = {
            "id": 7,
            "archive_channel_id": -1005667353062,
            "archive_message_id": 42,
        }

        result = await handlers._send_special_pdf_collection_message(
            bot, chat_id=123456, collection=collection, reply_markup=reply_markup
        )

        self.assertEqual(result.message_id, 99)
        bot.copy_message.assert_awaited_once_with(
            chat_id=123456,
            from_chat_id=-1005667353062,
            message_id=42,
            reply_markup=reply_markup,
        )


if __name__ == "__main__":
    unittest.main()
