import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import streamlit as st
from streamlit.testing.v1 import AppTest

from sqlite_database import execute, initialize_database


BASE_DIR = Path(__file__).resolve().parent


class CommunityBoardTests(unittest.TestCase):
    def test_community_post_image_can_be_opened(self):
        st.cache_data.clear()
        with tempfile.TemporaryDirectory(
            dir=BASE_DIR,
            prefix=".community-test-",
        ) as directory:
            database_file = Path(directory) / "community.sqlite3"
            image_file = Path(directory) / "pinned-image.png"
            Image.new("RGB", (4, 4), color=(200, 30, 30)).save(image_file)
            image_path = image_file.relative_to(BASE_DIR).as_posix()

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
                    (title, content, category_id, attachment, attachment_type, status)
                    VALUES (?, ?, ?, ?, 'image', 'active')
                    """,
                    (
                        "Community photo",
                        "A photo shared with the community.",
                        1,
                        image_path,
                    ),
                )

                app = AppTest.from_file(str(BASE_DIR / "streamlit_app.py"))
                app.session_state["current_page"] = "Community"
                app.run()

                self.assertEqual(len(app.exception), 0)
                self.assertTrue(
                    any(
                        "Community photo" in str(element.value)
                        for element in app.markdown
                    )
                )
                images_before_open = len(app.get("image"))
                view_button = next(
                    button
                    for button in app.button
                    if button.key == f"view-community-image-{post_id}"
                )
                view_button.click().run()

                self.assertEqual(len(app.exception), 0)
                self.assertEqual(
                    len(app.get("image")),
                    images_before_open + 1,
                )
                self.assertTrue(
                    any(
                        "**Community photo**" in str(element.value)
                        for element in app.markdown
                    )
                )


if __name__ == "__main__":
    unittest.main()
