import tempfile
import unittest
from pathlib import Path

import database


class ArmanDatabaseQueryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db_name = database.DB_NAME
        database.DB_NAME = str(Path(self.tmp.name) / "arman.db")
        database.create_tables()

    def tearDown(self):
        database.DB_NAME = self.old_db_name
        self.tmp.cleanup()

    def test_subjectless_arman_query_returns_dates_for_selected_grade_only(self):
        conn = database.connect()
        try:
            conn.executemany(
                "INSERT INTO exams (provider, subject, grade, exam_date, question_pages) VALUES (?, ?, ?, ?, ?)",
                [
                    ("آرمان", "ریاضی", "دهم", "۱ آبان ۱۴۰۵", 10),
                    ("آرمان", "فیزیک", "دهم", "۲ آبان ۱۴۰۵", 12),
                    ("آرمان", "زیست", "یازدهم", "۳ آبان ۱۴۰۵", 14),
                    ("قلمچی", "ریاضی", "دهم", "۴ آبان ۱۴۰۵", 16),
                ],
            )
            conn.commit()
        finally:
            conn.close()

        dates = database.get_unique_exam_dates("آرمان", None, "دهم")
        self.assertEqual({row["exam_date"] for row in dates}, {"۱ آبان ۱۴۰۵", "۲ آبان ۱۴۰۵"})


if __name__ == "__main__":
    unittest.main()
