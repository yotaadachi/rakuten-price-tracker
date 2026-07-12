import sqlite3
import tempfile
import unittest
from pathlib import Path

from rakuten_tracker.db import add_watch_item, init_db, list_watch_items_with_latest_price


class DbTests(unittest.TestCase):
    def test_init_db_creates_required_tables(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"

            init_db(db_path)

            with sqlite3.connect(db_path) as connection:
                rows = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()

        table_names = {row[0] for row in rows}
        self.assertLessEqual(
            {"watch_items", "price_snapshots", "notifications"},
            table_names,
        )

    def test_list_watch_items_uses_highest_snapshot_id_when_captured_at_ties(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            init_db(db_path)
            watch_item_id = add_watch_item(
                db_path,
                item_code="shop:item",
                item_url="https://item.rakuten.co.jp/shop/item/",
                display_name="サンプル",
                target_price=1000,
            )

            with sqlite3.connect(db_path) as connection:
                connection.execute(
                    """
                    INSERT INTO price_snapshots (
                        watch_item_id,
                        item_price,
                        captured_at
                    )
                    VALUES (?, ?, ?)
                    """,
                    (watch_item_id, 1200, "2026-07-11 09:00:00"),
                )
                connection.execute(
                    """
                    INSERT INTO price_snapshots (
                        watch_item_id,
                        item_price,
                        captured_at
                    )
                    VALUES (?, ?, ?)
                    """,
                    (watch_item_id, 990, "2026-07-11 09:00:00"),
                )
                connection.commit()

            rows = list_watch_items_with_latest_price(db_path)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], watch_item_id)
        self.assertEqual(rows[0]["latest_price"], 990)
        self.assertEqual(rows[0]["latest_captured_at"], "2026-07-11 09:00:00")
