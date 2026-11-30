import ast
import asyncio
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import handlers
import jobs


class CheckoutDraftTests(unittest.TestCase):
    def test_resume_callback_is_registered_outside_order_conversation(self):
        source = Path(__file__).with_name("bot.py").read_text(encoding="utf-8")
        tree = ast.parse(source)

        resume_registration = None
        order_registration = None
        order_call = None

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not (isinstance(func, ast.Attribute) and func.attr == "add_handler"):
                continue
            if not node.args:
                continue
            if isinstance(node.args[0], ast.Name) and node.args[0].id == "order_conv":
                order_registration = node.lineno
                order_call = node
            if not isinstance(node.args[0], ast.Call):
                continue
            handler_call = node.args[0]
            handler_name = getattr(handler_call.func, "id", None)
            if handler_name == "CallbackQueryHandler" and handler_call.args:
                callback = handler_call.args[0]
                if isinstance(callback, ast.Name) and callback.id == "resume_checkout":
                    resume_registration = node.lineno
            if isinstance(node.args[0], ast.Name) and node.args[0].id == "order_conv":
                order_registration = node.lineno
                order_call = node

        self.assertIsNotNone(resume_registration, "checkout callback must have a standalone handler")
        self.assertIsNotNone(order_registration, "order conversation must be registered")
        self.assertLess(resume_registration, order_registration)

        nested_resume_callbacks = [
            node for node in ast.walk(order_call)
            if isinstance(node, ast.Call)
            and getattr(node.func, "id", None) == "CallbackQueryHandler"
            and node.args
            and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "resume_checkout"
        ]
        self.assertEqual(
            nested_resume_callbacks,
            [],
            "resume callback must not depend on an active order-conversation state",
        )

    def test_stale_resume_button_cannot_create_a_second_payment_prompt(self):
        user_data = {
            "cart": [{"type": "jozve", "teacher": "امامی", "grade": "دهم",
                      "chapter": "فصل ۱", "print_type": "سیاه‌وسفید", "price": 300}],
            "checkout": {"price": 300},
            "payment_prompt_started_at": time.time(),
            "payment_prompt_expires_at": time.time() + 3600,
            "payment_prompt_expired": False,
        }
        message = SimpleNamespace(
            reply_text=AsyncMock(),
            edit_reply_markup=AsyncMock(),
        )
        query = SimpleNamespace(
            from_user=SimpleNamespace(id=123),
            message=message,
            answer=AsyncMock(),
        )
        update = SimpleNamespace(callback_query=query)
        context = SimpleNamespace(user_data=user_data)

        with patch.object(handlers, "_send_payment_prompt", new=AsyncMock()) as send_prompt:
            state = asyncio.run(handlers.resume_checkout(update, context))

        self.assertEqual(state, handlers.WAITING_RECEIPT)
        query.answer.assert_awaited_once()
        message.reply_text.assert_awaited_once()
        message.edit_reply_markup.assert_awaited_once_with(reply_markup=None)
        send_prompt.assert_not_awaited()

    def test_resume_button_from_an_older_payment_cycle_is_rejected(self):
        user_data = {
            "cart": [{"type": "jozve", "teacher": "امامی", "grade": "دهم",
                      "chapter": "فصل ۱", "print_type": "سیاه‌وسفید", "price": 300}],
            "checkout": {"price": 300},
            "payment_prompt_cycle": 2,
            "payment_prompt_expired": True,
            "payment_prompt_notified": True,
        }
        message = SimpleNamespace(
            reply_text=AsyncMock(),
            edit_reply_markup=AsyncMock(),
        )
        query = SimpleNamespace(
            data="checkout_resume:1",
            from_user=SimpleNamespace(id=123),
            message=message,
            answer=AsyncMock(),
        )
        update = SimpleNamespace(callback_query=query)
        context = SimpleNamespace(user_data=user_data)

        with patch.object(handlers, "_send_payment_prompt", new=AsyncMock()) as send_prompt:
            state = asyncio.run(handlers.resume_checkout(update, context))

        self.assertEqual(state, handlers.ConversationHandler.END)
        query.answer.assert_awaited_once()
        message.reply_text.assert_awaited_once()
        message.edit_reply_markup.assert_awaited_once_with(reply_markup=None)
        send_prompt.assert_not_awaited()

    def test_payment_prompt_expiry_boundary(self):
        self.assertFalse(handlers._checkout_is_expired({"payment_prompt_expires_at": 101}, now=100))
        self.assertTrue(handlers._checkout_is_expired({"payment_prompt_expires_at": 100}, now=100))
        self.assertTrue(handlers._checkout_is_expired({"payment_prompt_expires_at": 99}, now=100))
        self.assertFalse(handlers._checkout_is_expired({}))

    def test_refresh_recalculates_cart_discount_and_delivery(self):
        user_data = {
            "cart": [{"price": 100}, {"price": 200}],
            "checkout": {
                "base_price": 1, "discount_code": "SAVE10",
                "discount_amount": 1, "delivery": "ارسال به آموزشگاه پگاه و پویا",
                "delivery_fee": 1,
            },
        }
        with patch.object(handlers, "get_discount_code", return_value={"percent": 10}), \
             patch.object(handlers, "get_delivery_fee", return_value=50):
            valid, removed = handlers._refresh_checkout_amounts(user_data)

        self.assertTrue(valid)
        self.assertFalse(removed)
        self.assertEqual(user_data["checkout"]["base_price"], 300)
        self.assertEqual(user_data["checkout"]["discount_amount"], 30)
        self.assertEqual(user_data["checkout"]["delivery_fee"], 50)
        self.assertEqual(user_data["checkout"]["price"], 320)

    def test_refresh_removes_invalid_discount(self):
        user_data = {
            "cart": [{"price": 300}],
            "checkout": {"discount_code": "OLD", "discount_amount": 80,
                         "delivery": "تحویل حضوری", "delivery_fee": 0},
        }
        with patch.object(handlers, "get_discount_code", return_value=None):
            valid, removed = handlers._refresh_checkout_amounts(user_data)
        self.assertTrue(valid)
        self.assertTrue(removed)
        self.assertIsNone(user_data["checkout"]["discount_code"])
        self.assertEqual(user_data["checkout"]["price"], 300)

    def test_resume_refreshes_prompt_and_uses_customer_id(self):
        user_data = {
            "cart": [{"type": "jozve", "teacher": "امامی", "grade": "دهم",
                      "chapter": "فصل ۱", "print_type": "سیاه‌وسفید", "price": 300}],
            "checkout": {"base_price": 300, "discount_amount": 0,
                         "delivery": "تحویل حضوری", "delivery_fee": 0},
            "draft_created_at": time.time(),
            "draft_last_activity_at": time.time(),
        }
        query = SimpleNamespace(
            from_user=SimpleNamespace(id=123),
            message=SimpleNamespace(reply_text=AsyncMock()),
            answer=AsyncMock(),
        )
        update = SimpleNamespace(callback_query=query)
        context = SimpleNamespace(user_data=user_data)

        with patch.object(handlers, "get_jozve_price", return_value=300), \
             patch.object(handlers, "_send_payment_prompt", new=AsyncMock()) as send_prompt:
            state = asyncio.run(handlers.resume_checkout(update, context))

        self.assertEqual(state, handlers.WAITING_RECEIPT)
        query.answer.assert_awaited_once()
        send_prompt.assert_awaited_once_with(
            query.message, context, resumed=True, user_id=123
        )
        self.assertEqual(user_data["checkout"]["price"], 300)

    def test_back_from_receipt_stops_payment_deadline(self):
        message = SimpleNamespace(text=handlers.BACK_BUTTON, reply_text=AsyncMock())
        update = SimpleNamespace(message=message)
        context = SimpleNamespace(user_data={
            "payment_prompt_started_at": time.time() - 10,
            "payment_prompt_expires_at": time.time() + 100,
            "payment_prompt_expired": False,
            "payment_prompt_notified": False,
        })
        state = asyncio.run(handlers.receive_receipt(update, context))
        self.assertEqual(state, handlers.WAITING_PHONE)
        self.assertNotIn("payment_prompt_expires_at", context.user_data)
        message.reply_text.assert_awaited_once()

    def test_expired_receipt_is_not_registered_as_order(self):
        message = SimpleNamespace(
            text=None, photo=[SimpleNamespace(file_id="receipt-file")],
            reply_text=AsyncMock(),
        )
        update = SimpleNamespace(
            message=message,
            effective_user=SimpleNamespace(id=123),
        )
        context = SimpleNamespace(user_data={
            "cart": [{"price": 300}],
            "checkout": {"price": 300},
            "payment_prompt_expires_at": time.time() - 1,
        })

        with patch.object(handlers, "save_order_with_items") as save_order, \
             patch.object(handlers, "_record_checkout_cart_events") as track_expired:
            state = asyncio.run(handlers.receive_receipt(update, context))

        self.assertEqual(state, handlers.WAITING_RECEIPT)
        save_order.assert_not_called()
        track_expired.assert_called_once()
        self.assertTrue(context.user_data["payment_prompt_notified"])
        message.reply_text.assert_awaited_once()
        markup = message.reply_text.await_args.kwargs["reply_markup"]
        self.assertEqual(
            markup.inline_keyboard[0][0].callback_data,
            f"{handlers.CHECKOUT_RESUME_CALLBACK}:1",
        )

    def test_analytics_are_recorded_per_cart_item_without_order_id(self):
        user_data = {
            "analytics_session_id": "session-a",
            "cart": [
                {"type": "jozve", "teacher": "امامی", "grade": "دهم",
                 "chapter": "فصل ۱", "price": 100},
                {"type": "exam", "provider": "قلمچی", "subject": "ریاضی",
                 "exam_date": "آبان", "price": 200},
            ],
        }
        with patch.object(handlers, "record_analytics_event", return_value=True) as record:
            inserted = handlers._record_checkout_cart_events(
                123, user_data, "payment_prompt_shown", cycle=2
            )
        self.assertEqual(inserted, 2)
        self.assertEqual(record.call_count, 2)
        self.assertEqual(record.call_args_list[0].kwargs["session_id"], "session-a")
        self.assertEqual(record.call_args_list[0].kwargs["section"], "booklet")
        self.assertEqual(record.call_args_list[1].kwargs["section"], "exam")
        self.assertEqual(user_data["cart"][0]["_analytics_session_id"], "session-a")
        self.assertEqual(user_data["cart"][1]["_analytics_session_id"], "session-a")
        self.assertNotIn("order_id", record.call_args_list[0].kwargs)

    def test_maintenance_notifies_once_when_prompt_expires(self):
        now = time.time()
        data = {
            "cart": [{"type": "jozve", "price": 100}],
            "checkout": {"price": 100},
            "analytics_session_id": "s1",
            "payment_prompt_cycle": 1,
            "payment_prompt_expires_at": now - 1,
            "payment_prompt_notified": False,
            "draft_created_at": now - 100,
            "draft_last_activity_at": now - 100,
        }
        send_message = AsyncMock()
        context = SimpleNamespace(
            application=SimpleNamespace(user_data={123: data}),
            bot=SimpleNamespace(send_message=send_message),
        )
        with patch("database.record_analytics_event", return_value=True), \
             patch.object(jobs, "claim_checkout_reminder", return_value=True):
            asyncio.run(jobs.checkout_draft_maintenance(context))
            asyncio.run(jobs.checkout_draft_maintenance(context))

        self.assertTrue(data["payment_prompt_expired"])
        self.assertTrue(data["payment_prompt_notified"])
        self.assertEqual(send_message.await_count, 1)
        markup = send_message.await_args.kwargs["reply_markup"]
        self.assertEqual(markup.inline_keyboard[0][0].callback_data, "checkout_resume:1")

    def test_expiry_notification_retries_after_telegram_send_failure(self):
        now = time.time()
        data = {
            "cart": [{"type": "jozve", "price": 100}],
            "checkout": {"price": 100},
            "analytics_session_id": "retry-session",
            "payment_prompt_cycle": 1,
            "payment_prompt_expires_at": now - 1,
            "payment_prompt_notified": False,
            "draft_created_at": now - 100,
            "draft_last_activity_at": now - 100,
        }
        send_message = AsyncMock(side_effect=[RuntimeError("temporary Telegram failure"), None])
        context = SimpleNamespace(
            application=SimpleNamespace(user_data={123: data}),
            bot=SimpleNamespace(send_message=send_message),
        )

        with patch("database.record_analytics_event", return_value=True) as record, \
             patch.object(jobs, "claim_checkout_reminder", return_value=True), \
             patch.object(jobs, "release_checkout_reminder") as release:
            asyncio.run(jobs.checkout_draft_maintenance(context))
            self.assertFalse(data["payment_prompt_notified"])
            self.assertTrue(data["payment_prompt_expiry_tracked"])
            release.assert_called_once_with(123, 1)
            asyncio.run(jobs.checkout_draft_maintenance(context))

        self.assertEqual(send_message.await_count, 2)
        self.assertTrue(data["payment_prompt_notified"])
        self.assertEqual(record.call_count, 1)

    def test_seven_day_cleanup_only_removes_unpaid_draft_data(self):
        now = time.time()
        data = {
            "cart": [{"price": 100}],
            "checkout": {"price": 100},
            "analytics_session_id": "keep-me",
            "draft_created_at": now - jobs.ABANDONED_DRAFT_TTL_SECONDS - 1,
            "draft_last_activity_at": now - jobs.ABANDONED_DRAFT_TTL_SECONDS - 1,
        }
        send_message = AsyncMock()
        context = SimpleNamespace(
            application=SimpleNamespace(user_data={123: data}),
            bot=SimpleNamespace(send_message=send_message),
        )
        asyncio.run(jobs.checkout_draft_maintenance(context))

        self.assertNotIn("cart", data)
        self.assertNotIn("checkout", data)
        self.assertEqual(data["analytics_session_id"], "keep-me")
        send_message.assert_awaited_once()

    def test_receipt_in_progress_is_not_expired_or_cleaned(self):
        now = time.time()
        data = {
            "cart": [{"price": 100}],
            "checkout": {"price": 100},
            "receipt_processing_at": now - 10,
            "payment_prompt_expires_at": now - 1,
            "payment_prompt_notified": False,
            "draft_created_at": now - 100,
            "draft_last_activity_at": now - 100,
        }
        send_message = AsyncMock()
        context = SimpleNamespace(
            application=SimpleNamespace(user_data={123: data}),
            bot=SimpleNamespace(send_message=send_message),
        )
        asyncio.run(jobs.checkout_draft_maintenance(context))
        self.assertIn("cart", data)
        self.assertFalse(data.get("payment_prompt_notified", False))
        send_message.assert_not_awaited()

    def test_real_order_draft_is_never_cleaned(self):
        now = time.time()
        data = {
            "cart": [{"price": 100}],
            "checkout": {"price": 100},
            "receipt_order_id": 77,
            "draft_created_at": now - jobs.ABANDONED_DRAFT_TTL_SECONDS - 1,
            "draft_last_activity_at": now - jobs.ABANDONED_DRAFT_TTL_SECONDS - 1,
        }
        send_message = AsyncMock()
        context = SimpleNamespace(
            application=SimpleNamespace(user_data={123: data}),
            bot=SimpleNamespace(send_message=send_message),
        )
        asyncio.run(jobs.checkout_draft_maintenance(context))
        self.assertIn("cart", data)
        self.assertEqual(data["receipt_order_id"], 77)
        send_message.assert_not_awaited()


    def test_current_catalog_price_is_used_for_saved_jozve(self):
        cart = [{
            "type": "jozve", "teacher": "امامی", "grade": "دهم",
            "chapter": "فصل ۱", "print_type": "سیاه‌وسفید", "price": 1_000_000,
        }]
        with patch.object(handlers, "get_jozve_price", return_value=1_500_000):
            valid, updates, reason = handlers._calculate_current_cart_prices(cart)

        self.assertTrue(valid)
        self.assertIsNone(reason)
        self.assertEqual(updates[0]["old_price"], 1_000_000)
        self.assertEqual(updates[0]["new_price"], 1_500_000)
        self.assertEqual(cart[0]["price"], 1_000_000)  # محاسبه به‌تنهایی سبد را تغییر نمی‌دهد.

    def test_current_catalog_price_for_nazari_and_custom_items(self):
        cart = [
            {"type": "nazari", "chapter": "جزوه گسسته", "grade": "دهم", "price": 600_000},
            {"type": "custom", "file_name": "sample.pdf", "pages": 10,
             "print_type": "سیاه‌وسفید - پشت‌ورو", "binding": "منگنه", "price": 30_000},
        ]
        with patch.object(handlers, "get_nazari_booklet_price", return_value=700_000), \
             patch.object(handlers, "get_custom_print_price", return_value=8_000), \
             patch.object(handlers, "get_binding_options", return_value=[("منگنه", 0), ("بدون صحافی", 0)]):
            valid, updates, reason = handlers._calculate_current_cart_prices(cart)

        self.assertTrue(valid)
        self.assertIsNone(reason)
        self.assertEqual([entry["new_price"] for entry in updates], [700_000, 40_000])

    def test_exam_resume_recalculates_current_page_count_and_price(self):
        cart = [{
            "type": "exam", "exam_id": 12, "teacher": "قلمچی", "grade": "دهم",
            "chapter": "ریاضی - مهر + پاسخنامه", "print_type": "سیاه‌وسفید - پشت‌ورو",
            "quantity": 2, "pages": 10, "price": 70_000,
        }]
        current_exam = {
            "id": 12, "provider": "قلمچی", "grade": "دهم", "subject": "ریاضی",
            "exam_date": "مهر", "question_pages": 8, "answer_pages": 4,
        }
        with patch.object(handlers, "get_exam", return_value=current_exam), \
             patch.object(handlers, "get_exam_print_price_per_page", return_value=7_000):
            valid, updates, reason = handlers._calculate_current_cart_prices(cart)

        self.assertTrue(valid)
        self.assertIsNone(reason)
        self.assertEqual(updates[0]["new_price"], 84_000)
        self.assertEqual(updates[0]["extra"]["pages"], 12)

    def test_resume_sends_price_notice_before_new_payment_prompt(self):
        now = time.time()
        item = {
            "type": "jozve", "teacher": "امامی", "grade": "دهم",
            "chapter": "فصل ۱", "print_type": "سیاه‌وسفید", "price": 1_000_000,
        }
        user_data = {
            "cart": [item],
            "checkout": {"base_price": 1_000_000, "discount_amount": 0,
                         "discount_code": None, "delivery": "تحویل حضوری", "delivery_fee": 0},
            "draft_created_at": now, "draft_last_activity_at": now,
        }
        events = []

        async def reply_text_side_effect(text, **kwargs):
            events.append(("notice", text))

        async def prompt_side_effect(*args, **kwargs):
            events.append(("prompt", None))

        query = SimpleNamespace(
            from_user=SimpleNamespace(id=123),
            message=SimpleNamespace(reply_text=AsyncMock(side_effect=reply_text_side_effect)),
            answer=AsyncMock(),
        )
        update = SimpleNamespace(callback_query=query)
        context = SimpleNamespace(user_data=user_data)

        with patch.object(handlers, "get_jozve_price", return_value=1_500_000), \
             patch.object(handlers, "_send_payment_prompt", new=AsyncMock(side_effect=prompt_side_effect)) as prompt:
            state = asyncio.run(handlers.resume_checkout(update, context))

        self.assertEqual(state, handlers.WAITING_RECEIPT)
        self.assertEqual(item["price"], 1_500_000)
        self.assertEqual(user_data["checkout"]["base_price"], 1_500_000)
        self.assertEqual([kind for kind, _ in events], ["notice", "prompt"])
        self.assertIn("1٬000٬000", events[0][1])
        self.assertIn("1٬500٬000", events[0][1])
        prompt.assert_awaited_once()

    def test_unchanged_catalog_prices_do_not_send_a_change_notice(self):
        cart = [{
            "type": "jozve", "teacher": "امامی", "grade": "دهم",
            "chapter": "فصل ۱", "print_type": "سیاه‌وسفید", "price": 410_000,
        }]
        with patch.object(handlers, "get_jozve_price", return_value=410_000):
            valid, updates, reason = handlers._calculate_current_cart_prices(cart)

        self.assertTrue(valid)
        self.assertIsNone(reason)
        self.assertIsNone(handlers._price_change_notice(updates))

    def test_unavailable_item_blocks_all_repricing_without_partial_mutation(self):
        cart = [
            {"type": "jozve", "teacher": "امامی", "grade": "دهم",
             "chapter": "فصل ۱", "print_type": "سیاه‌وسفید", "price": 410_000},
            {"type": "nazari", "chapter": "جزوه حذف‌شده", "grade": "دهم", "price": 600_000},
        ]
        with patch.object(handlers, "get_jozve_price", return_value=500_000), \
             patch.object(handlers, "get_nazari_booklet_price", return_value=None):
            valid, updates, reason = handlers._calculate_current_cart_prices(cart)

        self.assertFalse(valid)
        self.assertEqual(updates, [])
        self.assertIn("قیمت فعلی", reason)
        self.assertEqual(cart[0]["price"], 410_000)
        self.assertEqual(cart[1]["price"], 600_000)

    def test_failed_price_notice_does_not_apply_new_price_or_send_prompt(self):
        now = time.time()
        item = {
            "type": "jozve", "teacher": "امامی", "grade": "دهم",
            "chapter": "فصل ۱", "print_type": "سیاه‌وسفید", "price": 1_000_000,
        }
        user_data = {
            "cart": [item],
            "checkout": {"base_price": 1_000_000, "discount_amount": 0,
                         "discount_code": None, "delivery": "تحویل حضوری", "delivery_fee": 0},
            "draft_created_at": now, "draft_last_activity_at": now,
        }
        query = SimpleNamespace(
            from_user=SimpleNamespace(id=123),
            message=SimpleNamespace(reply_text=AsyncMock(side_effect=RuntimeError("send failed"))),
            answer=AsyncMock(),
        )
        update = SimpleNamespace(callback_query=query)
        context = SimpleNamespace(user_data=user_data)

        with patch.object(handlers, "get_jozve_price", return_value=1_500_000), \
             patch.object(handlers, "_send_payment_prompt", new=AsyncMock()) as prompt:
            state = asyncio.run(handlers.resume_checkout(update, context))

        self.assertEqual(state, handlers.WAITING_RECEIPT)
        self.assertEqual(item["price"], 1_000_000)
        prompt.assert_not_awaited()

if __name__ == "__main__":
    unittest.main()
