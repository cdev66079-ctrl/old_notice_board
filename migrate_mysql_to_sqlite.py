import argparse
import os
import sqlite3
import tempfile
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv

from sqlite_database import (
    TABLE_COLUMNS,
    create_schema,
    database_path,
    normalize_value,
)


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def mysql_connection():
    return mysql.connector.connect(
        host=os.getenv("MYSQL_HOST", os.getenv("DB_HOST", "127.0.0.1")),
        port=int(os.getenv("MYSQL_PORT", os.getenv("DB_PORT", "3306"))),
        user=os.getenv("MYSQL_USER", os.getenv("DB_USER", "root")),
        password=os.getenv("MYSQL_PASSWORD", os.getenv("DB_PASSWORD", "")),
        database=os.getenv(
            "MYSQL_DATABASE",
            os.getenv("DB_NAME", "university_notice_board"),
        ),
    )


def migrate(replace_existing: bool = False) -> dict[str, int]:
    target = database_path()
    if target.exists() and target.stat().st_size and not replace_existing:
        raise FileExistsError(
            f"{target} already exists. Use --replace to replace its contents."
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=target.parent,
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    source = None
    source_cursor = None
    destination = None

    try:
        source = mysql_connection()
        source_cursor = source.cursor(dictionary=True)
        destination = sqlite3.connect(temporary_path)
        destination.execute("PRAGMA foreign_keys = ON")
        create_schema(destination)
        counts = {}

        for table, columns in TABLE_COLUMNS.items():
            column_list = ", ".join(f"`{column}`" for column in columns)
            source_cursor.execute(f"SELECT {column_list} FROM `{table}`")
            rows = source_cursor.fetchall()
            counts[table] = len(rows)
            placeholders = ", ".join("?" for _ in columns)
            target_columns = ", ".join(f'"{column}"' for column in columns)
            destination.executemany(
                f'INSERT INTO "{table}" ({target_columns}) VALUES ({placeholders})',
                [
                    tuple(normalize_value(row[column]) for column in columns)
                    for row in rows
                ],
            )

        destination.commit()
        violations = destination.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise sqlite3.IntegrityError(
                f"Foreign key validation failed: {violations!r}"
            )
        destination.close()
        destination = None
        source_cursor.close()
        source_cursor = None
        os.replace(temporary_path, target)
        return counts
    finally:
        if destination is not None:
            destination.close()
        if source_cursor is not None:
            source_cursor.close()
        if source is not None:
            source.close()
        temporary_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(
        description="Copy the Streamlit app's MySQL tables into its SQLite database."
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Replace an existing SQLite database file.",
    )
    args = parser.parse_args()

    counts = migrate(replace_existing=args.replace)
    print(f"SQLite database created at: {database_path()}")
    for table, count in counts.items():
        print(f"{table}: {count} rows")


if __name__ == "__main__":
    main()
