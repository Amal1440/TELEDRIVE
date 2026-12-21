import os
import re
import sqlite3
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

DATA_DIR = Path(__file__).resolve().parent / "data"
THUMBS_DIR = DATA_DIR / "thumbs"
CACHE_DIR = DATA_DIR / "cache"
DB_PATH = DATA_DIR / "drive.db"


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)


def get_conn() -> sqlite3.Connection:
    ensure_dirs()
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS albums (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                subtitle TEXT DEFAULT '',
                event_date TEXT DEFAULT '',
                photographer_name TEXT DEFAULT 'Studio Gallery',
                cover_item_id INTEGER DEFAULT NULL,
                share_slug TEXT UNIQUE NOT NULL,
                share_pin TEXT DEFAULT '',
                allow_download INTEGER DEFAULT 1,
                is_public INTEGER DEFAULT 1,
                disable_right_click INTEGER DEFAULT 0,
                view_count INTEGER DEFAULT 0,
                telegram_channel_id INTEGER DEFAULT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS album_sets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                album_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                sort_order INTEGER DEFAULT 0,
                FOREIGN KEY (album_id) REFERENCES albums(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS media_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                album_id INTEGER NOT NULL,
                set_id INTEGER DEFAULT NULL,
                filename TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                media_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL DEFAULT 0,
                width INTEGER DEFAULT 0,
                height INTEGER DEFAULT 0,
                duration_sec REAL DEFAULT 0,
                telegram_chat_id INTEGER DEFAULT NULL,
                telegram_message_id INTEGER DEFAULT NULL,
                thumb_path TEXT DEFAULT '',
                gdrive_thumb_id TEXT DEFAULT '',
                local_path TEXT DEFAULT '',
                is_favorite INTEGER DEFAULT 0,
                client_favorite INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (album_id) REFERENCES albums(id) ON DELETE CASCADE,
                FOREIGN KEY (set_id) REFERENCES album_sets(id) ON DELETE SET NULL
            );
            """
        )
        conn.commit()
        for col_sql in (
            "ALTER TABLE albums ADD COLUMN disable_right_click INTEGER DEFAULT 0",
            "ALTER TABLE albums ADD COLUMN view_count INTEGER DEFAULT 0",
            "ALTER TABLE media_items ADD COLUMN gdrive_thumb_id TEXT DEFAULT ''",
        ):
            try:
                conn.execute(col_sql)
                conn.commit()
            except sqlite3.OperationalError:
                pass
    finally:
        conn.close()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_setting(key: str, default: Optional[str] = None) -> Optional[str]:
    conn = get_conn()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default
    finally:
        conn.close()


def set_setting(key: str, value: str) -> None:
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        conn.commit()
        for col_sql in (
            "ALTER TABLE albums ADD COLUMN disable_right_click INTEGER DEFAULT 0",
            "ALTER TABLE albums ADD COLUMN view_count INTEGER DEFAULT 0",
            "ALTER TABLE media_items ADD COLUMN gdrive_thumb_id TEXT DEFAULT ''",
        ):
            try:
                conn.execute(col_sql)
                conn.commit()
            except sqlite3.OperationalError:
                pass
    finally:
        conn.close()


def list_albums() -> List[Dict[str, Any]]:
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT a.*,
                   (SELECT COUNT(*) FROM media_items m WHERE m.album_id = a.id) AS item_count,
                   (SELECT COALESCE(SUM(m.size_bytes), 0) FROM media_items m WHERE m.album_id = a.id) AS total_bytes,
                   (SELECT id FROM media_items m WHERE m.album_id = a.id ORDER BY m.id ASC LIMIT 1) AS first_item_id
            FROM albums a
            ORDER BY a.id DESC
            """
        ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            if not d["cover_item_id"]:
                d["cover_item_id"] = d["first_item_id"]
            result.append(d)
        return result
    finally:
        conn.close()


def get_album(album_id: int) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT a.*,
                   (SELECT COUNT(*) FROM media_items m WHERE m.album_id = a.id) AS item_count,
                   (SELECT COALESCE(SUM(m.size_bytes), 0) FROM media_items m WHERE m.album_id = a.id) AS total_bytes,
                   (SELECT id FROM media_items m WHERE m.album_id = a.id ORDER BY m.id ASC LIMIT 1) AS first_item_id
            FROM albums a WHERE a.id = ?
            """,
            (album_id,),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        if not d["cover_item_id"]:
            d["cover_item_id"] = d["first_item_id"]
        d["sets"] = [
            dict(s)
            for s in conn.execute(
                "SELECT * FROM album_sets WHERE album_id = ? ORDER BY sort_order ASC, id ASC",
                (album_id,),
            ).fetchall()
        ]
        return d
    finally:
        conn.close()


def get_album_by_slug(slug: str) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    try:
        row = conn.execute("SELECT id FROM albums WHERE share_slug = ?", (slug,)).fetchone()
        if not row:
            return None
        return get_album(row["id"])
    finally:
        conn.close()


def create_album(
    title: str,
    subtitle: str = "",
    event_date: str = "",
    photographer_name: str = "Studio Gallery",
    share_pin: str = "",
    allow_download: bool = True,
) -> Dict[str, Any]:
    clean_title = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:32]
    suffix = secrets.token_hex(2)
    slug = f"{clean_title}-{suffix}" if clean_title else secrets.token_urlsafe(6).lower().replace("_", "-")
    conn = get_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO albums (title, subtitle, event_date, photographer_name, share_slug, share_pin, allow_download, is_public, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                title.strip(),
                subtitle.strip(),
                event_date.strip(),
                photographer_name.strip() or "Studio Gallery",
                slug,
                share_pin.strip(),
                1 if allow_download else 0,
                now_iso(),
            ),
        )
        album_id = cur.lastrowid
        # Create default Pixieset-style sets
        for idx, name in enumerate(["Highlights", "Photos", "Videos"]):
            conn.execute(
                "INSERT INTO album_sets (album_id, name, sort_order) VALUES (?, ?, ?)",
                (album_id, name, idx),
            )
        conn.commit()
        for col_sql in (
            "ALTER TABLE albums ADD COLUMN disable_right_click INTEGER DEFAULT 0",
            "ALTER TABLE albums ADD COLUMN view_count INTEGER DEFAULT 0",
            "ALTER TABLE media_items ADD COLUMN gdrive_thumb_id TEXT DEFAULT ''",
        ):
            try:
                conn.execute(col_sql)
                conn.commit()
            except sqlite3.OperationalError:
                pass
    finally:
        conn.close()
    return get_album(album_id)  # type: ignore


def update_album(album_id: int, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    allowed = {
        "title",
        "subtitle",
        "event_date",
        "photographer_name",
        "cover_item_id",
        "share_pin",
        "allow_download",
        "is_public",
        "disable_right_click",
        "telegram_channel_id",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_album(album_id)
    set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
    values = list(updates.values()) + [album_id]
    conn = get_conn()
    try:
        conn.execute(f"UPDATE albums SET {set_clause} WHERE id = ?", values)
        conn.commit()
        for col_sql in (
            "ALTER TABLE albums ADD COLUMN disable_right_click INTEGER DEFAULT 0",
            "ALTER TABLE albums ADD COLUMN view_count INTEGER DEFAULT 0",
            "ALTER TABLE media_items ADD COLUMN gdrive_thumb_id TEXT DEFAULT ''",
        ):
            try:
                conn.execute(col_sql)
                conn.commit()
            except sqlite3.OperationalError:
                pass
    finally:
        conn.close()
    return get_album(album_id)


def increment_album_views(album_id: int) -> None:
    conn = get_conn()
    try:
        conn.execute("UPDATE albums SET view_count = COALESCE(view_count, 0) + 1 WHERE id = ?", (album_id,))
        conn.commit()
    finally:
        conn.close()


def delete_album(album_id: int) -> None:
    conn = get_conn()
    try:
        conn.execute("DELETE FROM albums WHERE id = ?", (album_id,))
        conn.commit()
        for col_sql in (
            "ALTER TABLE albums ADD COLUMN disable_right_click INTEGER DEFAULT 0",
            "ALTER TABLE albums ADD COLUMN view_count INTEGER DEFAULT 0",
            "ALTER TABLE media_items ADD COLUMN gdrive_thumb_id TEXT DEFAULT ''",
        ):
            try:
                conn.execute(col_sql)
                conn.commit()
            except sqlite3.OperationalError:
                pass
    finally:
        conn.close()


def create_album_set(album_id: int, name: str) -> Dict[str, Any]:
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) + 1 AS next_order FROM album_sets WHERE album_id = ?",
            (album_id,),
        ).fetchone()
        next_order = row["next_order"] if row else 0
        cur = conn.execute(
            "INSERT INTO album_sets (album_id, name, sort_order) VALUES (?, ?, ?)",
            (album_id, name.strip(), next_order),
        )
        conn.commit()
        created = conn.execute("SELECT * FROM album_sets WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(created)
    finally:
        conn.close()


def add_media_item(
    album_id: int,
    set_id: Optional[int],
    filename: str,
    mime_type: str,
    media_type: str,
    size_bytes: int,
    width: int = 0,
    height: int = 0,
    duration_sec: float = 0.0,
    telegram_chat_id: Optional[int] = None,
    telegram_message_id: Optional[int] = None,
    thumb_path: str = "",
    gdrive_thumb_id: str = "",
    local_path: str = "",
) -> Dict[str, Any]:
    conn = get_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO media_items (
                album_id, set_id, filename, mime_type, media_type, size_bytes,
                width, height, duration_sec, telegram_chat_id, telegram_message_id,
                thumb_path, gdrive_thumb_id, local_path, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                album_id,
                set_id,
                filename,
                mime_type,
                media_type,
                size_bytes,
                width,
                height,
                duration_sec,
                telegram_chat_id,
                telegram_message_id,
                thumb_path,
                gdrive_thumb_id,
                local_path,
                now_iso(),
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM media_items WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)
    finally:
        conn.close()


def list_media(
    album_id: int,
    set_id: Optional[int] = None,
    favorites_only: bool = False,
) -> List[Dict[str, Any]]:
    conn = get_conn()
    try:
        query = "SELECT * FROM media_items WHERE album_id = ?"
        params: List[Any] = [album_id]
        if set_id is not None:
            query += " AND set_id = ?"
            params.append(set_id)
        if favorites_only:
            query += " AND (is_favorite = 1 OR client_favorite = 1)"
        query += " ORDER BY id DESC"
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_media_item(item_id: int) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM media_items WHERE id = ?", (item_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def toggle_favorite(item_id: int, client: bool = False) -> Optional[Dict[str, Any]]:
    col = "client_favorite" if client else "is_favorite"
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE media_items SET {col} = CASE WHEN {col} = 1 THEN 0 ELSE 1 END WHERE id = ?",
            (item_id,),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM media_items WHERE id = ?", (item_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def delete_media_item(item_id: int) -> None:
    conn = get_conn()
    try:
        conn.execute("DELETE FROM media_items WHERE id = ?", (item_id,))
        conn.commit()
        for col_sql in (
            "ALTER TABLE albums ADD COLUMN disable_right_click INTEGER DEFAULT 0",
            "ALTER TABLE albums ADD COLUMN view_count INTEGER DEFAULT 0",
            "ALTER TABLE media_items ADD COLUMN gdrive_thumb_id TEXT DEFAULT ''",
        ):
            try:
                conn.execute(col_sql)
                conn.commit()
            except sqlite3.OperationalError:
                pass
    finally:
        conn.close()
