import os
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from sqlite_database import execute, fetch_all, initialize_database


class SQLiteDatabaseTests(unittest.TestCase):
    def test_initialization_and_dictionary_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            database_file = Path(directory) / "nested" / "notice-board.sqlite3"
            with patch.dict(os.environ, {"SQLITE_DB_PATH": str(database_file)}):
                initialize_database()
                initialize_database()
                category_id = execute(
                    "INSERT INTO categories (category_name) VALUES (?)",
                    ("Events",),
                )
                rows = fetch_all(
                    "SELECT category_id, category_name FROM categories WHERE category_id = ?",
                    (category_id,),
                )
                notice_id = execute(
                    "INSERT INTO notices (title, expiry_date) VALUES (?, ?)",
                    ("Registration", date(2026, 12, 31)),
                )
                notice = fetch_all(
                    "SELECT expiry_date FROM notices WHERE notice_id = ?",
                    (notice_id,),
                )

            self.assertEqual(rows, [{"category_id": category_id, "category_name": "Events"}])
            self.assertEqual(notice, [{"expiry_date": "2026-12-31"}])

    def test_foreign_keys_reject_comments_for_missing_posts(self):
        with tempfile.TemporaryDirectory() as directory:
            database_file = Path(directory) / "notice-board.sqlite3"
            with patch.dict(os.environ, {"SQLITE_DB_PATH": str(database_file)}):
                initialize_database()
                with self.assertRaises(sqlite3.IntegrityError):
                    execute(
                        "INSERT INTO community_comments (post_id, comment_text) VALUES (?, ?)",
                        (999, "This post does not exist"),
                    )


if __name__ == "__main__":
    unittest.main()
