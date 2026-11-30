import tempfile
import unittest
from pathlib import Path

import database


class AnalyticsReportingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db_name = database.DB_NAME
        database.DB_NAME = str(Path(self.tmp.name) / "analytics.db")
        database.create_tables()

    def tearDown(self):
        database.DB_NAME = self.old_db_name
        self.tmp.cleanup()

    def _save_mixed_order(self):
        return database.save_order_with_items(
            user_id=12345,
            items=[
                {
                    "type": "jozve", "teacher": "امامی", "grade": "دوازدهم",
                    "chapter": "فصل ۴", "price": 100, "_analytics_session_id": "sess-book",
                },
                {
                    "type": "exam", "teacher": "قلمچی", "provider": "قلمچی",
                    "grade": "دهم", "subject": "ریاضی", "exam_date": "آزمون آبان",
                    "exam_id": 77, "chapter": "ریاضی - آزمون آبان", "price": 300,
                    "_analytics_session_id": "sess-exam",
                },
            ],
            delivery="تحویل حضوری", address=None, phone="09120000000",
            price=360, discount_amount=40,
        )

    def test_sales_are_split_by_item_and_visible_by_product_after_payment(self):
        order_id = self._save_mixed_order()
        inserted = database.record_order_analytics(
            12345, order_id, 360, [
                {"type": "jozve", "teacher": "امامی", "grade": "دوازدهم",
                 "chapter": "فصل ۴", "price": 100, "_analytics_session_id": "sess-book"},
                {"type": "exam", "teacher": "قلمچی", "provider": "قلمچی",
                 "grade": "دهم", "subject": "ریاضی", "exam_date": "آزمون آبان",
                 "exam_id": 77, "price": 300, "_analytics_session_id": "sess-exam"},
            ]
        )
        self.assertEqual(inserted, 2)
        self.assertEqual(database.record_order_payment_analytics(order_id), 2)

        report = database.get_analytics_report(30)
        paid = {row["section"]: row["paid_amount"] for row in report["sales"]}
        self.assertEqual(paid["booklet"], 90)
        self.assertEqual(paid["exam"], 270)

        products = report["sales_by_product"]
        booklet = next(row for row in products if row["section"] == "booklet")
        exam = next(row for row in products if row["section"] == "exam")
        self.assertEqual((booklet["teacher"], booklet["grade"], booklet["item_key"], booklet["paid_amount"]),
                         ("امامی", "دوازدهم", "فصل ۴", 90))
        self.assertEqual((exam["provider"], exam["grade"], exam["subject"], exam["item_key"], exam["paid_amount"]),
                         ("قلمچی", "دهم", "ریاضی", "آزمون آبان", 270))

    def test_recovery_rebuilds_missing_analytics_from_persisted_order_item_metadata(self):
        order_id = self._save_mixed_order()
        result = database.recover_missing_order_analytics(30)
        self.assertEqual(result["recovered_orders"], 1)
        self.assertEqual(result["recovered_items"], 2)
        self.assertEqual(result["skipped_orders"], 0)
        self.assertEqual(database.recover_missing_order_analytics(30)["recovered_orders"], 0)

        report = database.get_analytics_report(30)
        self.assertEqual(sum(row["ordered_amount"] for row in report["sales"]), 360)
        self.assertEqual({row["section"] for row in report["sales"]}, {"booklet", "exam"})

    def test_checkout_funnel_and_abandoned_products_are_reported_by_session(self):
        events = [
            ("checkout_started", "funnel-a"),
            ("payment_prompt_shown", "funnel-a"),
            ("payment_prompt_expired", "funnel-a"),
            ("checkout_started", "funnel-b"),
            ("payment_prompt_shown", "funnel-b"),
            ("payment_prompt_expired", "funnel-b"),
            ("checkout_resumed", "funnel-b"),
            ("receipt_submitted", "funnel-b"),
        ]
        for event_type, session_id in events:
            database.record_analytics_event(
                12345, session_id, event_type, "booklet",
                teacher="امامی", grade="دهم", item_key="فصل ۱",
            )

        report = database.get_analytics_report(30)
        funnel = next(row for row in report["checkout_funnel"] if row["section"] == "booklet")
        self.assertEqual(funnel["checkout_started_sessions"], 2)
        self.assertEqual(funnel["payment_prompt_sessions"], 2)
        self.assertEqual(funnel["expired_sessions"], 2)
        self.assertEqual(funnel["resumed_sessions"], 1)
        self.assertEqual(funnel["receipt_submitted_sessions"], 1)
        self.assertEqual(funnel["resumed_receipt_sessions"], 1)
        self.assertEqual(funnel["abandoned_sessions"], 1)

        abandoned = report["abandoned_checkouts_by_product"]
        self.assertEqual(len(abandoned), 1)
        self.assertEqual(abandoned[0]["item_key"], "فصل ۱")
        self.assertEqual(abandoned[0]["abandoned_sessions"], 1)

    def test_conversion_counts_sessions_with_orders_not_raw_order_count(self):
        database.record_analytics_event(12345, "sess-book", "section_opened", "booklet")
        database.record_analytics_event(12345, "sess-exam", "section_opened", "exam")
        order_id = self._save_mixed_order()
        database.record_order_analytics(
            12345, order_id, 360, [
                {"type": "jozve", "teacher": "امامی", "grade": "دوازدهم",
                 "chapter": "فصل ۴", "price": 100, "_analytics_session_id": "sess-book"},
                {"type": "exam", "provider": "قلمچی", "grade": "دهم",
                 "subject": "ریاضی", "exam_date": "آزمون آبان", "price": 300,
                 "_analytics_session_id": "sess-exam"},
            ]
        )
        rows = {row["section"]: row for row in database.get_analytics_report(30)["conversion"]}
        self.assertEqual(rows["booklet"]["sessions"], 1)
        self.assertEqual(rows["booklet"]["ordered_sessions"], 1)
        self.assertEqual(rows["exam"]["sessions"], 1)
        self.assertEqual(rows["exam"]["ordered_sessions"], 1)


if __name__ == "__main__":
    unittest.main()
