import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from sqlite_database import execute, initialize_database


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
                execute(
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
                                    "Latest campus voices" in str(element.value)
                                    for element in app.markdown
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
                                any(
                                    "e=mc²" in str(element.value)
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


if __name__ == "__main__":
    unittest.main()
