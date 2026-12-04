import os
import sqlite3
from datetime import datetime


DEFAULT_DB_PATH = os.path.join(os.path.dirname(__file__), "storyboards.db")


def get_connection(db_path=None):
    path = db_path or DEFAULT_DB_PATH
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    connection = sqlite3.connect(
        path,
        timeout=30,
        check_same_thread=False
    )

    connection.execute("PRAGMA busy_timeout = 30000")
    connection.row_factory = sqlite3.Row

    return connection


def init_db(db_path=None):
    connection = get_connection(db_path)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS storyboards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            domain TEXT DEFAULT '',
            requirements TEXT DEFAULT '',
            sections_json TEXT DEFAULT '{}',
            content TEXT DEFAULT '',
            source_text TEXT DEFAULT '',
            created_at TEXT,
            updated_at TEXT
        )
    """)
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(storyboards)")}
    migrations = {
        "description": "TEXT DEFAULT ''",
        "domain": "TEXT DEFAULT ''",
        "requirements": "TEXT DEFAULT ''",
        "sections_json": "TEXT DEFAULT '{}'",
        "content": "TEXT DEFAULT ''",
        "source_text": "TEXT DEFAULT ''",
        "created_at": "TEXT",
        "updated_at": "TEXT",
    }
    for column, definition in migrations.items():
        if column not in columns:
            connection.execute(f"ALTER TABLE storyboards ADD COLUMN {column} {definition}")
    connection.commit()
    connection.close()


def save_storyboard(title, description="", domain="", requirements="", content="", source_text="", db_path=None):
    connection = get_connection(db_path)

    try:
        now = datetime.now().isoformat(timespec="seconds")

        cursor = connection.execute("""
            INSERT INTO storyboards
            (title, description, domain, requirements, content, source_text, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (title, description, domain, requirements, content, source_text, now, now))

        storyboard_id = cursor.lastrowid
        connection.commit()

        return storyboard_id

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def update_storyboard(storyboard_id, title, description="", domain="", requirements="", content="", source_text="", db_path=None):
    connection = get_connection(db_path)
    now = datetime.now().isoformat(timespec="seconds")
    cursor = connection.execute("""
        UPDATE storyboards
        SET title = ?, description = ?, domain = ?, requirements = ?,
            content = ?, source_text = ?, updated_at = ?
        WHERE id = ?
    """, (title, description, domain, requirements, content, source_text, now, storyboard_id))
    connection.commit()
    updated = cursor.rowcount > 0
    connection.close()
    return updated


def get_storyboard_by_id(storyboard_id, db_path=None):
    connection = get_connection(db_path)
    row = connection.execute("SELECT * FROM storyboards WHERE id = ?", (storyboard_id,)).fetchone()
    connection.close()
    return dict(row) if row else None


def get_all_storyboards(db_path=None):
    connection = get_connection(db_path)
    rows = connection.execute("""
        SELECT id, title, description, domain, requirements, created_at, updated_at
        FROM storyboards ORDER BY updated_at DESC, created_at DESC
    """).fetchall()
    connection.close()
    return [dict(row) for row in rows]


def delete_storyboard(storyboard_id, db_path=None):
    connection = get_connection(db_path)
    cursor = connection.execute("DELETE FROM storyboards WHERE id = ?", (storyboard_id,))
    connection.commit()
    deleted = cursor.rowcount > 0
    connection.close()
    return deleted
