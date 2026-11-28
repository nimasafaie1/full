#!/usr/bin/env python3
"""Replace only exams and booklets in an existing offline test DB.

Usage:
    python merge_exam_booklet_data.py path\\to\\orders.db path\\to\\chapalma_test_orders.db

The source DB is opened read-only. All other target tables (users, orders,
payments, etc.) are left untouched. The import is transactional.
"""
import sqlite3
import sys
from pathlib import Path


TABLES = ("exams", "booklets")


def import_tables(target_path: str, source_path: str) -> dict:
    target = Path(target_path).resolve()
    source = Path(source_path).resolve()
    if not target.is_file():
        raise FileNotFoundError(f"Target database does not exist: {target}")
    if not source.is_file():
        raise FileNotFoundError(f"Source database does not exist: {source}")
    if target == source:
        raise ValueError("Source and target must be different database files.")

    src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(str(target))
    imported = {}
    try:
        dst.execute("BEGIN IMMEDIATE")
        for table in TABLES:
            definition = src.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
                (table,),
            ).fetchone()
            if not definition or not definition[0]:
                raise RuntimeError(f"Source table missing: {table}")

            target_exists = dst.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (table,),
            ).fetchone()
            if not target_exists:
                dst.execute(definition[0])

            source_columns = [
                row[1] for row in src.execute(f"PRAGMA table_info({table})")
            ]
            target_columns = [
                row[1] for row in dst.execute(f"PRAGMA table_info({table})")
            ]
            if source_columns != target_columns:
                raise RuntimeError(
                    f"Schema mismatch for {table}. "
                    f"Source={source_columns}; target={target_columns}"
                )

            quoted = ",".join('"' + col.replace('"', '""') + '"' for col in source_columns)
            placeholders = ",".join("?" for _ in source_columns)
            rows = src.execute(f"SELECT {quoted} FROM {table}").fetchall()
            dst.execute(f"DELETE FROM {table}")
            dst.executemany(
                f"INSERT INTO {table} ({quoted}) VALUES ({placeholders})",
                rows,
            )
            imported[table] = len(rows)

            indexes = src.execute(
                "SELECT name, sql FROM sqlite_master "
                "WHERE type='index' AND tbl_name=? AND sql IS NOT NULL",
                (table,),
            ).fetchall()
            for name, sql in indexes:
                exists = dst.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='index' AND name=?",
                    (name,),
                ).fetchone()
                if not exists:
                    dst.execute(sql)

        dst.commit()
        return imported
    except Exception:
        dst.rollback()
        raise
    finally:
        dst.close()
        src.close()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(
            "Usage: python merge_exam_booklet_data.py <target_orders.db> <source_exam_booklets.db>"
        )
    counts = import_tables(sys.argv[1], sys.argv[2])
    print("Imported:", ", ".join(f"{name}={count}" for name, count in counts.items()))
    print("Only exams/booklets were replaced; other target tables were preserved.")
