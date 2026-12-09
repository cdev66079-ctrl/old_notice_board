import os
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from sqlite_database import (
    create_admin_if_missing,
    delete_community_post,
    execute,
    fetch_all,
    initialize_database,
)


class SQLiteDatabaseTests(unittest.TestCase):
    def test_initialization_and_dictionary_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            database_file = Path(directory) / "nested" / "notice-board.sqlite3"
            with patch.dict(os.environ, {"SQLITE_DB_PATH": str(database_file)}):
                initialize_database()
                initialize_database()
                categories = fetch_all("SELECT category_name FROM categories")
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
            self.assertEqual(len(categories), 8)
            self.assertEqual(notice, [{"expiry_date": "2026-12-31"}])

    def test_initial_admin_is_created_once(self):
        with tempfile.TemporaryDirectory() as directory:
            database_file = Path(directory) / "notice-board.sqlite3"
            with patch.dict(os.environ, {"SQLITE_DB_PATH": str(database_file)}):
                initialize_database()
                created = create_admin_if_missing(
                    "University Admin",
                    "admin@example.com",
                    "pbkdf2_hash",
                )
                created_again = create_admin_if_missing(
                    "Another Admin",
                    "another@example.com",
                    "another_hash",
                )
                admins = fetch_all(
                    "SELECT name, email, role FROM users WHERE role = 'admin'"
                )

            self.assertTrue(created)
            self.assertFalse(created_again)
            self.assertEqual(
                admins,
                [
                    {
                        "name": "University Admin",
                        "email": "admin@example.com",
                        "role": "admin",
                    }
                ],
            )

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

    def test_deleting_community_post_removes_comments_and_returns_attachment(self):
        with tempfile.TemporaryDirectory() as directory:
            database_file = Path(directory) / "notice-board.sqlite3"
            with patch.dict(os.environ, {"SQLITE_DB_PATH": str(database_file)}):
                initialize_database()
                post_id = execute(
                    "INSERT INTO community_posts (title, attachment) VALUES (?, ?)",
                    ("Campus update", "media/community/photo.jpg"),
                )
                execute(
                    """
                    INSERT INTO community_comments (post_id, comment_text)
                    VALUES (?, ?)
                    """,
                    (post_id, "Thanks for sharing."),
                )

                attachment = delete_community_post(post_id)
                posts = fetch_all(
                    "SELECT post_id FROM community_posts WHERE post_id = ?",
                    (post_id,),
                )
                comments = fetch_all(
                    "SELECT comment_id FROM community_comments WHERE post_id = ?",
                    (post_id,),
                )
                missing_post_attachment = delete_community_post(9999)

            self.assertEqual(attachment, "media/community/photo.jpg")
            self.assertEqual(posts, [])
            self.assertEqual(comments, [])
            self.assertIsNone(missing_post_attachment)


if __name__ == "__main__":
    unittest.main()
