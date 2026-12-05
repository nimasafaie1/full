import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import handlers
from keyboards import add_more_keyboard


class CartInlineKeyboardTests(unittest.IsolatedAsyncioTestCase):
    def _callback_update(self, data, message_id=501):
        message = SimpleNamespace(
            message_id=message_id,
            reply_text=AsyncMock(),
        )
        query = SimpleNamespace(
            data=data,
            message=message,
            answer=AsyncMock(),
            edit_message_reply_markup=AsyncMock(),
        )
        update = SimpleNamespace(
            callback_query=query,
            effective_user=SimpleNamespace(id=12345),
        )
        return update, query, message

    def test_cart_keyboard_has_two_inline_actions_bound_to_token(self):
        keyboard = add_more_keyboard("0123456789abcdef")
        self.assertEqual(len(keyboard.inline_keyboard), 2)
        self.assertEqual([len(row) for row in keyboard.inline_keyboard], [1, 1])
        callbacks = [button.callback_data for row in keyboard.inline_keyboard for button in row]
        self.assertEqual(callbacks, [
            "cart:add:0123456789abcdef",
            "cart:finish:0123456789abcdef",
        ])

    async def test_cart_prompt_saves_message_id_and_one_time_token(self):
        prompt = SimpleNamespace(message_id=501)
        message = SimpleNamespace(reply_text=AsyncMock(side_effect=[None, prompt]))
        update = SimpleNamespace(message=message)
        context = SimpleNamespace(user_data={
            "cart": [{"type": "exam", "chapter": "آزمون", "price": 1000}]
        })

        state = await handlers._show_add_more_prompt(update, context)

        self.assertEqual(state, handlers.CHOOSING_ADD_MORE)
        self.assertEqual(context.user_data["cart_prompt_message_id"], 501)
        self.assertEqual(len(context.user_data["cart_prompt_token"]), 16)
        self.assertEqual(message.reply_text.await_count, 2)
        self.assertIsInstance(message.reply_text.await_args_list[0].kwargs["reply_markup"],
                              handlers.ReplyKeyboardRemove)
        markup = message.reply_text.await_args_list[1].kwargs["reply_markup"]
        self.assertEqual(markup.inline_keyboard[0][0].callback_data,
                         "cart:add:" + context.user_data["cart_prompt_token"])

    async def test_add_action_consumes_token_removes_buttons_and_enters_catalog(self):
        token = "0123456789abcdef"
        context = SimpleNamespace(user_data={
            "cart": [{"type": "exam", "chapter": "آزمون", "price": 1000}],
            "cart_prompt_token": token,
            "cart_prompt_message_id": 501,
        })
        update, query, message = self._callback_update(f"cart:add:{token}")

        state = await handlers.handle_cart_action(update, context)

        self.assertEqual(state, handlers.ORDER_ENTRY)
        self.assertNotIn("cart_prompt_token", context.user_data)
        self.assertNotIn("cart_prompt_message_id", context.user_data)
        query.answer.assert_awaited_once_with()
        query.edit_message_reply_markup.assert_awaited_once_with(reply_markup=None)
        message.reply_text.assert_awaited_once()

    async def test_repeated_action_is_rejected_without_second_side_effect(self):
        token = "0123456789abcdef"
        context = SimpleNamespace(user_data={
            "cart": [{"type": "exam", "chapter": "آزمون", "price": 1000}],
            "cart_prompt_token": token,
            "cart_prompt_message_id": 501,
        })
        update, query, message = self._callback_update(f"cart:add:{token}")

        first_state = await handlers.handle_cart_action(update, context)
        second_state = await handlers.handle_cart_action(update, context)

        self.assertEqual(first_state, handlers.ORDER_ENTRY)
        self.assertEqual(second_state, handlers.CHOOSING_ADD_MORE)
        self.assertEqual(message.reply_text.await_count, 1)
        query.answer.assert_any_await("این دکمه قبلاً استفاده شده یا دیگر معتبر نیست.", show_alert=True)

    async def test_old_message_cannot_consume_current_cart_token(self):
        token = "0123456789abcdef"
        context = SimpleNamespace(user_data={
            "cart": [{"type": "exam", "chapter": "آزمون", "price": 1000}],
            "cart_prompt_token": token,
            "cart_prompt_message_id": 777,
        })
        update, query, message = self._callback_update(f"cart:add:{token}", message_id=501)

        state = await handlers.handle_cart_action(update, context)

        self.assertEqual(state, handlers.CHOOSING_ADD_MORE)
        self.assertEqual(context.user_data["cart_prompt_token"], token)
        query.edit_message_reply_markup.assert_not_awaited()
        message.reply_text.assert_not_awaited()

    async def test_finish_action_starts_checkout_once_and_keeps_cart(self):
        token = "0123456789abcdef"
        cart = [{"type": "exam", "chapter": "آزمون", "price": 125000}]
        context = SimpleNamespace(user_data={
            "cart": cart,
            "cart_prompt_token": token,
            "cart_prompt_message_id": 501,
        })
        update, query, message = self._callback_update(f"cart:finish:{token}")

        with patch("handlers._record_checkout_cart_events") as record_events:
            state = await handlers.handle_cart_action(update, context)

        self.assertEqual(state, handlers.CHOOSING_DELIVERY)
        self.assertEqual(context.user_data["cart"], cart)
        self.assertEqual(context.user_data["checkout"]["price"], 125000)
        record_events.assert_called_once_with(12345, context.user_data, "checkout_started")
        query.edit_message_reply_markup.assert_awaited_once_with(reply_markup=None)
        message.reply_text.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
