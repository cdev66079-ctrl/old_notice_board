from pathlib import Path
import base64
import hashlib
import hmac
import os
import secrets
import sqlite3
import uuid
from datetime import date

import streamlit as st
from dotenv import load_dotenv
from streamlit.errors import StreamlitSecretNotFoundError

from sqlite_database import (
    create_admin_if_missing,
    delete_community_post,
    execute,
    fetch_all,
    initialize_database,
)


st.set_page_config(page_title="PUSAT Notice Board", layout="wide")

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

PAGES = ("Home", "University Notices", "Community")
NOTE_COLORS = ("yellow", "pink", "blue", "green", "purple", "orange")
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
UPLOAD_EXTENSIONS = ["jpg", "jpeg", "png", "gif", "webp", "pdf"]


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
        f"pbkdf2_sha256${iterations}${salt}$"
        f"{base64.b64encode(digest).decode('ascii')}"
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
    path = (BASE_DIR / str(relative_path).lstrip("/")).resolve()
    if not path.is_relative_to(BASE_DIR.resolve()):
        return None
    return path if path.is_file() else None


def remove_unreferenced_attachment(attachment):
    if not attachment:
        return
    path = attachment_path(attachment)
    if not path:
        return
    references = fetch_all(
        """
        SELECT 1 FROM community_posts WHERE attachment = ?
        UNION ALL
        SELECT 1 FROM notices WHERE attachment = ?
        LIMIT 1
        """,
        (attachment, attachment),
    )
    if not references:
        path.unlink()


def is_image_upload(upload):
    return bool(upload and Path(upload.name).suffix.lower() in IMAGE_EXTENSIONS)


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
    elif path.suffix.lower() in IMAGE_EXTENSIONS:
        st.image(str(path), width="stretch")


@st.dialog("Pinned community image")
def show_community_image(image_path, post_title):
    st.markdown(f"**{post_title}**")
    st.image(str(image_path), width="stretch")


def save_upload(uploaded_file, folder="assets/notices"):
    destination_folder = BASE_DIR / folder
    destination_folder.mkdir(parents=True, exist_ok=True)
    suffix = Path(uploaded_file.name).suffix.lower()
    filename = f"{uuid.uuid4().hex}{suffix}"
    destination = destination_folder / filename
    destination.write_bytes(uploaded_file.getvalue())
    return str(destination.relative_to(BASE_DIR)).replace(os.sep, "/")


def render_styles():
    css = (BASE_DIR / "static" / "css" / "streamlit.css").read_text()
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def set_current_page(page):
    st.session_state["current_page"] = page
    st.session_state.pop("selected_notice_id", None)
    st.session_state.pop("selected_community_post_id", None)


def set_selected_notice(notice_id):
    st.session_state.pop("selected_community_post_id", None)
    st.session_state["selected_notice_id"] = notice_id


def set_selected_community_post(post_id):
    st.session_state.pop("selected_notice_id", None)
    st.session_state["selected_community_post_id"] = post_id


def clear_selected_notice():
    st.session_state.pop("selected_notice_id", None)


def clear_selected_community_post():
    st.session_state.pop("selected_community_post_id", None)


def set_admin_section(section):
    st.session_state["admin_section"] = section


def set_editing_notice(notice_id):
    st.session_state["editing_notice_id"] = notice_id


def clear_editing_notice():
    st.session_state.pop("editing_notice_id", None)


def render_site_header(current_page):
    with st.container(key="site-header"):
        brand, navigation = st.columns([2, 6])
        with brand:
            logo_column, identity_column = st.columns([1, 4])
            with logo_column:
                logo = BASE_DIR / "static" / "images" / "pusat-logo.png"
                if logo.is_file():
                    st.image(str(logo), width=44)
            with identity_column:
                st.markdown("**PURWANCHAL UNIVERSITY**  \nPUSAT Notice Board")

        nav_columns = st.columns(len(PAGES))
        for column, page in zip(nav_columns, PAGES):
            with column:
                st.button(
                    page,
                    key=f"navigation-{page.lower().replace(' ', '-')}",
                    type="primary" if page == current_page else "secondary",
                    use_container_width=True,
                    on_click=set_current_page,
                    args=(page,),
                )


def render_notice_card(notice, index, compact=False):
    palette_index = index % len(NOTE_COLORS)
    with st.container(key=f"notice-card-{palette_index}-{notice['notice_id']}"):
        st.caption(f"📌 {notice.get('category_name') or 'General'}")
        if notice.get("priority") == "important":
            st.markdown("⭐ **IMPORTANT**")
        st.button(
            f"{notice['title']} →",
            key=f"open-notice-{notice['notice_id']}",
            type="secondary",
            use_container_width=True,
            on_click=set_selected_notice,
            args=(notice["notice_id"],),
        )

        description = notice.get("description") or ""
        if compact and len(description) > 180:
            description = description[:177].rsplit(" ", 1)[0] + "..."
        if description:
            st.write(description)
        if notice.get("posted_at"):
            st.caption(f"Posted · {notice['posted_at']}")
        render_attachment(notice)


def render_notice_cards(notices, limit=None):
    visible_notices = notices[:limit] if limit else notices
    if not visible_notices:
        st.info("The notice board is waiting for its next announcement.")
        return

    for row_start in range(0, len(visible_notices), 3):
        columns = st.columns(3)
        batch = visible_notices[row_start : row_start + 3]
        for offset, (column, notice) in enumerate(zip(columns, batch)):
            with column:
                render_notice_card(
                    notice,
                    row_start + offset,
                    compact=limit is not None,
                )


def render_community_post_card(post, index, key_prefix, compact=False):
    color = NOTE_COLORS[index % len(NOTE_COLORS)]
    post_id = post["post_id"]
    title = post.get("title") or "Community note"
    with st.container(key=f"community-note-{color}-{post_id}"):
        st.caption(post.get("category_name") or "General")
        st.button(
            f"{title} →",
            key=f"open-community-post-{post_id}",
            type="secondary",
            use_container_width=True,
            on_click=set_selected_community_post,
            args=(post_id,),
        )
        content = post.get("content") or ""
        if compact and len(content) > 140:
            content = content[:137].rsplit(" ", 1)[0] + "..."
        elif len(content) > 165:
            content = content[:162].rsplit(" ", 1)[0] + "..."
        if content:
            st.write(content)

        image = attachment_path(post.get("attachment"))
        if image and image.suffix.lower() in IMAGE_EXTENSIONS:
            st.image(str(image), width="stretch")
            image_button_key = (
                f"view-community-image-{post_id}"
                if key_prefix == "community"
                else f"view-home-community-image-{post_id}"
            )
            if st.button(
                "View image",
                key=image_button_key,
            ):
                show_community_image(image, title)
        elif post.get("attachment") and image is None:
            st.caption("The pinned attachment is unavailable.")
        st.caption(
            f"— {post.get('poster_name') or 'Anonymous'} · "
            f"{post.get('posted_at') or ''}"
        )


def home_page():
    with st.container(key="home-hero"):
        st.markdown("#### PURWANCHAL UNIVERSITY · PUSAT")
        st.title("Notice Board")
        st.write(
            "Official announcements, campus events, achievements, and updates "
            "from our university community."
        )
        st.button(
            "View all notices →",
            key="home-view-notices",
            type="primary",
            on_click=set_current_page,
            args=("University Notices",),
        )

    heading, action = st.columns([4, 1])
    with heading:
        st.subheader("📢 Latest University Notices")
    with action:
        st.button(
            "View all",
            key="home-view-all",
            use_container_width=True,
            on_click=set_current_page,
            args=("University Notices",),
        )
    with st.container(key="notice-corkboard"):
        render_notice_cards(get_notices(), limit=3)

    with st.container(key="home-community-section"):
        community_heading, community_action = st.columns([4, 1])
        with community_heading:
            st.subheader("💬 Community Board")
            st.caption("The latest notes and voices from the PUSAT community.")
        with community_action:
            st.button(
                "View all",
                key="home-community",
                use_container_width=True,
                on_click=set_current_page,
                args=("Community",),
            )

        recent_posts = get_posts()[:3]
        with st.container(key="community-board"):
            if not recent_posts:
                st.info("No community notes have been pinned yet.")
            else:
                columns = st.columns(3)
                for index, (column, post) in enumerate(zip(columns, recent_posts)):
                    with column:
                        render_community_post_card(
                            post,
                            index,
                            key_prefix="home-community",
                            compact=True,
                        )

    with st.container(key="home-admin-access"):
        _, admin_column, _ = st.columns([1, 1, 1])
        with admin_column:
            st.button(
                "Admin",
                key="home-admin-button",
                type="secondary",
                use_container_width=True,
                on_click=set_current_page,
                args=("Admin",),
            )


def notice_board():
    st.title("📌 PUSAT Notice Board")
    st.caption(
        "Official announcements, examinations, events, achievements, and important information."
    )
    search_column, category_column = st.columns([3, 1])
    with search_column:
        search = st.text_input(
            "Search notices",
            placeholder="Search title or description",
        )
    with category_column:
        categories = get_categories()
        category_names = ["All categories"] + [
            row["category_name"] for row in categories
        ]
        category = st.selectbox("Category", category_names)

    notices = get_notices()
    filtered_notices = [
        notice
        for notice in notices
        if search.casefold()
        in f"{notice.get('title', '')} {notice.get('description') or ''}".casefold()
        and (category == "All categories" or notice.get("category_name") == category)
    ]
    with st.container(key="notice-corkboard"):
        render_notice_cards(filtered_notices)


def notice_detail_page(notice_id):
    notice_rows = fetch_all(
        """
        SELECT n.*, c.category_name
        FROM notices n
        LEFT JOIN categories c ON c.category_id = n.category_id
        WHERE n.notice_id = ?
        LIMIT 1
        """,
        (notice_id,),
    )
    if not notice_rows:
        st.warning("This notice is no longer available.")
        st.button(
            "← Back",
            key="back-from-missing-notice",
            on_click=clear_selected_notice,
        )
        return

    notice = notice_rows[0]
    st.button(
        "← Back to notices",
        key="back-from-notice",
        on_click=clear_selected_notice,
    )
    with st.container(key="official-notice-paper"):
        logo_column, heading_column = st.columns([1, 5])
        with logo_column:
            logo = BASE_DIR / "static" / "images" / "pusat-logo.png"
            if logo.is_file():
                st.image(str(logo), width=72)
        with heading_column:
            st.markdown(
                """
                <div class="paper-masthead">
                    <div>पूर्वाञ्चल विश्वविद्यालय</div>
                    <strong>स्कूल अफ साइन्स एण्ड टेक्नोलोजी (PUSAT)</strong>
                    <div>विराटनगर</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.markdown('<div class="paper-rule"></div>', unsafe_allow_html=True)
        reference_column, date_column = st.columns(2)
        with reference_column:
            st.caption(f"Notice ID: {notice['notice_id']}")
        with date_column:
            st.caption(f"Published: {notice.get('posted_at') or '—'}")

        st.markdown(
            '<div class="paper-notice-label">सूचना · NOTICE</div>',
            unsafe_allow_html=True,
        )
        st.title(notice["title"])
        st.markdown('<div class="paper-rule"></div>', unsafe_allow_html=True)

        metadata = [notice.get("category_name") or "General"]
        if notice.get("audience"):
            metadata.append(f"Audience: {notice['audience']}")
        if notice.get("priority") == "important":
            metadata.append("Important")
        st.caption(" · ".join(metadata))

        if notice.get("description"):
            st.write(notice["description"])
        if notice.get("expiry_date"):
            st.caption(f"Valid until: {notice['expiry_date']}")

        render_attachment(notice)
        st.markdown('<div class="paper-rule"></div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="paper-footer">Purwanchal University · PUSAT Notice Board</div>',
            unsafe_allow_html=True,
        )


def publish_community_post(title, content, display_name, category_id, upload):
    attachment = None
    attachment_type = "none"
    if upload:
        attachment = save_upload(upload, "media/community")
        attachment_type = "image" if is_image_upload(upload) else "pdf"

    image_only = is_image_upload(upload) and not title.strip() and not content.strip()
    post_title = title.strip() or (
        "Community image" if is_image_upload(upload) else ""
    )

    execute(
        """
        INSERT INTO community_posts
        (title, content, category_id, attachment, attachment_type, display_name,
         status, post_type)
        VALUES (?, ?, ?, ?, ?, ?, 'active', ?)
        """,
        (
            post_title,
            content.strip(),
            category_id,
            attachment,
            attachment_type,
            display_name.strip() or "Anonymous",
            "image" if image_only else "text",
        ),
    )
    get_posts.clear()


def community_board():
    with st.container(key="community-heading"):
        st.title("COMMUNITY BOARD")
        st.write("Anything from the people of PUSAT ♡")

    categories = get_categories()
    category_map = {row["category_name"]: row["category_id"] for row in categories}
    with st.expander("＋ Pin Something"):
        with st.form("create-community-post", clear_on_submit=True):
            title = st.text_input("Post title (optional for image-only pins)")
            content = st.text_area("Your message (optional for image-only pins)")
            display_name = st.text_input("Display name", value="Anonymous")
            category_name = st.selectbox("Category", list(category_map))
            upload = st.file_uploader(
                "Attach an image to pin or a PDF",
                type=UPLOAD_EXTENSIONS,
                help="You can pin an image without adding a title or message.",
            )
            submitted = st.form_submit_button("Pin Something", type="primary")
        if submitted:
            if not title.strip() and not is_image_upload(upload):
                st.warning("Add a post title or attach an image.")
            else:
                publish_community_post(
                    title,
                    content,
                    display_name,
                    category_map[category_name],
                    upload,
                )
                st.success("Your note is pinned to the board.")

    posts = get_posts()
    with st.container(key="community-board"):
        if not posts:
            st.info("The board is waiting. Pin the first community note!")
            return

        for row_start in range(0, len(posts), 3):
            columns = st.columns(3)
            batch = posts[row_start : row_start + 3]
            for offset, (column, post) in enumerate(zip(columns, batch)):
                index = row_start + offset
                with column:
                    render_community_post_card(
                        post,
                        index,
                        key_prefix="community",
                    )


def community_post_detail_page(post_id):
    rows = fetch_all(
        """
        SELECT cp.*,
               COALESCE(cp.display_name, u.name, 'Anonymous') AS poster_name,
               c.category_name
        FROM community_posts cp
        LEFT JOIN users u ON cp.posted_by = u.user_id
        LEFT JOIN categories c ON cp.category_id = c.category_id
        WHERE cp.post_id = ?
        LIMIT 1
        """,
        (post_id,),
    )
    if not rows:
        st.warning("This community post is no longer available.")
        st.button(
            "← Back",
            key="back-from-missing-community-post",
            on_click=clear_selected_community_post,
        )
        return

    post = rows[0]
    post_index = next(
        (
            index
            for index, listed_post in enumerate(get_posts())
            if listed_post["post_id"] == post_id
        ),
        0,
    )
    color = NOTE_COLORS[post_index % len(NOTE_COLORS)]
    st.button(
        "← Back to board",
        key="back-from-community-post",
        on_click=clear_selected_community_post,
    )
    with st.container(key=f"community-post-detail-{color}"):
        st.caption(
            f"{post.get('category_name') or 'General'} · "
            f"— {post.get('poster_name') or 'Anonymous'} · "
            f"{post.get('posted_at') or ''}"
        )
        st.title(post.get("title") or "Community note")
        if post.get("content"):
            st.write(post["content"])

        path = attachment_path(post.get("attachment"))
        if path and path.suffix.lower() in IMAGE_EXTENSIONS:
            st.image(str(path), width="stretch")
        elif path and path.suffix.lower() == ".pdf":
            st.download_button(
                "Download attachment",
                path.read_bytes(),
                file_name=path.name,
                mime="application/pdf",
                key=f"post-download-{post_id}",
            )
        elif post.get("attachment") and path is None:
            st.caption("The pinned attachment is unavailable.")

        comments = get_comments(post_id)
        st.subheader(
            f"Conversation · {len(comments)} "
            f"{'comment' if len(comments) == 1 else 'comments'}"
        )
        for comment in comments:
            st.caption(
                f"{comment.get('commenter_name') or 'Anonymous'} · "
                f"{comment.get('commented_at') or ''}"
            )
            st.write(comment["comment_text"])

        with st.form(f"comment-{post_id}", clear_on_submit=True):
            commenter = st.text_input(
                "Name",
                value="Anonymous",
                key=f"name-{post_id}",
            )
            comment_text = st.text_area(
                "Add a comment",
                key=f"text-{post_id}",
            )
            if st.form_submit_button("Add comment"):
                if comment_text.strip():
                    execute(
                        """
                        INSERT INTO community_comments
                        (post_id, display_name, comment_text)
                        VALUES (?, ?, ?)
                        """,
                        (
                            post_id,
                            commenter.strip() or "Anonymous",
                            comment_text.strip(),
                        ),
                    )
                    st.rerun()


def admin_stats():
    return fetch_all(
        """
        SELECT
            (SELECT COUNT(*) FROM notices) AS total_notices,
            (SELECT COUNT(*) FROM notices
             WHERE status = 'active'
               AND (expiry_date IS NULL OR expiry_date >= date('now'))) AS active_notices,
            (SELECT COUNT(*) FROM community_posts) AS total_posts,
            (SELECT COUNT(*) FROM community_posts WHERE status = 'active') AS active_posts,
            (SELECT COUNT(*) FROM community_comments) AS total_comments,
            (SELECT COUNT(*) FROM categories) AS total_categories
        """
    )[0]


def admin_overview():
    stats = admin_stats()
    metric_columns = st.columns(4)
    metrics = (
        ("University Notices", stats["total_notices"], f"{stats['active_notices']} active"),
        ("Community Posts", stats["total_posts"], f"{stats['active_posts']} active"),
        ("Comments", stats["total_comments"], "Community discussions"),
        ("Categories", stats["total_categories"], "Notice categories"),
    )
    for column, (label, value, help_text) in zip(metric_columns, metrics):
        with column:
            st.metric(label, value, help=help_text)

    st.subheader("Quick Actions")
    action_columns = st.columns(3)
    actions = (
        ("Create notice", "Publish a university notice", "Create Notice", "create"),
        ("Manage community", "Review community notes", "Community", "community"),
        ("Manage comments", "Review discussions", "Comments", "comments"),
    )
    for column, (title, description, section, key) in zip(action_columns, actions):
        with column:
            with st.container(key=f"admin-action-{key}"):
                st.markdown(f"### {title}")
                st.caption(description)
                st.button(
                    "Open",
                    key=f"admin-action-button-{key}",
                    use_container_width=True,
                    on_click=set_admin_section,
                    args=(section,),
                )

    recent_notices, recent_posts = st.columns(2)
    with recent_notices:
        st.subheader("Recent Notices")
        notices = fetch_all(
            "SELECT title, posted_at, priority FROM notices "
            "ORDER BY posted_at DESC LIMIT 4"
        )
        for notice in notices:
            st.markdown(f"**{notice['title']}**")
            st.caption(f"{notice.get('posted_at') or ''} · {notice['priority']}")
        if not notices:
            st.info("No notices yet.")
    with recent_posts:
        st.subheader("Recent Community Notes")
        posts = fetch_all(
            "SELECT title, display_name, posted_at FROM community_posts "
            "ORDER BY posted_at DESC LIMIT 4"
        )
        for post in posts:
            st.markdown(f"**{post['title']}**")
            st.caption(
                f"{post.get('display_name') or 'Anonymous'} · "
                f"{post.get('posted_at') or ''}"
            )
        if not posts:
            st.info("No community notes yet.")


def admin_create_notice(admin):
    st.subheader("Create a university notice")
    categories = get_categories()
    category_map = {row["category_name"]: row["category_id"] for row in categories}
    with st.form("admin-create-notice", clear_on_submit=True):
        title = st.text_input("Notice title (optional for image-only notices)")
        description = st.text_area("Description (optional for image-only notices)")
        category_name = st.selectbox("Category", list(category_map))
        audience = st.text_input("Audience", value="Everyone")
        priority = st.selectbox("Priority", ["normal", "important"])
        expiry = st.date_input("Expiry date", value=None)
        upload = st.file_uploader(
            "Attach an image to pin or a PDF",
            type=UPLOAD_EXTENSIONS,
            help="You can publish an image without adding a title or description.",
        )
        submitted = st.form_submit_button("Publish notice", type="primary")

    if not submitted:
        return
    if not title.strip() and not is_image_upload(upload):
        st.warning("Add a notice title or attach an image.")
        return

    attachment = None
    attachment_type = "none"
    if upload:
        attachment = save_upload(upload)
        attachment_type = "image" if is_image_upload(upload) else "pdf"
    image_only = (
        is_image_upload(upload) and not title.strip() and not description.strip()
    )
    notice_title = title.strip() or (
        "Image notice" if is_image_upload(upload) else ""
    )
    execute(
        """
        INSERT INTO notices
        (title, description, category_id, audience, attachment,
         attachment_type, posted_by, expiry_date, status, priority, post_type)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
        """,
        (
            notice_title,
            description.strip(),
            category_map[category_name],
            audience.strip() or "Everyone",
            attachment,
            attachment_type,
            admin["user_id"],
            expiry,
            priority,
            "image" if image_only else "text",
        ),
    )
    get_notices.clear()
    st.success("Notice published.")


def admin_manage_notices():
    st.subheader("Manage Notices")
    notices = fetch_all(
        """
        SELECT n.*, c.category_name
        FROM notices n
        LEFT JOIN categories c ON n.category_id = c.category_id
        ORDER BY n.posted_at DESC
        """
    )
    if not notices:
        st.info("No notices have been published.")
    for notice in notices:
        with st.container(border=True):
            title_column, edit_column, delete_column = st.columns([4, 1, 1])
            with title_column:
                st.markdown(f"**{notice['title']}**")
                st.caption(
                    f"{notice.get('category_name') or 'General'} · "
                    f"{notice.get('posted_at') or ''} · {notice['status']}"
                )
            with edit_column:
                st.button(
                    "Edit",
                    key=f"edit-notice-{notice['notice_id']}",
                    on_click=set_editing_notice,
                    args=(notice["notice_id"],),
                )
            with delete_column:
                if st.button("Delete", key=f"delete-notice-{notice['notice_id']}"):
                    attachment = notice.get("attachment")
                    execute(
                        "DELETE FROM notices WHERE notice_id = ?",
                        (notice["notice_id"],),
                    )
                    path = attachment_path(attachment)
                    if path:
                        path.unlink()
                    get_notices.clear()
                    st.rerun()
            if st.session_state.get("editing_notice_id") == notice["notice_id"]:
                admin_edit_notice(notice)


def admin_edit_notice(notice):
    st.markdown(f"#### Edit: {notice['title']}")
    categories = get_categories()
    category_map = {row["category_name"]: row["category_id"] for row in categories}
    category_names = list(category_map)
    current_category = next(
        (
            index
            for index, category in enumerate(categories)
            if category["category_id"] == notice.get("category_id")
        ),
        0,
    )
    current_expiry = notice.get("expiry_date")
    if current_expiry:
        current_expiry = date.fromisoformat(str(current_expiry)[:10])

    with st.form(f"admin-edit-notice-{notice['notice_id']}"):
        title = st.text_input(
            "Notice title",
            value=notice.get("title") or "",
            key=f"edit-notice-title-{notice['notice_id']}",
        )
        description = st.text_area(
            "Description",
            value=notice.get("description") or "",
            key=f"edit-notice-description-{notice['notice_id']}",
        )
        category_name = st.selectbox(
            "Category",
            category_names,
            index=current_category,
            key=f"edit-notice-category-{notice['notice_id']}",
        )
        audience = st.text_input(
            "Audience",
            value=notice.get("audience") or "Everyone",
            key=f"edit-notice-audience-{notice['notice_id']}",
        )
        priority = st.selectbox(
            "Priority",
            ["normal", "important"],
            index=1 if notice.get("priority") == "important" else 0,
            key=f"edit-notice-priority-{notice['notice_id']}",
        )
        has_expiry = st.checkbox(
            "Set an expiry date",
            value=bool(current_expiry),
            key=f"edit-notice-has-expiry-{notice['notice_id']}",
        )
        expiry = st.date_input(
            "Expiry date",
            value=current_expiry or date.today(),
            disabled=not has_expiry,
            key=f"edit-notice-expiry-{notice['notice_id']}",
        )
        upload = st.file_uploader(
            "Replace attachment (optional)",
            type=UPLOAD_EXTENSIONS,
            key=f"edit-notice-upload-{notice['notice_id']}",
        )
        if notice.get("attachment"):
            st.caption("Leave the upload empty to keep the current attachment.")
        submitted = st.form_submit_button("Save changes", type="primary")

    cancel_column, _ = st.columns([1, 5])
    with cancel_column:
        st.button(
            "Cancel",
            key=f"cancel-edit-notice-{notice['notice_id']}",
            on_click=clear_editing_notice,
        )

    if not submitted:
        return

    if not title.strip() and not (
        notice.get("attachment_type") == "image" or is_image_upload(upload)
    ):
        st.warning("Add a notice title or attach an image.")
        return

    attachment = notice.get("attachment")
    attachment_type = notice.get("attachment_type") or "none"
    if upload:
        attachment = save_upload(upload)
        attachment_type = "image" if is_image_upload(upload) else "pdf"
    notice_title = title.strip() or "Image notice"
    post_type = (
        "image"
        if attachment_type == "image" and not title.strip() and not description.strip()
        else "text"
    )
    execute(
        """
        UPDATE notices
        SET title = ?, description = ?, category_id = ?, audience = ?,
            priority = ?, expiry_date = ?, attachment = ?, attachment_type = ?,
            post_type = ?
        WHERE notice_id = ?
        """,
        (
            notice_title,
            description.strip(),
            category_map[category_name],
            audience.strip() or "Everyone",
            priority,
            expiry if has_expiry else None,
            attachment,
            attachment_type,
            post_type,
            notice["notice_id"],
        ),
    )
    if upload and notice.get("attachment") != attachment:
        remove_unreferenced_attachment(notice.get("attachment"))
    get_notices.clear()
    clear_editing_notice()
    st.success("Notice updated.")


def admin_manage_community():
    st.subheader("Manage Community")
    posts = fetch_all(
        """
        SELECT cp.post_id, cp.title, cp.display_name, cp.posted_at, cp.status,
               COUNT(cc.comment_id) AS comment_count
        FROM community_posts cp
        LEFT JOIN community_comments cc ON cc.post_id = cp.post_id
        GROUP BY cp.post_id
        ORDER BY cp.posted_at DESC
        """
    )
    if not posts:
        st.info("No community posts have been published.")
    for post in posts:
        with st.container(border=True):
            title_column, status_column, archive_column, delete_column = st.columns(
                [4, 1, 1, 1]
            )
            with title_column:
                st.markdown(f"**{post['title']}**")
                st.caption(
                    f"{post.get('display_name') or 'Anonymous'} · "
                    f"{post['comment_count']} comments · {post.get('posted_at') or ''}"
                )
            with status_column:
                st.caption(post["status"].title())
            with archive_column:
                next_status = "archived" if post["status"] == "active" else "active"
                if st.button(
                    "Archive" if next_status == "archived" else "Restore",
                    key=f"toggle-post-{post['post_id']}",
                ):
                    execute(
                        "UPDATE community_posts SET status = ? WHERE post_id = ?",
                        (next_status, post["post_id"]),
                    )
                    get_posts.clear()
                    st.rerun()
            with delete_column:
                if st.button("Delete", key=f"delete-post-{post['post_id']}"):
                    confirm_community_post_delete(
                        post["post_id"],
                        post["title"],
                    )


@st.dialog("Delete community post?")
def confirm_community_post_delete(post_id, post_title):
    st.warning(
        f"Delete “{post_title}” and its comments? This action cannot be undone."
    )
    confirm_column, cancel_column = st.columns(2)
    with confirm_column:
        if st.button(
            "Delete permanently",
            key=f"confirm-delete-post-{post_id}",
            type="primary",
        ):
            attachment = delete_community_post(post_id)
            remove_unreferenced_attachment(attachment)
            get_posts.clear()
            st.rerun()
    with cancel_column:
        if st.button("Cancel", key=f"cancel-delete-post-{post_id}"):
            st.rerun()


def admin_manage_comments():
    st.subheader("Manage Comments")
    comments = fetch_all(
        """
        SELECT cc.comment_id, cc.comment_text, cc.display_name, cc.commented_at,
               cp.title AS post_title
        FROM community_comments cc
        JOIN community_posts cp ON cp.post_id = cc.post_id
        ORDER BY cc.commented_at DESC
        """
    )
    if not comments:
        st.info("No comments have been posted.")
    for comment in comments:
        with st.container(border=True):
            text_column, delete_column = st.columns([5, 1])
            with text_column:
                st.markdown(f"**{comment['post_title']}**")
                st.write(comment["comment_text"])
                st.caption(
                    f"{comment.get('display_name') or 'Anonymous'} · "
                    f"{comment.get('commented_at') or ''}"
                )
            with delete_column:
                if st.button("Delete", key=f"delete-comment-{comment['comment_id']}"):
                    execute(
                        "DELETE FROM community_comments WHERE comment_id = ?",
                        (comment["comment_id"],),
                    )
                    st.rerun()


def admin_manage_categories():
    st.subheader("Categories")
    with st.form("create-category", clear_on_submit=True):
        category_name = st.text_input("New category")
        submitted = st.form_submit_button("Add category", type="primary")
    if submitted:
        if not category_name.strip():
            st.warning("Enter a category name.")
        else:
            try:
                execute(
                    "INSERT INTO categories (category_name) VALUES (?)",
                    (category_name.strip(),),
                )
                get_categories.clear()
                st.success("Category added.")
            except sqlite3.IntegrityError:
                st.warning("That category already exists.")

    for category in get_categories():
        st.markdown(f"🏷️ {category['category_name']}")


def admin_page():
    if not st.session_state.get("admin"):
        if not fetch_all("SELECT user_id FROM users WHERE role = 'admin' LIMIT 1"):
            st.title("Admin setup required")
            st.info(
                "Set ADMIN_EMAIL and ADMIN_PASSWORD in the app's secrets, then "
                "reboot it to create the first admin account."
            )
            return

        with st.container(key="admin-login-card"):
            st.title("Admin Login")
            email = st.text_input("Email")
            password = st.text_input("Password", type="password")
            if st.button("Login", type="primary"):
                users = fetch_all(
                    """
                    SELECT user_id, name, email, password, role
                    FROM users
                    WHERE email = ? AND role = 'admin'
                    LIMIT 1
                    """,
                    (email.strip(),),
                )
                if users and verify_password(password, users[0]["password"]):
                    st.session_state["admin"] = users[0]
                    st.rerun()
                else:
                    st.error("Invalid admin email or password.")
        return

    admin = st.session_state["admin"]
    title_column, logout_column = st.columns([5, 1])
    with title_column:
        st.title("Admin Dashboard")
        st.caption(f"Welcome back, {admin['name']}. Here's what's happening.")
    with logout_column:
        if st.button("Logout", key="admin-logout"):
            st.session_state.pop("admin", None)
            st.rerun()

    sections = (
        "Overview",
        "Create Notice",
        "Manage Notices",
        "Community",
        "Comments",
        "Categories",
    )
    section = st.radio(
        "Admin sections",
        sections,
        horizontal=True,
        label_visibility="collapsed",
        key="admin_section",
    )
    if section == "Overview":
        admin_overview()
    elif section == "Create Notice":
        admin_create_notice(admin)
    elif section == "Manage Notices":
        admin_manage_notices()
    elif section == "Community":
        admin_manage_community()
    elif section == "Comments":
        admin_manage_comments()
    else:
        admin_manage_categories()


try:
    initialize_database()
    bootstrap_admin_account()
except (OSError, sqlite3.Error, ValueError) as exc:
    st.error(f"Could not initialize the app database: {exc}")
    st.stop()

render_styles()
if "database_error" not in st.session_state:
    st.session_state["database_error"] = None
if "current_page" not in st.session_state:
    st.session_state["current_page"] = "Home"

current_page = st.session_state["current_page"]
render_site_header(current_page)

if st.session_state["database_error"]:
    st.error(f"SQLite database error: {st.session_state['database_error']}")

selected_notice_id = st.session_state.get("selected_notice_id")
selected_community_post_id = st.session_state.get("selected_community_post_id")
if selected_notice_id is not None:
    notice_detail_page(selected_notice_id)
elif selected_community_post_id is not None:
    community_post_detail_page(selected_community_post_id)
elif current_page == "Home":
    home_page()
elif current_page == "University Notices":
    notice_board()
elif current_page == "Community":
    community_board()
else:
    admin_page()

st.markdown(
    '<div class="site-footer">PUSAT Notice Board · Campus announcements and community notes</div>',
    unsafe_allow_html=True,
)
