import sqlite3
import tempfile
import unittest
from pathlib import Path

import database


class PaymentSchemaMigrationTests(unittest.TestCase):
    def test_legacy_payments_table_gets_new_lifecycle_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "legacy.db")
            conn = sqlite3.connect(db_path)
            conn.execute("""
                CREATE TABLE payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id INTEGER,
                    user_chat_id INTEGER,
                    group_message_id INTEGER,
                    confirmed INTEGER DEFAULT 0,
                    shipped INTEGER DEFAULT 0,
                    reminded INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.commit()
            conn.close()

            old_db_name = database.DB_NAME
            database.DB_NAME = db_path
            try:
                database.create_tables()
                conn = database.connect()
                columns = {row[1] for row in conn.execute("PRAGMA table_info(payments)").fetchall()}
                conn.close()
            finally:
                database.DB_NAME = old_db_name

        self.assertTrue({
            "rejected", "rejection_reason", "rejected_at",
            "ready_for_pickup", "handed_over",
        }.issubset(columns))


if __name__ == "__main__":
    unittest.main()
