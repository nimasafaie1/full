import tempfile
import unittest
from pathlib import Path
from openpyxl import load_workbook

import database
from export_excel import build_exams_excel, build_orders_excel


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db_name = database.DB_NAME
        database.DB_NAME = str(Path(self.tmp.name) / "export.db")
        database.create_tables()

    def tearDown(self):
        database.DB_NAME = self.old_db_name
        self.tmp.cleanup()

    def test_exam_export_uses_database_connection_and_correct_foreign_label(self):
        database.save_konkur_exam("خارجی", "1404", None, "ریاضی", "q-file", 10)
        output = Path(self.tmp.name) / "exams.xlsx"
        self.assertEqual(build_exams_excel(str(output)), 1)
        wb = load_workbook(output, read_only=True)
        values = [cell for row in wb["لیست آزمون‌ها"].iter_rows(values_only=True) for cell in row]
        self.assertIn("خارجی", values)
        wb.close()

    def test_order_export_includes_multiple_booklet_items(self):
        order_id = database.save_order_with_items(
            user_id=321,
            items=[
                {"teacher": "امامی", "grade": "دهم", "chapter": "فصل ۱", "price": 100},
                {"teacher": "نظری", "grade": "یازدهم", "chapter": "جزوه هندسه", "price": 200},
            ],
            delivery="تحویل حضوری", address=None, phone="09120000000", price=300,
        )
        output = Path(self.tmp.name) / "orders.xlsx"
        self.assertEqual(build_orders_excel(str(output)), 1)
        wb = load_workbook(output, read_only=True)
        rows = list(wb["آیتم‌های سفارش"].iter_rows(values_only=True))
        self.assertEqual(len(rows), 3)  # header + two items
        self.assertEqual(rows[1][0], order_id)
        self.assertEqual(rows[2][0], order_id)
        wb.close()


if __name__ == "__main__":
    unittest.main()
