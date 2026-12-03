import os
import tempfile
import unittest
from pathlib import Path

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

    def test_collection_cart_line_shows_unit_quantity_and_row_total(self):
        line = handlers._item_line({
            "type": "collection",
            "title": "مجموعه امتحانات شیمی",
            "quantity": 2,
            "price": 200000,
        })
        self.assertIn("قیمت هر نسخه", line)
        self.assertIn("۲ نسخه", line)
        self.assertIn("۲۰۰٬۰۰۰ تومان", line)


if __name__ == "__main__":
    unittest.main()
