from pathlib import Path
import hashlib
import hmac
import os
import sqlite3
import secrets
import uuid
import base64

import streamlit as st
from dotenv import load_dotenv
from streamlit.errors import StreamlitSecretNotFoundError

from sqlite_database import (
    create_admin_if_missing,
    execute,
    fetch_all,
    initialize_database,
)


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def setting(name):
    if name in os.environ:
        return os.environ[name]
    try:
        return st.secrets.get(name)
    except StreamlitSecretNotFoundError:
        return None


def bootstrap_admin_account():
    if fetch_all("SELECT user_id FROM users WHERE role = 'admin' LIMIT 1"):
        return

    email = setting("ADMIN_EMAIL")
    password = setting("ADMIN_PASSWORD")
    if not email or not password:
        return

    email = email.strip()
    if not email:
        return

    iterations = 600_000
    salt = secrets.token_urlsafe(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    )
    password_hash = (
        f"pbkdf2_sha256${iterations}${salt}${base64.b64encode(digest).decode('ascii')}"
    )
    create_admin_if_missing(
        setting("ADMIN_NAME") or "University Admin",
        email,
        password_hash,
    )


def verify_password(raw_password, stored_password):
    if not stored_password:
        return False
    if not stored_password.startswith("pbkdf2_"):
        return hmac.compare_digest(raw_password, stored_password)

    try:
        algorithm, iterations, salt, expected = stored_password.split("$", 3)
        digest_name = algorithm.removeprefix("pbkdf2_")
        digest = hashlib.pbkdf2_hmac(
            digest_name,
            raw_password.encode(),
            salt.encode(),
            int(iterations),
        )
        actual = base64.b64encode(digest).decode()
        return hmac.compare_digest(actual, expected)
    except (ValueError, AttributeError):
        return False


@st.cache_data(ttl=30)
def get_notices():
    try:
        return fetch_all(
            """
            SELECT n.*, c.category_name
            FROM notices n
            LEFT JOIN categories c ON n.category_id = c.category_id
            WHERE n.status = 'active'
              AND (n.expiry_date IS NULL OR n.expiry_date >= date('now'))
            ORDER BY n.posted_at DESC
            """
        )
    except sqlite3.Error as exc:
        st.session_state["database_error"] = str(exc)
        return []


@st.cache_data(ttl=30)
def get_categories():
    try:
        return fetch_all("SELECT * FROM categories ORDER BY category_name")
    except sqlite3.Error as exc:
        st.session_state["database_error"] = str(exc)
        return []


@st.cache_data(ttl=30)
def get_posts():
    try:
        return fetch_all(
            """
            SELECT cp.*,
                   COALESCE(cp.display_name, u.name, 'Anonymous') AS poster_name,
                   c.category_name
            FROM community_posts cp
            LEFT JOIN users u ON cp.posted_by = u.user_id
            LEFT JOIN categories c ON cp.category_id = c.category_id
            WHERE cp.status = 'active'
            ORDER BY cp.posted_at DESC
            """
        )
    except sqlite3.Error as exc:
        st.session_state["database_error"] = str(exc)
        return []


def get_comments(post_id):
    try:
        return fetch_all(
            """
            SELECT cc.*, COALESCE(cc.display_name, u.name, 'Anonymous') AS commenter_name
            FROM community_comments cc
            LEFT JOIN users u ON cc.user_id = u.user_id
            WHERE cc.post_id = ?
            ORDER BY cc.commented_at ASC
            """,
            (post_id,),
        )
    except sqlite3.Error as exc:
        st.session_state["database_error"] = str(exc)
        return []


def attachment_path(relative_path):
    if not relative_path:
        return None
    path = BASE_DIR / relative_path
    return path if path.is_file() else None


def render_attachment(notice):
    path = attachment_path(notice.get("attachment"))
    if not path:
        return
    if notice.get("attachment_type") == "pdf" or path.suffix.lower() == ".pdf":
        st.download_button(
            "Download attachment",
            path.read_bytes(),
            file_name=path.name,
            mime="application/pdf",
            key=f"download-{notice['notice_id']}",
        )
    elif path.suffix.lower() in {".jpg", ".jpeg", ".png", ".gif", ".webp"}:
        st.image(str(path), use_container_width=True)


def save_upload(uploaded_file, folder="assets/notices"):
    destination_folder = BASE_DIR / folder
    destination_folder.mkdir(parents=True, exist_ok=True)
    suffix = Path(uploaded_file.name).suffix.lower()
    filename = f"{uuid.uuid4().hex}{suffix}"
    destination = destination_folder / filename
    destination.write_bytes(uploaded_file.getvalue())
    return str(destination.relative_to(BASE_DIR)).replace(os.sep, "/")


def notice_board():
    st.title("PUSAT Notice Board")

    search = st.text_input("Search notices", placeholder="Title or description")
    categories = get_categories()
    category_names = ["All"] + [row["category_name"] for row in categories]
    category = st.selectbox("Category", category_names)

    notices = get_notices()
    for notice in notices:
        if search.lower() not in f"{notice.get('title', '')} {notice.get('description', '')}".lower():
            continue
        if category != "All" and notice.get("category_name") != category:
            continue

        with st.container(border=True):
            st.subheader(notice["title"])
            if notice.get("priority") == "important":
                st.caption(f"IMPORTANT | {notice.get('category_name') or 'General'}")
            else:
                st.caption(notice.get("category_name") or "General")
            if notice.get("description"):
                st.write(notice["description"])
            if notice.get("posted_at"):
                st.caption(f"Posted: {notice['posted_at']}")
            render_attachment(notice)

    if not notices:
        st.info("No active notices are available.")


def community_board():
    st.title("Community Board")

    with st.expander("Create a community post"):
        title = st.text_input("Post title", key="community-title")
        content = st.text_area("Message", key="community-content")
        display_name = st.text_input("Display name", value="Anonymous")
        upload = st.file_uploader("Optional image or PDF", type=["jpg", "jpeg", "png", "gif", "pdf"])
        if st.button("Publish post", type="primary"):
            if not title.strip():
                st.warning("A post title is required.")
            else:
                attachment = None
                attachment_type = "none"
                if upload:
                    attachment = save_upload(upload, "media/community")
                    attachment_type = "pdf" if upload.type == "application/pdf" else "image"
                execute(
                    """
                    INSERT INTO community_posts
                    (title, content, attachment, attachment_type, display_name, status)
                    VALUES (?, ?, ?, ?, ?, 'active')
                    """,
                    (title.strip(), content.strip(), attachment, attachment_type, display_name.strip() or "Anonymous"),
                )
                get_posts.clear()
                st.success("Post published.")
                st.rerun()

    for post in get_posts():
        with st.container(border=True):
            st.subheader(post["title"])
            st.caption(f"{post.get('poster_name') or 'Anonymous'} | {post.get('category_name') or 'General'}")
            if post.get("content"):
                st.write(post["content"])
            path = attachment_path(post.get("attachment"))
            if path:
                if path.suffix.lower() == ".pdf":
                    st.download_button(
                        "Download attachment",
                        path.read_bytes(),
                        file_name=path.name,
                        mime="application/pdf",
                        key=f"post-download-{post['post_id']}",
                    )
                else:
                    st.image(str(path), use_container_width=True)

            comments = get_comments(post["post_id"])
            if comments:
                st.write("**Comments**")
                for comment in comments:
                    st.caption(
                        f"{comment.get('commenter_name') or 'Anonymous'} - {comment.get('commented_at')}"
                    )
                    st.write(comment["comment_text"])

            with st.form(f"comment-{post['post_id']}", clear_on_submit=True):
                commenter = st.text_input("Name", value="Anonymous", key=f"name-{post['post_id']}")
                comment_text = st.text_area("Comment", key=f"text-{post['post_id']}")
                if st.form_submit_button("Add comment"):
                    if comment_text.strip():
                        execute(
                            """
                            INSERT INTO community_comments
                            (post_id, display_name, comment_text)
                            VALUES (?, ?, ?)
                            """,
                            (post["post_id"], commenter.strip() or "Anonymous", comment_text.strip()),
                        )
                        st.success("Comment added.")
                        st.rerun()


def admin_page():
    if not st.session_state.get("admin"):
        if not fetch_all("SELECT user_id FROM users WHERE role = 'admin' LIMIT 1"):
            st.title("Admin setup required")
            st.info(
                "Set ADMIN_EMAIL and ADMIN_PASSWORD in the app's secrets, then "
                "reboot it to create the first admin account."
            )
            return

        st.title("Admin Login")
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        if st.button("Login", type="primary"):
            try:
                users = fetch_all(
                    """
                    SELECT user_id, name, email, password, role
                    FROM users
                    WHERE email = ? AND role = 'admin'
                    LIMIT 1
                    """,
                    (email.strip(),),
                )
            except sqlite3.Error as exc:
                st.error(f"Database error: {exc}")
                return
            if users and verify_password(password, users[0]["password"]):
                st.session_state["admin"] = users[0]
                st.success("Login successful.")
                st.rerun()
            else:
                st.error("Invalid admin email or password.")
        return

    admin = st.session_state["admin"]
    st.title("Admin Dashboard")
    st.caption(f"Signed in as {admin['name']}")
    if st.button("Logout"):
        st.session_state.pop("admin", None)
        st.rerun()

    tab_create, tab_manage = st.tabs(["Create notice", "Manage notices"])

    with tab_create:
        title = st.text_input("Notice title")
        description = st.text_area("Description")
        categories = get_categories()
        category_map = {row["category_name"]: row["category_id"] for row in categories}
        category_name = st.selectbox("Category", list(category_map))
        audience = st.text_input("Audience", value="Everyone")
        priority = st.selectbox("Priority", ["normal", "important"])
        expiry = st.date_input("Expiry date", value=None)
        upload = st.file_uploader("Attachment", type=["jpg", "jpeg", "png", "gif", "pdf"])
        if st.button("Publish notice", type="primary"):
            if not title.strip():
                st.warning("A notice title is required.")
            else:
                attachment = None
                attachment_type = "none"
                if upload:
                    attachment = save_upload(upload)
                    attachment_type = "pdf" if upload.type == "application/pdf" else "image"
                execute(
                    """
                    INSERT INTO notices
                    (title, description, category_id, audience, attachment,
                     attachment_type, posted_by, expiry_date, status, priority)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
                    """,
                    (
                        title.strip(),
                        description.strip(),
                        category_map[category_name],
                        audience.strip() or "Everyone",
                        attachment,
                        attachment_type,
                        admin["user_id"],
                        expiry,
                        priority,
                    ),
                )
                get_notices.clear()
                st.success("Notice published.")

    with tab_manage:
        notices = get_notices()
        if not notices:
            st.info("No active notices.")
        for notice in notices:
            col1, col2 = st.columns([5, 1])
            with col1:
                st.write(notice["title"])
            with col2:
                if st.button("Delete", key=f"delete-{notice['notice_id']}"):
                    attachment = notice.get("attachment")
                    execute("DELETE FROM notices WHERE notice_id = ?", (notice["notice_id"],))
                    if attachment:
                        path = attachment_path(attachment)
                        if path:
                            path.unlink()
                    get_notices.clear()
                    st.success("Notice deleted.")
                    st.rerun()


st.set_page_config(page_title="PUSAT Notice Board", layout="wide")
try:
    initialize_database()
    bootstrap_admin_account()
except (OSError, sqlite3.Error, ValueError) as exc:
    st.error(f"Could not initialize the app database: {exc}")
    st.stop()

if "database_error" not in st.session_state:
    st.session_state["database_error"] = None

page = st.sidebar.radio("Navigation", ["Notice Board", "Community", "Admin"])
if st.session_state["database_error"]:
    st.sidebar.error(f"SQLite database error: {st.session_state['database_error']}")

if page == "Notice Board":
    notice_board()
elif page == "Community":
    community_board()
else:
    admin_page()
