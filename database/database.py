"""
SQLite Database Module for AI Storyboard Generator.

This module handles all database operations using Python's built-in sqlite3 library:
- Creating the database table if it does not exist
- Saving and updating generated storyboards
- Retrieving all saved storyboards or a single storyboard by ID
- Deleting saved storyboards
"""

import json
import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

# Default path stores the SQLite file inside the database/ folder
DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "storyboards.db")


@contextmanager
def _get_connection(db_path: Optional[str] = None) -> Iterator[sqlite3.Connection]:
    """
    Create and yield a SQLite connection configured to return dictionary-like rows,
    always closing the connection when the block exits.
    """
    path = db_path or DEFAULT_DB_PATH
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    """Convert a SQLite Row object into a clean Python dictionary."""
    try:
        sections = json.loads(row["sections_json"])
    except (TypeError, json.JSONDecodeError):
        sections = {}

    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "domain": row["domain"],
        "requirements": row["requirements"],
        "sections": sections,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def init_db(db_path: Optional[str] = None) -> None:
    """Initialize the SQLite database and create the storyboards table if needed."""
    with _get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS storyboards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                domain TEXT NOT NULL,
                requirements TEXT NOT NULL,
                sections_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        conn.commit()


def save_storyboard(
    title: str,
    description: str,
    domain: str,
    requirements: str,
    sections: Dict[str, str],
    storyboard_id: Optional[int] = None,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Save a new storyboard or update an existing storyboard in SQLite.

    If storyboard_id is provided, updates that record.
    Returns the saved storyboard dictionary, or None if updating a non-existent ID.
    """
    sections_json = json.dumps(sections, ensure_ascii=False)

    with _get_connection(db_path) as conn:
        if storyboard_id is not None:
            cursor = conn.execute(
                """
                UPDATE storyboards
                SET title = ?,
                    description = ?,
                    domain = ?,
                    requirements = ?,
                    sections_json = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (title, description, domain, requirements, sections_json, storyboard_id),
            )
            conn.commit()
            if cursor.rowcount == 0:
                return None
            target_id = storyboard_id
        else:
            cursor = conn.execute(
                """
                INSERT INTO storyboards (title, description, domain, requirements, sections_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (title, description, domain, requirements, sections_json),
            )
            conn.commit()
            target_id = cursor.lastrowid

        row = conn.execute(
            "SELECT * FROM storyboards WHERE id = ?",
            (target_id,),
        ).fetchone()

    return _row_to_dict(row) if row else None


def get_all_storyboards(db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return all saved storyboards ordered from most recently updated to oldest."""
    with _get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM storyboards ORDER BY updated_at DESC, id DESC"
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


def get_storyboard_by_id(
    storyboard_id: int,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve a single storyboard by its ID, or return None if not found."""
    with _get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM storyboards WHERE id = ?",
            (storyboard_id,),
        ).fetchone()
    return _row_to_dict(row) if row else None


def delete_storyboard(
    storyboard_id: int,
    db_path: Optional[str] = None,
) -> bool:
    """Delete a storyboard by ID. Returns True if a row was deleted, False otherwise."""
    with _get_connection(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM storyboards WHERE id = ?",
            (storyboard_id,),
        )
        conn.commit()
        return cursor.rowcount > 0
