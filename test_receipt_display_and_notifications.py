import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import handlers


class ReceiptDisplayTests(unittest.TestCase):
    def test_item_line_includes_print_type(self):
        color = handlers._item_line({
            "type": "jozve", "teacher": "امامی", "grade": "دهم",
            "chapter": "فصل ۱", "print_type": "رنگی", "price": 620000,
        })
        bw = handlers._item_line({
            "type": "jozve", "teacher": "امامی", "grade": "دوازدهم",
            "chapter": "فصل ۲", "print_type": "سیاه‌وسفید", "price": 450000,
        })
        self.assertIn("رنگی", color)
        self.assertIn("سیاه‌وسفید", bw)


class PaymentCallbackTests(unittest.TestCase):
    def make_update(self, callback_data, payment):
        message = SimpleNamespace(
            chat_id=handlers.GROUP_ID,
            message_id=payment["group_message_id"],
            reply_text=AsyncMock(),
        )
        query = SimpleNamespace(
            data=callback_data,
            message=message,
            answer=AsyncMock(),
            edit_message_reply_markup=AsyncMock(),
        )
        return SimpleNamespace(callback_query=query, effective_user=SimpleNamespace(id=123)), query

    def test_reject_callback_is_acknowledged_before_rejection_keyboard_edit(self):
        payment = {
            "id": 9, "order_id": "4", "user_chat_id": 123,
            "group_message_id": 700, "confirmed": 0, "rejected": 0,
        }
        update, query = self.make_update("pay:reject:9", payment)
        context = SimpleNamespace(bot=SimpleNamespace(send_message=AsyncMock()))

        with patch.object(handlers, "_require_admin", new=AsyncMock(return_value=True)), \
             patch("database.get_payment_by_id", return_value=payment), \
             patch("database.get_order_by_id") as get_order:
            asyncio.run(handlers.handle_payment_callback(update, context))

        query.answer.assert_awaited_once_with()
        query.edit_message_reply_markup.assert_awaited_once()
        get_order.assert_not_called()

    def test_rejection_reason_sends_resubmit_button_to_customer(self):
        payment = {
            "id": 10, "order_id": "5", "user_chat_id": 123,
            "group_message_id": 701, "confirmed": 0, "rejected": 0,
        }
        update, query = self.make_update("pay:reason:10:unreadable", payment)
        send_message = AsyncMock()
        context = SimpleNamespace(bot=SimpleNamespace(send_message=send_message))

        with patch.object(handlers, "_require_admin", new=AsyncMock(return_value=True)), \
             patch("database.get_payment_by_id", return_value=payment), \
             patch("database.reject_payment", return_value=True):
            asyncio.run(handlers.handle_payment_callback(update, context))

        query.answer.assert_awaited_once_with()
        send_message.assert_awaited_once()
        markup = send_message.await_args.kwargs["reply_markup"]
        button = markup.inline_keyboard[0][0]
        self.assertEqual(button.text, "🔁 ارسال مجدد فیش")
        self.assertEqual(button.callback_data, "resubmit:5:10")


if __name__ == "__main__":
    unittest.main()
