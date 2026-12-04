import asyncio
import os
import ast
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

# Isolate every database import from any project or production database.
_TEST_ROOT = tempfile.TemporaryDirectory(prefix="chapalma_feature_tests_")
os.environ["CHAPALMA_DB_NAME"] = str(Path(_TEST_ROOT.name) / "tests.db")

import database
import handlers
import jobs
from jobs import PAYMENT_PROMPT_TIMEOUT_SECONDS as JOB_PAYMENT_TIMEOUT
from order_documents import create_order_documents


class RequestedFeatureTests(unittest.TestCase):
    def setUp(self):
        self._old_db_name = database.DB_NAME
        database.DB_NAME = str(Path(_TEST_ROOT.name) / f"case_{self.id().split('.')[-1]}.db")
        if Path(database.DB_NAME).exists():
            Path(database.DB_NAME).unlink()
        database.create_tables()

    def tearDown(self):
        database.DB_NAME = self._old_db_name

    def test_checkout_cycles_are_monotonic_and_reminders_are_unique(self):
        first = database.next_checkout_cycle(123456)
        second = database.next_checkout_cycle(123456)
        legacy_safe = database.next_checkout_cycle(123456, minimum_current=8)
        self.assertEqual((first, second, legacy_safe), (1, 2, 9))
        self.assertTrue(database.claim_checkout_reminder(123456, first))
        self.assertFalse(database.claim_checkout_reminder(123456, first))
        self.assertTrue(database.claim_checkout_reminder(123456, second))

    def test_emami_collection_is_replaceable_and_page_count_is_preserved(self):
        database.save_emami_chemistry_collection("file-id-one", 17, uploaded_by=123)
        first = database.get_emami_chemistry_collection()
        self.assertEqual(first["pages"], 17)
        self.assertEqual(first["file_id"], "file-id-one")

        database.save_emami_chemistry_collection("file-id-two", 21, uploaded_by=456)
        second = database.get_emami_chemistry_collection()
        self.assertEqual(second["pages"], 21)
        self.assertEqual(second["file_id"], "file-id-two")
        self.assertEqual(second["uploaded_by"], 456)


    def test_special_pdf_collections_are_independent_and_duplicates_are_rejected(self):
        first_id = database.save_special_pdf_collection(
            title="مجموعه اول", teacher="امامی", subject="شیمی",
            grade="دوازدهم", chapter="فصل ۱", file_id="file-1", pages=12,
            uploaded_by=123,
        )
        second_id = database.save_special_pdf_collection(
            title="مجموعه دوم", teacher="امامی", subject="شیمی",
            grade="دوازدهم", chapter="فصل ۱", file_id="file-2", pages=24,
            uploaded_by=456,
        )
        rows = database.get_special_pdf_collections("امامی", "دوازدهم", "فصل ۱")
        self.assertEqual({row["id"] for row in rows}, {first_id, second_id})
        self.assertEqual({row["file_id"] for row in rows}, {"file-1", "file-2"})
        with self.assertRaises(ValueError):
            database.save_special_pdf_collection(
                title="مجموعه اول", teacher="امامی", subject="شیمی",
                grade="دوازدهم", chapter="فصل ۱", file_id="replacement", pages=8,
            )

    def test_legacy_emami_collection_is_migrated_into_special_catalog(self):
        database.save_emami_chemistry_collection("legacy-file", 17, uploaded_by=123)
        database.create_tables()
        rows = database.get_special_pdf_collections("امامی", "دوازدهم", "فصل ۱")
        self.assertTrue(any(
            row["file_id"] == "legacy-file"
            and row["title"] == "مجموعه سوالات نهایی شیمی فصل اول پایه دوازدهم"
            for row in rows
        ))

    def test_collection_order_item_persists_collection_and_source_file_ids(self):
        collection_id = database.save_special_pdf_collection(
            title="مجموعه تستی", teacher="امامی", subject="شیمی",
            grade="دوازدهم", chapter="فصل ۱", file_id="source-file", pages=10,
        )
        order_id = database.save_order_with_items(
            user_id=123, items=[{
                "type": "collection", "teacher": "امامی", "grade": "دوازدهم",
                "chapter": "مجموعه تستی", "print_type": "سیاه‌وسفید - پشت‌ورو",
                "price": 35000, "pages": 10, "file_name": "مجموعه تستی.pdf",
                "binding": "بدون صحافی", "quantity": 2,
                "collection_id": collection_id, "source_file_id": "source-file",
                "subject": "شیمی",
            }],
            delivery="تحویل حضوری", address=None, phone="09120000000", price=35000,
        )
        conn = database.connect()
        try:
            row = conn.execute(
                "SELECT item_type, collection_id, source_file_id FROM order_items WHERE order_id = ?",
                (order_id,),
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(row[0], "collection")
        self.assertEqual(row[1], collection_id)
        self.assertEqual(row[2], "source-file")

    def test_collection_cart_price_recalculation_includes_quantity_and_binding(self):
        collection_id = database.save_special_pdf_collection(
            title="مجموعه قیمت", teacher="امامی", subject="شیمی",
            grade="دوازدهم", chapter="فصل ۱", file_id="price-file", pages=10,
        )
        item = {
            "type": "collection", "collection_id": collection_id,
            "title": "مجموعه قیمت", "pages": 10, "quantity": 2,
            "print_type": "سیاه‌وسفید - پشت‌ورو", "binding": "بدون صحافی",
            "price": 1,
        }
        ok, updates, error = handlers._calculate_current_cart_prices([item])
        self.assertTrue(ok, error)
        from prices import get_custom_print_price
        expected = 5 * get_custom_print_price("سیاه‌وسفید", "پشت‌ورو") * 2
        self.assertEqual(updates[0]["new_price"], expected)

    def test_exam_document_unique_id_can_be_matched(self):
        exam_id = database.save_exam(
            provider="قلمچی",
            subject="تجربی",
            grade="دوازدهم",
            exam_date="۱۴۰۵/۰۹/۱۰",
            question_file_id="telegram-file-id",
            question_pages=12,
            question_file_unique_id="stable-file-unique-id",
        )
        found = database.get_exam_by_question_file(file_unique_id="stable-file-unique-id")
        self.assertEqual(found["id"], exam_id)

    def test_daily_backup_is_encrypted_before_telegram_upload(self):
        from cryptography.fernet import Fernet
        import jobs

        import sqlite3
        jobs.DB_NAME = database.DB_NAME
        conn = sqlite3.connect(database.DB_NAME)
        conn.execute("CREATE TABLE IF NOT EXISTS backup_fixture (value TEXT)")
        conn.execute("INSERT INTO backup_fixture(value) VALUES ('customer database test fixture')")
        conn.commit()
        conn.close()
        key = Fernet.generate_key()
        captured = []

        async def capture_document(**kwargs):
            captured.append(kwargs["document"].read())

        context = SimpleNamespace(bot=SimpleNamespace(send_document=AsyncMock(side_effect=capture_document)))
        from unittest.mock import patch
        with patch.dict(os.environ, {"BACKUP_ENCRYPTION_KEY": key.decode()}):
            asyncio.run(jobs.daily_backup(context))

        self.assertEqual(len(captured), 1)
        self.assertNotIn(b"customer database test fixture", captured[0])
        decrypted = Fernet(key).decrypt(captured[0])
        with tempfile.TemporaryDirectory() as temp_dir:
            restored_path = os.path.join(temp_dir, "restored.db")
            with open(restored_path, "wb") as restored:
                restored.write(decrypted)

            restored_conn = sqlite3.connect(restored_path)
            try:
                value = restored_conn.execute(
                    "SELECT value FROM backup_fixture ORDER BY rowid DESC LIMIT 1"
                ).fetchone()[0]
            finally:
                restored_conn.close()
        self.assertEqual(value, "customer database test fixture")


    def test_a6_documents_include_shipping_label_only_for_shipped_orders(self):
        with tempfile.TemporaryDirectory() as output:
            pickup = create_order_documents(
                order_id=101,
                customer_name="آزمایش کاربر",
                phone="09120000000",
                items=[{"chapter": "فصل ۱", "teacher": "امامی", "grade": "دوازدهم", "quantity": 2}],
                delivery="تحویل حضوری",
                address=None,
                output_dir=output,
            )
            self.assertEqual(set(pickup), {"packing_slip"})
            from pypdf import PdfReader
            page = PdfReader(pickup["packing_slip"]).pages[0]
            self.assertAlmostEqual(float(page.mediabox.width), 105 * 72 / 25.4, delta=1)
            self.assertAlmostEqual(float(page.mediabox.height), 148 * 72 / 25.4, delta=1)

        with tempfile.TemporaryDirectory() as output:
            shipped = create_order_documents(
                order_id=102,
                customer_name="آزمایش کاربر",
                phone="09120000000",
                items=[{"file_name": "sample.pdf", "quantity": 1}],
                delivery="ارسال به آدرس شخصی",
                address="نشانی آزمایشی",
                output_dir=output,
            )
            self.assertEqual(set(shipped), {"packing_slip", "shipping_label"})

    def test_a6_documents_embed_configured_logo(self):
        from PIL import Image as PILImage
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as output:
            logo_path = str(Path(output) / "chapalma-logo.png")
            PILImage.new("RGB", (48, 24), "white").save(logo_path)
            pdf_dir = str(Path(output) / "pdfs")
            with patch.dict(os.environ, {"CHAPALMA_LOGO_PATH": logo_path}):
                docs = create_order_documents(
                    order_id=103,
                    customer_name="کاربر آزمایشی",
                    phone="09120000000",
                    items=[{"chapter": "فصل ۱", "quantity": 1}],
                    delivery="تحویل حضوری",
                    address=None,
                    output_dir=pdf_dir,
                )
            pdf_bytes = Path(docs["packing_slip"]).read_bytes()
            self.assertIn(b"/Subtype /Image", pdf_bytes)

    def test_exam_channel_file_is_copied_with_inline_print_button(self):
        from unittest.mock import patch

        message = SimpleNamespace(
            document=SimpleNamespace(file_id="file-1", file_unique_id="unique-1"),
            chat_id=-100123,
            message_id=456,
        )
        update = SimpleNamespace(channel_post=message, effective_message=message)
        bot = SimpleNamespace(copy_message=AsyncMock())
        context = SimpleNamespace(bot=bot)

        with patch("database.get_exam_by_question_file", return_value={"id": 77}):
            asyncio.run(handlers.attach_exam_print_button_to_channel_post(update, context))

        bot.copy_message.assert_awaited_once()
        kwargs = bot.copy_message.await_args.kwargs
        self.assertEqual(kwargs["chat_id"], -100123)
        self.assertEqual(kwargs["from_chat_id"], -100123)
        self.assertEqual(kwargs["message_id"], 456)
        button = kwargs["reply_markup"].inline_keyboard[0][0]
        self.assertEqual(button.text, "🖨 پرینت این فایل")
        self.assertEqual(button.callback_data, "channel_print_exam:77")

    def test_special_pdf_collection_is_listed_under_its_matching_chapter(self):
        import keyboards

        database.save_special_pdf_collection(
            title="مجموعه امتحانات شیمی فصل اول",
            teacher="امامی", subject="شیمی", grade="دوازدهم",
            chapter="فصل ۱", file_id="collection-file", pages=18,
            uploaded_by=123,
        )
        keyboard = keyboards.chapter_keyboard("دوازدهم", "امامی")
        labels = [row[0].text for row in keyboard.keyboard]
        collection_label = "📚 مجموعه امتحانات شیمی فصل اول — شیمی (فصل ۱)"
        self.assertIn(collection_label, labels)
        chapter_positions = [
            index for index, label in enumerate(labels)
            if label.startswith("📄 فصل ") or label.startswith("🔒 فصل ")
        ]
        self.assertGreater(labels.index(collection_label), max(chapter_positions))

    def test_emami_upload_conversation_is_in_persistence_allowlist(self):
        source = (Path(__file__).resolve().parents[1] / "bot.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_collect_allowed_states"
        )
        returned = next(node for node in ast.walk(function) if isinstance(node, ast.Dict))
        keys = [key.value for key in returned.keys if isinstance(key, ast.Constant)]
        self.assertIn("emami_collection_conv", keys)

    def test_payment_prompt_timeout_remains_sixty_minutes(self):
        self.assertEqual(handlers.PAYMENT_PROMPT_TIMEOUT_SECONDS, 60 * 60)
        self.assertEqual(JOB_PAYMENT_TIMEOUT, 60 * 60)

    def test_pickup_payment_prompt_contains_address_and_hours(self):
        message = SimpleNamespace(
            from_user=SimpleNamespace(id=9001),
            reply_text=AsyncMock(),
        )
        context = SimpleNamespace(user_data={
            "checkout": {"delivery": "تحویل حضوری", "price": 120000}
        })
        from unittest.mock import patch
        with patch("config.CARD_NUMBER", "1111222233334444"), \
             patch("config.CARD_HOLDER", "چاپ آلما"):
            asyncio.run(handlers._send_payment_prompt(message, context, user_id=9001))
        sent_text = message.reply_text.await_args.args[0]
        self.assertIn("میدان کاخ، پاساژ سرمایه، طبقه همکف، واحد ۱۶، چاپ آلما", sent_text)
        self.assertIn("۱۱:۰۰ تا ۱۹:۰۰", sent_text)
        self.assertNotIn("۱۷:۳۰", sent_text)

    def test_shipped_payment_prompt_does_not_contain_pickup_address(self):
        message = SimpleNamespace(
            from_user=SimpleNamespace(id=9002),
            reply_text=AsyncMock(),
        )
        context = SimpleNamespace(user_data={
            "checkout": {"delivery": "ارسال به آدرس شخصی", "price": 120000}
        })
        from unittest.mock import patch
        with patch("config.CARD_NUMBER", "1111222233334444"), \
             patch("config.CARD_HOLDER", "چاپ آلما"):
            asyncio.run(handlers._send_payment_prompt(message, context, user_id=9002))
        sent_text = message.reply_text.await_args.args[0]
        self.assertNotIn("میدان کاخ", sent_text)
        self.assertNotIn("۱۱:۰۰ تا ۱۷:۳۰", sent_text)


class DraftCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_clears_only_matching_unpaid_draft(self):
        message = SimpleNamespace(
            chat=SimpleNamespace(type="private"),
            chat_id=123,
            edit_reply_markup=AsyncMock(),
            reply_text=AsyncMock(),
        )
        query = SimpleNamespace(
            data="checkout_cancel:7",
            from_user=SimpleNamespace(id=123),
            message=message,
            answer=AsyncMock(),
        )
        update = SimpleNamespace(callback_query=query)
        user_data = {
            "checkout_generation": 7,
            "payment_prompt_cycle": 7,
            "payment_prompt_expired": True,
            "payment_prompt_notified": True,
            "cart": [{"type": "custom", "file_name": "sample.pdf"}],
            "checkout": {"delivery": "تحویل حضوری"},
            "user_profile": {"full_name": "Keep me"},
        }
        context = SimpleNamespace(user_data=user_data)

        result = await handlers.cancel_incomplete_checkout(update, context)

        self.assertEqual(result, handlers.ConversationHandler.END)
        # First click only asks for confirmation; it must not clear the draft.
        self.assertIn("cart", user_data)
        self.assertIn("checkout", user_data)
        message.reply_text.assert_awaited_once()

        query.data = "checkout_cancel_confirm:7"
        await handlers.cancel_incomplete_checkout(update, context)

        self.assertNotIn("cart", user_data)
        self.assertNotIn("checkout", user_data)
        self.assertEqual(user_data["checkout_generation"], 7)
        self.assertEqual(user_data["user_profile"], {"full_name": "Keep me"})
        self.assertEqual(message.reply_text.await_count, 2)

    async def test_cancel_refuses_when_a_real_order_receipt_exists(self):
        message = SimpleNamespace(
            chat=SimpleNamespace(type="private"),
            chat_id=123,
            edit_reply_markup=AsyncMock(),
            reply_text=AsyncMock(),
        )
        query = SimpleNamespace(
            data="checkout_cancel:7",
            from_user=SimpleNamespace(id=123),
            message=message,
            answer=AsyncMock(),
        )
        update = SimpleNamespace(callback_query=query)
        user_data = {
            "payment_prompt_cycle": 7,
            "payment_prompt_expired": True,
            "payment_prompt_notified": True,
            "receipt_order_id": 88,
            "cart": [{"type": "custom"}],
            "checkout": {"price": 1000},
        }
        context = SimpleNamespace(user_data=user_data)

        await handlers.cancel_incomplete_checkout(update, context)

        self.assertEqual(user_data["receipt_order_id"], 88)
        self.assertIn("cart", user_data)
        self.assertIn("checkout", user_data)
        message.reply_text.assert_not_awaited()

    async def test_old_cancel_button_cannot_clear_a_newer_checkout(self):
        message = SimpleNamespace(
            chat=SimpleNamespace(type="private"),
            chat_id=123,
            edit_reply_markup=AsyncMock(),
            reply_text=AsyncMock(),
        )
        query = SimpleNamespace(
            data="checkout_cancel:6",
            from_user=SimpleNamespace(id=123),
            message=message,
            answer=AsyncMock(),
        )
        update = SimpleNamespace(callback_query=query)
        user_data = {
            "payment_prompt_cycle": 7,
            "payment_prompt_expired": True,
            "payment_prompt_notified": True,
            "cart": [{"type": "custom"}],
            "checkout": {"price": 1000},
        }
        context = SimpleNamespace(user_data=user_data)

        await handlers.cancel_incomplete_checkout(update, context)

        self.assertIn("cart", user_data)
        self.assertIn("checkout", user_data)
        query.answer.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
