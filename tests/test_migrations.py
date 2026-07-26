from __future__ import annotations

import sqlite3
from pathlib import Path

from dreamloop.database import connect, migrate

V01_SCHEMA = """
CREATE TABLE dreams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    dreamed_on TEXT NOT NULL,
    manual_mood TEXT,
    tags_json TEXT NOT NULL DEFAULT '[]',
    analysis_status TEXT NOT NULL DEFAULT 'pending'
);

CREATE TABLE dream_analyses (
    dream_id INTEGER PRIMARY KEY REFERENCES dreams(id) ON DELETE CASCADE,
    emotional_tone TEXT NOT NULL,
    symbols_json TEXT NOT NULL DEFAULT '[]',
    themes_json TEXT NOT NULL DEFAULT '[]',
    summary TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0,
    raw_json TEXT NOT NULL
);

INSERT INTO dreams (content, created_at, dreamed_on)
VALUES ('flying over water', '2026-01-01T00:00:00', '2026-01-01');

INSERT INTO dream_analyses (
    dream_id, emotional_tone, symbols_json, themes_json, summary, confidence, raw_json
)
VALUES (1, 'calm', '["moon"]', '["arrival"]', 'A calm dream.', 0.9, '{"v": 1}');
"""

UNKNOWN_ANALYSES_SCHEMA = """
CREATE TABLE dream_analyses (
    dream_id INTEGER PRIMARY KEY,
    emotional_tone TEXT NOT NULL,
    raw_json TEXT NOT NULL
);

INSERT INTO dream_analyses VALUES (1, 'calm', '{"legacy": true}');
"""


def build_db(db_path: Path, script: str) -> None:
    db = sqlite3.connect(db_path)
    try:
        with db:
            db.executescript(script)
    finally:
        db.close()


def table_names(db: sqlite3.Connection) -> set[str]:
    rows = db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row["name"] for row in rows}


def test_v01_analysis_rows_copied_with_language_fallback(tmp_path: Path) -> None:
    db_path = tmp_path / "dreams.db"
    build_db(db_path, V01_SCHEMA)

    migrate(db_path)

    with connect(db_path) as db:
        rows = db.execute("SELECT * FROM dream_analyses").fetchall()
        assert len(rows) == 1
        row = rows[0]
        assert row["language"] == "en"
        assert row["emotional_tone"] == "calm"
        assert row["symbols_json"] == '["moon"]'
        assert row["themes_json"] == '["arrival"]'
        assert row["summary"] == "A calm dream."
        assert row["confidence"] == 0.9
        assert row["raw_json"] == '{"v": 1}'
        pk_columns = [
            column["name"]
            for column in db.execute("PRAGMA table_info(dream_analyses)")
            if column["pk"]
        ]
        assert pk_columns == ["dream_id", "language"]
        assert "dream_analyses_old" not in table_names(db)


def test_unknown_analysis_schema_kept_as_backup(tmp_path: Path) -> None:
    db_path = tmp_path / "dreams.db"
    build_db(db_path, UNKNOWN_ANALYSES_SCHEMA)

    migrate(db_path)

    with connect(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM dream_analyses").fetchone()[0] == 0
        backup_rows = db.execute(
            "SELECT * FROM dream_analyses_backup_unmigrated"
        ).fetchall()
        assert len(backup_rows) == 1
        assert backup_rows[0]["raw_json"] == '{"legacy": true}'

    # Re-running must not touch the backup or create another one.
    migrate(db_path)

    with connect(db_path) as db:
        names = table_names(db)
        assert "dream_analyses_backup_unmigrated" in names
        assert "dream_analyses_backup_unmigrated_2" not in names


def test_backup_name_conflict_gets_numeric_suffix(tmp_path: Path) -> None:
    db_path = tmp_path / "dreams.db"
    build_db(
        db_path,
        """
        CREATE TABLE dream_analyses_backup_unmigrated (note TEXT);
        INSERT INTO dream_analyses_backup_unmigrated VALUES ('earlier backup');
        """
        + UNKNOWN_ANALYSES_SCHEMA,
    )

    migrate(db_path)

    with connect(db_path) as db:
        earlier = db.execute("SELECT note FROM dream_analyses_backup_unmigrated").fetchone()
        assert earlier["note"] == "earlier backup"
        backup_rows = db.execute(
            "SELECT * FROM dream_analyses_backup_unmigrated_2"
        ).fetchall()
        assert len(backup_rows) == 1
        assert backup_rows[0]["raw_json"] == '{"legacy": true}'


def test_dreams_table_gains_reflection_and_visual_columns(tmp_path: Path) -> None:
    db_path = tmp_path / "dreams.db"
    build_db(
        db_path,
        """
        CREATE TABLE dreams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            dreamed_on TEXT NOT NULL,
            manual_mood TEXT,
            tags_json TEXT NOT NULL DEFAULT '[]',
            analysis_status TEXT NOT NULL DEFAULT 'pending'
        );

        INSERT INTO dreams (content, created_at, dreamed_on)
        VALUES ('old dream', '2026-01-01T00:00:00', '2026-01-01');
        """,
    )

    migrate(db_path)

    with connect(db_path) as db:
        columns = {column["name"] for column in db.execute("PRAGMA table_info(dreams)")}
        assert {"reflection_json", "visual_json"} <= columns
        row = db.execute("SELECT reflection_json, visual_json FROM dreams").fetchone()
        assert row["reflection_json"] == "{}"
        assert row["visual_json"] == "{}"


def test_migrate_twice_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "dreams.db"
    build_db(db_path, V01_SCHEMA)

    migrate(db_path)
    migrate(db_path)

    with connect(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM dream_analyses").fetchone()[0] == 1
        names = table_names(db)
        assert "dream_analyses_old" not in names
        assert "dream_analyses_backup_unmigrated" not in names
