from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from .rakuten_api import RakutenItem

logger = logging.getLogger(__name__)


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS watch_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_code TEXT NOT NULL UNIQUE,
    item_url TEXT NOT NULL,
    display_name TEXT NOT NULL,
    target_price INTEGER NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_watch_items_enabled
ON watch_items(enabled);

CREATE TABLE IF NOT EXISTS price_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    watch_item_id INTEGER NOT NULL,
    item_price INTEGER NOT NULL,
    availability INTEGER,
    postage_flag INTEGER,
    point_rate INTEGER,
    raw_item_name TEXT,
    captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (watch_item_id) REFERENCES watch_items(id)
);

CREATE INDEX IF NOT EXISTS idx_price_snapshots_watch_item_captured
ON price_snapshots(watch_item_id, captured_at DESC);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    watch_item_id INTEGER NOT NULL,
    reason TEXT NOT NULL,
    target_price INTEGER NOT NULL,
    current_price INTEGER NOT NULL,
    channel TEXT NOT NULL,
    sent_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status TEXT NOT NULL,
    error_message TEXT,
    FOREIGN KEY (watch_item_id) REFERENCES watch_items(id)
);

CREATE INDEX IF NOT EXISTS idx_notifications_watch_item_sent
ON notifications(watch_item_id, sent_at DESC);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db(db_path: Path) -> None:
    logger.info("Initializing SQLite database at %s", db_path)
    with connect(db_path) as connection:
        connection.executescript(SCHEMA_SQL)
        connection.commit()
    logger.info("SQLite database initialized")


def add_watch_item(
    db_path: Path,
    *,
    item_code: str,
    item_url: str,
    display_name: Optional[str],
    target_price: int,
) -> int:
    name = display_name or item_code
    try:
        with connect(db_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO watch_items (
                    item_code,
                    item_url,
                    display_name,
                    target_price
                )
                VALUES (?, ?, ?, ?)
                """,
                (item_code, item_url, name, target_price),
            )
            connection.commit()
            return int(cursor.lastrowid)
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"登録済みの商品です: {item_code}") from exc


def get_enabled_watch_items(db_path: Path) -> list[sqlite3.Row]:
    with connect(db_path) as connection:
        return list(
            connection.execute(
                """
                SELECT
                    id,
                    item_code,
                    item_url,
                    display_name,
                    target_price,
                    enabled,
                    created_at,
                    updated_at
                FROM watch_items
                WHERE enabled = 1
                ORDER BY id
                """
            )
        )


def save_price_snapshot(
    db_path: Path,
    *,
    watch_item_id: int,
    item: RakutenItem,
) -> int:
    with connect(db_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO price_snapshots (
                watch_item_id,
                item_price,
                availability,
                postage_flag,
                point_rate,
                raw_item_name
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                watch_item_id,
                item.item_price,
                item.availability,
                item.postage_flag,
                item.point_rate,
                item.item_name,
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def save_notification(
    db_path: Path,
    *,
    watch_item_id: int,
    reason: str,
    target_price: int,
    current_price: int,
    channel: str,
    status: str,
    error_message: Optional[str] = None,
    sent_at: Optional[datetime] = None,
) -> int:
    columns = [
        "watch_item_id",
        "reason",
        "target_price",
        "current_price",
        "channel",
        "status",
        "error_message",
    ]
    values: list[object] = [
        watch_item_id,
        reason,
        target_price,
        current_price,
        channel,
        status,
        error_message,
    ]
    if sent_at is not None:
        columns.append("sent_at")
        values.append(sent_at.replace(microsecond=0).isoformat(sep=" "))

    placeholders = ", ".join("?" for _ in values)
    with connect(db_path) as connection:
        cursor = connection.execute(
            f"""
            INSERT INTO notifications ({", ".join(columns)})
            VALUES ({placeholders})
            """,
            values,
        )
        connection.commit()
        return int(cursor.lastrowid)


def get_last_sent_notification(db_path: Path, *, watch_item_id: int) -> Optional[sqlite3.Row]:
    with connect(db_path) as connection:
        return connection.execute(
            """
            SELECT
                id,
                watch_item_id,
                reason,
                target_price,
                current_price,
                channel,
                sent_at,
                status,
                error_message
            FROM notifications
            WHERE watch_item_id = ?
              AND status = 'sent'
            ORDER BY sent_at DESC, id DESC
            LIMIT 1
            """,
            (watch_item_id,),
        ).fetchone()


def list_watch_items_with_latest_price(db_path: Path) -> list[sqlite3.Row]:
    with connect(db_path) as connection:
        return list(
            connection.execute(
                """
                SELECT
                    wi.id,
                    wi.item_code,
                    wi.display_name,
                    wi.target_price,
                    wi.enabled,
                    latest.item_price AS latest_price,
                    latest.captured_at AS latest_captured_at
                FROM watch_items AS wi
                LEFT JOIN (
                    SELECT watch_item_id, item_price, captured_at
                    FROM (
                        SELECT
                            ps.watch_item_id,
                            ps.item_price,
                            ps.captured_at,
                            ROW_NUMBER() OVER (
                                PARTITION BY ps.watch_item_id
                                ORDER BY ps.captured_at DESC, ps.id DESC
                            ) AS snapshot_rank
                        FROM price_snapshots AS ps
                    )
                    WHERE snapshot_rank = 1
                ) AS latest
                    ON latest.watch_item_id = wi.id
                ORDER BY wi.id
                """
            )
        )


def disable_watch_item(db_path: Path, *, watch_item_id: int) -> bool:
    with connect(db_path) as connection:
        cursor = connection.execute(
            """
            UPDATE watch_items
            SET enabled = 0,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (watch_item_id,),
        )
        connection.commit()
        return cursor.rowcount > 0
