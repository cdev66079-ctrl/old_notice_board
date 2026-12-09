# Streamlit deployment

The Streamlit entry point is [streamlit_app.py](streamlit_app.py). It uses
SQLite and creates the required tables automatically on startup. By default,
the database is `university_notice_board.sqlite3` beside the app. Set
`SQLITE_DB_PATH` to use a different file path or a mounted persistent disk.

## Pages

- **Home** shows recent university notices and community notes on corkboards. Select a notice or community post to open its detail view; the bold Admin button is centered at the bottom.
- **University Notices** provides searchable, category-filtered notices. Selecting a notice opens its detail view; admins can publish and edit notices, including replacing attachments.
- **Community** displays colorful, clickable notes; opening a post preserves its matching paper color and shows comments and image/PDF attachments. Image-only posts are supported, and pinned images can be opened in a full-size viewer.
- **Admin** provides content statistics, notice publishing and editing, and tools to archive or delete community posts and manage comments.

## Local setup

```bash
python -m pip install -r requirements.txt
streamlit run streamlit_app.py
```

## Migrate the current MySQL data

The migration copies the Streamlit app's `categories`, `users`, `notices`,
`community_posts`, and `community_comments` tables. It does not modify MySQL or
the separate Django app's database configuration.

Install the one-time migration dependency:

```bash
python -m pip install -r migration-requirements.txt
```

Set the source MySQL credentials in environment variables (or in the
project's `.env` file), then run:

```bash
MYSQL_HOST=127.0.0.1 \
MYSQL_PORT=3306 \
MYSQL_DATABASE=university_notice_board \
MYSQL_USER=root \
MYSQL_PASSWORD="your-mysql-password" \
python migrate_mysql_to_sqlite.py
```

The SQLite file is excluded from Git because it contains user records and
password hashes. The migration refuses to overwrite an existing database
unless `--replace` is provided.

## Deployment and persistence

Deploy `streamlit_app.py` with packages from `requirements.txt`. To use the
migrated records, provide the SQLite file to the deployment privately and set
`SQLITE_DB_PATH` to its location. Do not commit the database to a public
repository: it contains user records and password hashes.

If the database file is absent, the app creates a fresh database and default
categories. Configure the initial administrator in Streamlit app settings
under **Secrets**, then reboot the app:

```toml
ADMIN_NAME = "University Admin"
ADMIN_EMAIL = "admin@university.com"
ADMIN_PASSWORD = "choose-a-strong-unique-password"
```

The password is hashed before it is stored. Existing local users and notices
are not included in a fresh deployment unless its SQLite file is provided.

SQLite stores data in a file on the app's local filesystem. On Streamlit
Community Cloud, filesystem changes are not durable across app restarts or
redeployments. New notices, posts, comments, and other database writes can be
lost. Community image and PDF uploads are also files on the local filesystem
and can disappear on restart. For durable writes, use a deployment host with a
persistent disk for both the database and uploaded files, or choose a hosted
persistent database and file storage.
