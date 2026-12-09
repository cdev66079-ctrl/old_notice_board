import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import streamlit as st
from streamlit.testing.v1 import AppTest

from sqlite_database import execute, fetch_all, initialize_database


BASE_DIR = Path(__file__).resolve().parent


def make_test_image():
    image = BytesIO()
    Image.new("RGB", (4, 4), color=(200, 30, 30)).save(image, format="PNG")
    return image.getvalue()


class ImagePinTests(unittest.TestCase):
    def test_community_image_can_be_pinned_without_text(self):
        st.cache_data.clear()
        with tempfile.TemporaryDirectory(
            dir=BASE_DIR,
            prefix=".image-pin-test-",
        ) as directory:
            database_file = Path(directory) / "community.sqlite3"
            with patch.dict(
                os.environ,
                {
                    "SQLITE_DB_PATH": str(database_file),
                    "ADMIN_EMAIL": "",
                    "ADMIN_PASSWORD": "",
                },
            ):
                initialize_database()
                app = AppTest.from_file(str(BASE_DIR / "streamlit_app.py"))
                app.session_state["current_page"] = "Community"
                app.run()

                app.file_uploader[0].upload(
                    "community.png",
                    make_test_image(),
                    "image/png",
                )
                next(
                    button
                    for button in app.form_submit_button
                    if button.label == "Pin Something"
                ).click().run()

                posts = fetch_all(
                    """
                    SELECT title, content, attachment_type, post_type, attachment
                    FROM community_posts
                    """
                )
                if posts and posts[0]["attachment"]:
                    self.addCleanup(
                        (BASE_DIR / posts[0]["attachment"]).unlink,
                        missing_ok=True,
                    )
                self.assertEqual(len(posts), 1)
                self.assertEqual(posts[0]["title"], "Community image")
                self.assertEqual(posts[0]["content"], "")
                self.assertEqual(posts[0]["attachment_type"], "image")
                self.assertEqual(posts[0]["post_type"], "image")
                self.assertTrue((BASE_DIR / posts[0]["attachment"]).is_file())
                self.assertTrue(
                    any(
                        button.key == "view-community-image-1"
                        for button in app.button
                    )
                )

    def test_notice_image_can_be_published_without_text(self):
        st.cache_data.clear()
        with tempfile.TemporaryDirectory(
            dir=BASE_DIR,
            prefix=".image-pin-test-",
        ) as directory:
            database_file = Path(directory) / "notices.sqlite3"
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
                    VALUES ('Test Admin', 'image-test@example.com', 'test', 'admin')
                    """
                )
                app = AppTest.from_file(str(BASE_DIR / "streamlit_app.py"))
                app.session_state["current_page"] = "Admin"
                app.session_state["admin"] = {
                    "user_id": admin_id,
                    "name": "Test Admin",
                    "email": "image-test@example.com",
                    "role": "admin",
                }
                app.session_state["admin_section"] = "Create Notice"
                app.run()

                app.file_uploader[0].upload(
                    "notice.png",
                    make_test_image(),
                    "image/png",
                )
                next(
                    button
                    for button in app.form_submit_button
                    if button.label == "Publish notice"
                ).click().run()

                notices = fetch_all(
                    """
                    SELECT notice_id, title, description, attachment_type, post_type,
                           attachment
                    FROM notices
                    """
                )
                if notices and notices[0]["attachment"]:
                    self.addCleanup(
                        (BASE_DIR / notices[0]["attachment"]).unlink,
                        missing_ok=True,
                    )
                self.assertEqual(len(notices), 1)
                self.assertEqual(notices[0]["title"], "Image notice")
                self.assertEqual(notices[0]["description"], "")
                self.assertEqual(notices[0]["attachment_type"], "image")
                self.assertEqual(notices[0]["post_type"], "image")
                self.assertTrue((BASE_DIR / notices[0]["attachment"]).is_file())

                notice_id = notices[0]["notice_id"]
                images_before_board = len(app.get("image"))
                app.session_state["current_page"] = "Home"
                app.run()
                self.assertTrue(
                    any(
                        button.key == f"open-notice-{notice_id}"
                        for button in app.button
                    )
                )
                self.assertGreater(
                    len(app.get("image")),
                    images_before_board,
                )


if __name__ == "__main__":
    unittest.main()
