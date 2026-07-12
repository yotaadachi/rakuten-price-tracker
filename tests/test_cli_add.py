import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rakuten_tracker.cli import main


class CliAddTests(unittest.TestCase):
    def test_add_registers_watch_item(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"

            with patch.dict(
                os.environ,
                {"RAKUTEN_TRACKER_DB_PATH": str(db_path)},
                clear=False,
            ):
                exit_code = main(
                    [
                        "add",
                        "--url",
                        "https://item.rakuten.co.jp/example-shop/example-item/",
                        "--target-price",
                        "4980",
                        "--name",
                        "サンプル",
                    ]
                )

            self.assertEqual(exit_code, 0)
            with sqlite3.connect(db_path) as connection:
                row = connection.execute(
                    """
                    SELECT item_code, item_url, display_name, target_price, enabled
                    FROM watch_items
                    """
                ).fetchone()

        self.assertEqual(
            row,
            (
                "example-shop:example-item",
                "https://item.rakuten.co.jp/example-shop/example-item/",
                "サンプル",
                4980,
                1,
            ),
        )

    def test_add_returns_nonzero_for_invalid_url(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"

            with patch.dict(
                os.environ,
                {"RAKUTEN_TRACKER_DB_PATH": str(db_path)},
                clear=False,
            ):
                exit_code = main(
                    [
                        "add",
                        "--url",
                        "https://example.com/example-shop/example-item/",
                        "--target-price",
                        "4980",
                    ]
                )

        self.assertEqual(exit_code, 1)
