import tempfile
import unittest
from pathlib import Path

import database


class PaymentLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db_name = database.DB_NAME
        database.DB_NAME = str(Path(self.tmp.name) / "test_orders.db")
        database.create_tables()

    def tearDown(self):
        database.DB_NAME = self.old_db_name
        self.tmp.cleanup()

    def make_order(self, delivery="تحویل حضوری"):
        return database.save_order_with_items(
            user_id=123,
            items=[{"teacher": "امامی", "grade": "دهم", "chapter": "فصل ۱", "price": 100}],
            delivery=delivery,
            address=None if delivery == "تحویل حضوری" else "آدرس آزمایشی",
            phone="09120000000",
            price=100,
        )

    def order_status(self, order_id):
        return database.get_order_by_id(order_id)["status"]

    def test_rejected_attempt_is_preserved_and_resubmission_uses_same_order(self):
        order_id = self.make_order()
        first_id = database.save_payment(order_id, 123, 501)
        self.assertTrue(database.reject_payment(first_id, "فیش ناخوانا"))
        self.assertFalse(database.confirm_payment(first_id))
        self.assertEqual(self.order_status(order_id), "پرداخت رد شد")

        second_id = database.save_payment(order_id, 123, 502)
        self.assertGreater(second_id, first_id)
        self.assertEqual(self.order_status(order_id), "در انتظار پرداخت")
        latest = database.get_payment_by_order(order_id)
        self.assertEqual(latest["id"], second_id)
        self.assertTrue(database.confirm_payment(second_id))
        self.assertEqual(self.order_status(order_id), "پرداخت تایید شد")
        self.assertEqual(database.get_payment_by_id(first_id)["rejection_reason"], "فیش ناخوانا")

    def test_payment_confirmation_does_not_advance_fulfillment(self):
        order_id = self.make_order()
        payment_id = database.save_payment(order_id, 123, 601)
        self.assertTrue(database.confirm_payment(payment_id))
        self.assertEqual(self.order_status(order_id), "پرداخت تایید شد")
        payment = database.get_payment_by_id(payment_id)
        self.assertEqual(payment["ready_for_pickup"], 0)
        self.assertEqual(payment["handed_over"], 0)
        self.assertEqual(payment["shipped"], 0)

    def test_pickup_requires_ready_then_handover_and_cannot_be_shipped(self):
        order_id = self.make_order("تحویل حضوری")
        payment_id = database.save_payment(order_id, 123, 701)
        self.assertFalse(database.mark_order_ready_for_pickup(payment_id))
        self.assertTrue(database.confirm_payment(payment_id))
        self.assertTrue(database.mark_order_ready_for_pickup(payment_id))
        self.assertEqual(self.order_status(order_id), "آماده تحویل")
        self.assertFalse(database.mark_order_shipped(payment_id))
        self.assertTrue(database.mark_order_handed_over(payment_id))
        self.assertEqual(self.order_status(order_id), "تحویل حضوری انجام شد")
        self.assertFalse(database.mark_order_handed_over(payment_id))


    def test_multi_booklet_cart_stays_one_order_with_all_items(self):
        order_id = database.save_order_with_items(
            user_id=123,
            items=[
                {"teacher": "امامی", "grade": "دهم", "chapter": "فصل ۱", "price": 100},
                {"teacher": "نظری", "grade": "یازدهم", "chapter": "جزوه هندسه", "price": 200},
            ],
            delivery="تحویل حضوری", address=None, phone="09120000000", price=300,
        )
        conn = database.connect()
        try:
            order = conn.execute("SELECT copies FROM orders WHERE id = ?", (order_id,)).fetchone()
            items = conn.execute("SELECT COUNT(*) FROM order_items WHERE order_id = ?", (order_id,)).fetchone()
        finally:
            conn.close()
        self.assertEqual(order[0], 2)
        self.assertEqual(items[0], 2)

    def test_shipping_order_can_only_be_marked_shipped_after_confirmation(self):
        order_id = self.make_order("ارسال به آدرس شخصی")
        payment_id = database.save_payment(order_id, 123, 801)
        self.assertFalse(database.mark_order_shipped(payment_id))
        self.assertTrue(database.confirm_payment(payment_id))
        self.assertFalse(database.mark_order_ready_for_pickup(payment_id))
        self.assertTrue(database.mark_order_shipped(payment_id))
        self.assertEqual(self.order_status(order_id), "ارسال شد")
        self.assertFalse(database.mark_order_shipped(payment_id))


if __name__ == "__main__":
    unittest.main()
