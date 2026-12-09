import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from sqlite_database import execute, fetch_all, initialize_database


BASE_DIR = Path(__file__).resolve().parent


class NoticeNavigationTests(unittest.TestCase):
    def test_notice_opens_from_home_and_notice_board(self):
        st.cache_data.clear()
        title = "Registration deadline"
        with tempfile.TemporaryDirectory() as directory:
            database_file = Path(directory) / "notice-board.sqlite3"
            with patch.dict(
                os.environ,
                {
                    "SQLITE_DB_PATH": str(database_file),
                    "ADMIN_EMAIL": "",
                    "ADMIN_PASSWORD": "",
                },
            ):
                initialize_database()
                notice_id = execute(
                    """
                    INSERT INTO notices (title, description, category_id, status)
                    VALUES (?, ?, ?, 'active')
                    """,
                    (title, "Submit the form before the deadline.", 1),
                )
                community_post_id = execute(
                    """
                    INSERT INTO community_posts
                    (title, content, category_id, status)
                    VALUES (?, ?, ?, 'active')
                    """,
                    ("Latest campus voices", "A note from the community.", 1),
                )

                for source_page in ("Home", "University Notices"):
                    with self.subTest(source_page=source_page):
                        app = AppTest.from_file(str(BASE_DIR / "streamlit_app.py"))
                        app.session_state["current_page"] = source_page
                        app.run()

                        self.assertFalse(
                            any(button.key == "navigation-admin" for button in app.button)
                        )
                        if source_page == "Home":
                            self.assertTrue(
                                any(
                                    button.key
                                    == f"open-community-post-{community_post_id}"
                                    for button in app.button
                                )
                            )
                            self.assertTrue(
                                any(
                                    button.key == "home-admin-button"
                                    for button in app.button
                                )
                            )
                        else:
                            self.assertTrue(
                                not any(
                                    "notice-math-motifs" in str(element.value)
                                    for element in app.markdown
                                )
                            )

                        open_button = next(
                            button
                            for button in app.button
                            if button.key == f"open-notice-{notice_id}"
                        )
                        open_button.click().run()

                        self.assertIn(title, [heading.value for heading in app.title])
                        self.assertIn(
                            "Submit the form before the deadline.",
                            [element.value for element in app.markdown],
                        )

                        back_button = next(
                            button
                            for button in app.button
                            if button.key == "back-from-notice"
                        )
                        back_button.click().run()
                        self.assertEqual(
                            app.session_state["current_page"],
                            source_page,
                        )
                        self.assertNotIn(
                            "selected_notice_id",
                            app.session_state,
                        )

    def test_community_posts_open_from_home_and_community_board(self):
        st.cache_data.clear()
        with tempfile.TemporaryDirectory() as directory:
            database_file = Path(directory) / "notice-board.sqlite3"
            with patch.dict(
                os.environ,
                {
                    "SQLITE_DB_PATH": str(database_file),
                    "ADMIN_EMAIL": "",
                    "ADMIN_PASSWORD": "",
                },
            ):
                initialize_database()
                post_id = execute(
                    """
                    INSERT INTO community_posts
                    (title, content, category_id, status)
                    VALUES (?, ?, ?, 'active')
                    """,
                    (
                        "Campus conversation",
                        "A short preview followed by the complete community story.",
                        1,
                    ),
                )

                for source_page in ("Home", "Community"):
                    with self.subTest(source_page=source_page):
                        app = AppTest.from_file(str(BASE_DIR / "streamlit_app.py"))
                        app.session_state["current_page"] = source_page
                        app.run()
                        next(
                            button
                            for button in app.button
                            if button.key == f"open-community-post-{post_id}"
                        ).click().run()

                        self.assertEqual(len(app.exception), 0)
                        self.assertIn(
                            "Campus conversation",
                            [heading.value for heading in app.title],
                        )
                        self.assertTrue(
                            any(field.label == "Add a comment" for field in app.text_area)
                        )
                        next(
                            button
                            for button in app.button
                            if button.key == "back-from-community-post"
                        ).click().run()
                        self.assertEqual(
                            app.session_state["current_page"],
                            source_page,
                        )
                        self.assertNotIn(
                            "selected_community_post_id",
                            app.session_state,
                        )

    def test_admin_can_edit_university_notice(self):
        st.cache_data.clear()
        with tempfile.TemporaryDirectory() as directory:
            database_file = Path(directory) / "notice-board.sqlite3"
            with patch.dict(
                os.environ,
                {
                    "SQLITE_DB_PATH": str(database_file),
                    "ADMIN_EMAIL": "",
                    "ADMIN_PASSWORD": "",
                },
            ):
                initialize_database()
                admin_id = execute(
                    """
                    INSERT INTO users (name, email, password, role)
                    VALUES ('Test Admin', 'edit-test@example.com', 'test', 'admin')
                    """
                )
                notice_id = execute(
                    """
                    INSERT INTO notices (title, description, category_id)
                    VALUES (?, ?, ?)
                    """,
                    ("Original title", "Original description.", 1),
                )

                app = AppTest.from_file(str(BASE_DIR / "streamlit_app.py"))
                app.session_state["current_page"] = "Admin"
                app.session_state["admin"] = {
                    "user_id": admin_id,
                    "name": "Test Admin",
                    "email": "edit-test@example.com",
                    "role": "admin",
                }
                app.session_state["admin_section"] = "Manage Notices"
                app.run()
                next(
                    button
                    for button in app.button
                    if button.key == f"edit-notice-{notice_id}"
                ).click().run()

                next(
                    field
                    for field in app.text_input
                    if field.key == f"edit-notice-title-{notice_id}"
                ).set_value("Updated title")
                next(
                    field
                    for field in app.text_area
                    if field.key == f"edit-notice-description-{notice_id}"
                ).set_value("Updated description.")
                next(
                    button
                    for button in app.button
                    if button.label == "Save changes"
                ).click().run()

                updated_notice = fetch_all(
                    "SELECT title, description FROM notices WHERE notice_id = ?",
                    (notice_id,),
                )
                self.assertEqual(len(app.exception), 0)
                self.assertEqual(
                    updated_notice,
                    [
                        {
                            "title": "Updated title",
                            "description": "Updated description.",
                        }
                    ],
                )


if __name__ == "__main__":
    unittest.main()
