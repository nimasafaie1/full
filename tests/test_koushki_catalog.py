import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import database
import handlers
from keyboards import (
    koushki_booklet_keyboard,
    koushki_booklet_print_keyboard,
    koushki_booklet_print_from_label,
)


class KoushkiCatalogTests(unittest.IsolatedAsyncioTestCase):
    def _booklet(self, booklet_id, grade, title):
        return {
            "id": booklet_id,
            "teacher": "کوشکی",
            "subject": "فیزیک",
            "grade": grade,
            "chapter": "فصل ۱",
            "title": title,
            "has_bw": 1,
            "has_color": 1,
            "price_bw": 120000,
            "price_color": 190000,
        }

    def test_database_catalog_orders_grades_not_registration_time(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("""
            CREATE TABLE booklets (
                id INTEGER PRIMARY KEY,
                teacher TEXT, subject TEXT, grade TEXT, chapter TEXT, title TEXT,
                has_bw INTEGER, has_color INTEGER, price_bw INTEGER, price_color INTEGER
            )
        """)
        # عمداً به ترتیب دوازدهم، یازدهم، دهم ثبت شده‌اند.
        conn.executemany(
            "INSERT INTO booklets VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (1, "کوشکی", "فیزیک", "دوازدهم", "فصل ۱", "ویژگی مواد", 1, 0, 300000, None),
                (2, "کوشکی", "فیزیک", "یازدهم", "فصل ۱", "جریان الکتریکی", 1, 0, 200000, None),
                (3, "کوشکی", "فیزیک", "دهم", "فصل ۱", "الکتریسیته ساکن", 1, 0, 100000, None),
            ],
        )
        with patch("database.connect", return_value=conn):
            rows = database.get_booklets_by_teacher("کوشکی")
        self.assertEqual([row["grade"] for row in rows], ["دهم", "یازدهم", "دوازدهم"])
        self.assertEqual(
            [row["title"] for row in rows],
            ["الکتریسیته ساکن", "جریان الکتریکی", "ویژگی مواد"],
        )

    async def test_teacher_button_opens_booklet_list_without_grade_step(self):
        booklets = [
            self._booklet(3, "دهم", "الکتریسیته ساکن"),
            self._booklet(2, "یازدهم", "جریان الکتریکی"),
            self._booklet(1, "دوازدهم", "ویژگی مواد"),
        ]
        message = SimpleNamespace(text="📗 جزوه استاد کوشکی", reply_text=AsyncMock())
        update = SimpleNamespace(message=message)
        context = SimpleNamespace(user_data={})

        with patch("handlers._handle_restart", new=AsyncMock(return_value=None)), \
             patch("handlers._start_analytics_session"), \
             patch("handlers._track_analytics"), \
             patch("handlers.teacher_from_label", return_value="کوشکی"), \
             patch("handlers.get_booklets_by_teacher", return_value=booklets):
            state = await handlers.choose_teacher(update, context)

        self.assertEqual(state, handlers.CHOOSING_KOUSHKI_BOOKLET)
        self.assertEqual(context.user_data["order"]["teacher"], "کوشکی")
        self.assertEqual(context.user_data["koushki_booklets"], booklets)
        message.reply_text.assert_awaited_once()
        markup = message.reply_text.await_args.kwargs["reply_markup"]
        labels = [row[0].text for row in markup.keyboard]
        self.assertEqual(labels[:3], [
            "📗 دهم | فیزیک | الکتریسیته ساکن (فصل ۱)",
            "📗 یازدهم | فیزیک | جریان الکتریکی (فصل ۱)",
            "📗 دوازدهم | فیزیک | ویژگی مواد (فصل ۱)",
        ])

    def test_print_keyboard_shows_only_registered_print_versions(self):
        booklet = self._booklet(1, "دهم", "الکتریسیته ساکن")
        booklet["has_color"] = 0
        booklet["price_color"] = None
        markup = koushki_booklet_print_keyboard(booklet)
        labels = [row[0].text for row in markup.keyboard]
        self.assertEqual(labels[0], "⚫ سیاه‌وسفید — ۱۲۰٬۰۰۰ تومان")
        self.assertNotIn("🌈 رنگی", " ".join(labels))
        self.assertEqual(
            koushki_booklet_print_from_label(labels[0], booklet),
            ("سیاه‌وسفید", 120000),
        )

    async def test_selected_booklet_price_is_refreshed_by_its_id(self):
        item = {
            "type": "jozve",
            "teacher": "کوشکی",
            "grade": "دهم",
            "subject": "فیزیک",
            "chapter": "فصل ۱",
            "title": "الکتریسیته ساکن",
            "booklet_id": 45,
            "print_type": "سیاه‌وسفید",
            "price": 100000,
        }
        booklet = self._booklet(45, "دهم", "الکتریسیته ساکن")
        booklet["price_bw"] = 125000
        with patch("handlers.get_booklet_by_id", return_value=booklet):
            ok, updates, error = handlers._calculate_current_cart_prices([item])
        self.assertTrue(ok, error)
        self.assertEqual(updates[0]["new_price"], 125000)


if __name__ == "__main__":
    unittest.main()
