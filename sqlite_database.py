import os
import sqlite3
from datetime import date, datetime
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent

TABLE_COLUMNS = {
    "categories": ("category_id", "category_name"),
    "users": ("user_id", "name", "email", "password", "role", "created_at"),
    "notices": (
        "notice_id",
        "title",
        "description",
        "category_id",
        "attachment",
        "attachment_type",
        "posted_by",
        "posted_at",
        "expiry_date",
        "status",
        "priority",
        "audience",
        "post_type",
    ),
    "community_posts": (
        "post_id",
        "title",
        "content",
        "category_id",
        "attachment",
        "attachment_type",
        "posted_by",
        "display_name",
        "posted_at",
        "status",
        "paper_style",
        "owner_token",
        "post_type",
    ),
    "community_comments": (
        "comment_id",
        "post_id",
        "user_id",
        "display_name",
        "comment_text",
        "commented_at",
    ),
}

DEFAULT_CATEGORIES = (
    "Official Notice",
    "Examination",
    "Event",
    "Club",
    "Achievement",
    "Quote",
    "Student Announcement",
    "General",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    category_id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_name TEXT NOT NULL COLLATE NOCASE UNIQUE
);

CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password TEXT NOT NULL,
    role TEXT DEFAULT 'student',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS notices (
    notice_id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT,
    category_id INTEGER REFERENCES categories(category_id),
    attachment TEXT,
    attachment_type TEXT DEFAULT 'none',
    posted_by INTEGER REFERENCES users(user_id),
    posted_at TEXT DEFAULT CURRENT_TIMESTAMP,
    expiry_date TEXT,
    status TEXT DEFAULT 'active',
    priority TEXT DEFAULT 'normal',
    audience TEXT DEFAULT 'Everyone',
    post_type TEXT NOT NULL DEFAULT 'text'
);

CREATE TABLE IF NOT EXISTS community_posts (
    post_id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    content TEXT,
    category_id INTEGER REFERENCES categories(category_id),
    attachment TEXT,
    attachment_type TEXT DEFAULT 'none',
    posted_by INTEGER REFERENCES users(user_id),
    display_name TEXT,
    posted_at TEXT DEFAULT CURRENT_TIMESTAMP,
    status TEXT DEFAULT 'active',
    paper_style TEXT DEFAULT 'sticky-yellow',
    owner_token TEXT,
    post_type TEXT NOT NULL DEFAULT 'text'
);

CREATE TABLE IF NOT EXISTS community_comments (
    comment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL REFERENCES community_posts(post_id),
    user_id INTEGER REFERENCES users(user_id),
    display_name TEXT,
    comment_text TEXT NOT NULL,
    commented_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


def database_path() -> Path:
    configured_path = os.getenv("SQLITE_DB_PATH")
    path = Path(configured_path).expanduser() if configured_path else BASE_DIR / "university_notice_board.sqlite3"
    if not path.is_absolute():
        path = BASE_DIR / path
    return path


def connect() -> sqlite3.Connection:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(SCHEMA)


def normalize_value(value):
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return value


def initialize_database() -> None:
    connection = connect()
    try:
        create_schema(connection)
        connection.executemany(
            "INSERT OR IGNORE INTO categories (category_name) VALUES (?)",
            ((category,) for category in DEFAULT_CATEGORIES),
        )
        connection.commit()
    finally:
        connection.close()


def fetch_all(query: str, params: tuple = ()) -> list[dict]:
    connection = connect()
    try:
        cursor = connection.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]
    finally:
        connection.close()


def execute(query: str, params: tuple = ()) -> int | None:
    connection = connect()
    try:
        cursor = connection.execute(
            query,
            tuple(normalize_value(value) for value in params),
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def delete_community_post(post_id: int) -> str | None:
    connection = connect()
    try:
        with connection:
            post = connection.execute(
                "SELECT attachment FROM community_posts WHERE post_id = ?",
                (post_id,),
            ).fetchone()
            if post is None:
                return None
            connection.execute(
                "DELETE FROM community_comments WHERE post_id = ?",
                (post_id,),
            )
            connection.execute(
                "DELETE FROM community_posts WHERE post_id = ?",
                (post_id,),
            )
        return post["attachment"]
    finally:
        connection.close()


def create_admin_if_missing(name: str, email: str, password_hash: str) -> bool:
    connection = connect()
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            admin = connection.execute(
                "SELECT user_id FROM users WHERE role = 'admin' LIMIT 1"
            ).fetchone()
            if admin:
                return False

            existing_user = connection.execute(
                "SELECT user_id FROM users WHERE email = ? LIMIT 1",
                (email,),
            ).fetchone()
            if existing_user:
                raise ValueError(
                    "ADMIN_EMAIL already belongs to a non-admin account. "
                    "Choose a different email for the initial admin."
                )

            connection.execute(
                """
                INSERT INTO users (name, email, password, role)
                VALUES (?, ?, ?, 'admin')
                """,
                (name, email, password_hash),
            )
        return True
    finally:
        connection.close()
