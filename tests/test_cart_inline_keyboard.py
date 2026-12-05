import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telegram import ReplyKeyboardMarkup
import handlers
from keyboards import add_more_keyboard


class CartReplyKeyboardTests(unittest.IsolatedAsyncioTestCase):
    def test_collection_cart_summary_uses_short_title_but_confirmation_stays_detailed(self):
        item = {
            "type": "collection",
            "title": "مجموعه امتحانات شیمی فصل اول",
            "subject": "شیمی",
            "collection_chapter": "فصل اول",
            "print_type": "سیاه‌وسفید - پشت‌ورو",
            "binding": "سیمی",
            "quantity": 1,
            "price": 742500,
        }

        summary = handlers._cart_summary_line(item)
        confirmation = handlers._item_line(item)

        self.assertIn("مجموعه شیمی فصل اول", summary)
        self.assertNotIn("امتحانات", summary)
        self.assertIn("سیاه‌وسفید - پشت‌ورو", summary)
        self.assertIn("سیمی", summary)
        self.assertIn("مجموعه امتحانات شیمی فصل اول", confirmation)
        self.assertIn("قیمت هر نسخه", confirmation)

    def test_cart_keyboard_restores_previous_reply_buttons(self):
        keyboard = add_more_keyboard()
        self.assertIsInstance(keyboard, ReplyKeyboardMarkup)
        self.assertEqual(keyboard.keyboard[0][0].text, handlers.ADD_MORE_BUTTON)
        self.assertEqual(keyboard.keyboard[1][0].text, handlers.FINISH_ORDER_BUTTON)

    async def test_cart_prompt_uses_reply_keyboard_and_preserves_cart(self):
        cart = [{"type": "exam", "chapter": "آزمون", "price": 1000}]
        message = SimpleNamespace(reply_text=AsyncMock())
        update = SimpleNamespace(message=message)
        context = SimpleNamespace(user_data={"cart": cart})

        state = await handlers._show_add_more_prompt(update, context)

        self.assertEqual(state, handlers.CHOOSING_ADD_MORE)
        message.reply_text.assert_awaited_once()
        markup = message.reply_text.await_args.kwargs["reply_markup"]
        self.assertIsInstance(markup, handlers.ReplyKeyboardMarkup)
        self.assertEqual(context.user_data["cart"], cart)
        self.assertNotIn("cart_prompt_token", context.user_data)
        self.assertNotIn("cart_prompt_message_id", context.user_data)

    async def test_finish_reply_button_starts_checkout_and_keeps_cart(self):
        cart = [{"type": "exam", "chapter": "آزمون", "price": 125000}]
        message = SimpleNamespace(
            text=handlers.FINISH_ORDER_BUTTON,
            reply_text=AsyncMock(),
        )
        update = SimpleNamespace(
            message=message,
            effective_user=SimpleNamespace(id=12345),
        )
        context = SimpleNamespace(user_data={"cart": cart})

        with patch("handlers._record_checkout_cart_events") as record_events:
            state = await handlers.choose_add_more(update, context)

        self.assertEqual(state, handlers.CHOOSING_DELIVERY)
        self.assertEqual(context.user_data["cart"], cart)
        self.assertEqual(context.user_data["checkout"]["price"], 125000)
        record_events.assert_called_once_with(12345, context.user_data, "checkout_started")

    async def test_add_more_reply_button_keeps_cart_and_enters_catalog(self):
        cart = [{"type": "exam", "chapter": "آزمون", "price": 125000}]
        message = SimpleNamespace(
            text=handlers.ADD_MORE_BUTTON,
            reply_text=AsyncMock(),
        )
        update = SimpleNamespace(message=message)
        context = SimpleNamespace(user_data={"cart": cart})

        state = await handlers.choose_add_more(update, context)

        self.assertEqual(state, handlers.ORDER_ENTRY)
        self.assertEqual(context.user_data["cart"], cart)
        message.reply_text.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
