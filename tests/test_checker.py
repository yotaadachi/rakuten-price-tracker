import logging
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from rakuten_tracker.checker import check_prices
from rakuten_tracker.db import add_watch_item, init_db
from rakuten_tracker.notifier import NotificationError
from rakuten_tracker.rakuten_api import (
    RakutenApiAuthError,
    RakutenApiCredentialsError,
    RakutenApiHttpError,
    RakutenItem,
)


class FakeClient:
    def __init__(self, prices):
        self.prices = prices
        self.requested_item_codes = []

    def fetch_item_by_code(self, item_code):
        self.requested_item_codes.append(item_code)
        value = self.prices[item_code]
        if isinstance(value, list):
            value = value.pop(0)
        if isinstance(value, Exception):
            raise value
        return RakutenItem(
            item_code=item_code,
            item_name=f"{item_code} name",
            item_price=value,
            item_url=f"https://item.rakuten.co.jp/{item_code.replace(':', '/')}/",
            availability=1,
            postage_flag=0,
            point_rate=2,
            start_time=None,
            end_time=None,
            shop_name="shop",
            shop_code=item_code.split(":", 1)[0],
        )


class FakeNotifier:
    channel = "fake"

    def __init__(self, *, error=None):
        self.error = error
        self.messages = []

    def send(self, message):
        self.messages.append(message)
        if self.error:
            raise self.error


class CheckerTests(unittest.TestCase):
    def test_check_prices_saves_snapshots_for_enabled_items(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            init_db(db_path)
            add_watch_item(
                db_path,
                item_code="shop-a:item-a",
                item_url="https://item.rakuten.co.jp/shop-a/item-a/",
                display_name="A",
                target_price=1000,
            )
            disabled_id = add_watch_item(
                db_path,
                item_code="shop-b:item-b",
                item_url="https://item.rakuten.co.jp/shop-b/item-b/",
                display_name="B",
                target_price=2000,
            )
            with sqlite3.connect(db_path) as connection:
                connection.execute(
                    "UPDATE watch_items SET enabled = 0 WHERE id = ?",
                    (disabled_id,),
                )
                connection.commit()

            client = FakeClient({"shop-a:item-a": 880})
            result = check_prices(db_path, client)

            with sqlite3.connect(db_path) as connection:
                rows = connection.execute(
                    """
                    SELECT watch_item_id, item_price, availability, postage_flag, point_rate, raw_item_name
                    FROM price_snapshots
                    """
                ).fetchall()

        self.assertEqual(result.checked_count, 1)
        self.assertEqual(result.saved_count, 1)
        self.assertEqual(result.failed_count, 0)
        self.assertEqual(client.requested_item_codes, ["shop-a:item-a"])
        self.assertEqual(rows, [(1, 880, 1, 0, 2, "shop-a:item-a name")])

    def test_check_prices_logs_item_failure_and_continues(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            init_db(db_path)
            add_watch_item(
                db_path,
                item_code="shop-a:item-a",
                item_url="https://item.rakuten.co.jp/shop-a/item-a/",
                display_name="A",
                target_price=1000,
            )
            add_watch_item(
                db_path,
                item_code="shop-b:item-b",
                item_url="https://item.rakuten.co.jp/shop-b/item-b/",
                display_name="B",
                target_price=2000,
            )

            client = FakeClient(
                {
                    "shop-a:item-a": RakutenApiHttpError("temporary failure"),
                    "shop-b:item-b": 1500,
                }
            )
            with self.assertLogs("rakuten_tracker.checker", level=logging.ERROR) as logs:
                result = check_prices(db_path, client)

            with sqlite3.connect(db_path) as connection:
                rows = connection.execute(
                    "SELECT watch_item_id, item_price FROM price_snapshots"
                ).fetchall()

        self.assertEqual(result.checked_count, 2)
        self.assertEqual(result.saved_count, 1)
        self.assertEqual(result.failed_count, 1)
        self.assertEqual(rows, [(2, 1500)])
        self.assertIn("shop-a:item-a", "\n".join(logs.output))

    def test_check_prices_notifies_when_price_is_at_or_below_target(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            init_db(db_path)
            add_watch_item(
                db_path,
                item_code="shop-a:item-a",
                item_url="https://item.rakuten.co.jp/shop-a/item-a/",
                display_name="A",
                target_price=1000,
            )

            notifier = FakeNotifier()
            check_prices(db_path, FakeClient({"shop-a:item-a": 1000}), notifier)

            with sqlite3.connect(db_path) as connection:
                rows = connection.execute(
                    "SELECT current_price, status, channel FROM notifications"
                ).fetchall()

        self.assertEqual(len(notifier.messages), 1)
        self.assertEqual(notifier.messages[0].current_price, 1000)
        self.assertEqual(rows, [(1000, "sent", "fake")])

    def test_check_prices_does_not_notify_when_price_is_above_target(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            init_db(db_path)
            add_watch_item(
                db_path,
                item_code="shop-a:item-a",
                item_url="https://item.rakuten.co.jp/shop-a/item-a/",
                display_name="A",
                target_price=1000,
            )

            notifier = FakeNotifier()
            check_prices(db_path, FakeClient({"shop-a:item-a": 1001}), notifier)

            with sqlite3.connect(db_path) as connection:
                count = connection.execute("SELECT COUNT(*) FROM notifications").fetchone()[0]

        self.assertEqual(notifier.messages, [])
        self.assertEqual(count, 0)

    def test_check_prices_suppresses_same_price_under_24_hours(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            init_db(db_path)
            watch_item_id = add_watch_item(
                db_path,
                item_code="shop-a:item-a",
                item_url="https://item.rakuten.co.jp/shop-a/item-a/",
                display_name="A",
                target_price=1000,
            )
            now = datetime(2026, 7, 11, 9, 0, 0)
            with sqlite3.connect(db_path) as connection:
                connection.execute(
                    """
                    INSERT INTO notifications (
                        watch_item_id, reason, target_price, current_price,
                        channel, sent_at, status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        watch_item_id,
                        "target_price_reached",
                        1000,
                        900,
                        "fake",
                        (now - timedelta(hours=23, minutes=59)).isoformat(sep=" "),
                        "sent",
                    ),
                )
                connection.commit()

            notifier = FakeNotifier()
            check_prices(db_path, FakeClient({"shop-a:item-a": 900}), notifier, now=now)

            with sqlite3.connect(db_path) as connection:
                count = connection.execute("SELECT COUNT(*) FROM notifications").fetchone()[0]

        self.assertEqual(notifier.messages, [])
        self.assertEqual(count, 1)

    def test_check_prices_allows_same_price_after_24_hours(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            init_db(db_path)
            watch_item_id = add_watch_item(
                db_path,
                item_code="shop-a:item-a",
                item_url="https://item.rakuten.co.jp/shop-a/item-a/",
                display_name="A",
                target_price=1000,
            )
            now = datetime(2026, 7, 11, 9, 0, 0)
            with sqlite3.connect(db_path) as connection:
                connection.execute(
                    """
                    INSERT INTO notifications (
                        watch_item_id, reason, target_price, current_price,
                        channel, sent_at, status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        watch_item_id,
                        "target_price_reached",
                        1000,
                        900,
                        "fake",
                        (now - timedelta(hours=24)).isoformat(sep=" "),
                        "sent",
                    ),
                )
                connection.commit()

            notifier = FakeNotifier()
            check_prices(db_path, FakeClient({"shop-a:item-a": 900}), notifier, now=now)

            with sqlite3.connect(db_path) as connection:
                rows = connection.execute(
                    "SELECT current_price, status FROM notifications ORDER BY id"
                ).fetchall()

        self.assertEqual(len(notifier.messages), 1)
        self.assertEqual(rows, [(900, "sent"), (900, "sent")])

    def test_check_prices_records_notification_failure_and_continues(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            init_db(db_path)
            add_watch_item(
                db_path,
                item_code="shop-a:item-a",
                item_url="https://item.rakuten.co.jp/shop-a/item-a/",
                display_name="A",
                target_price=1000,
            )
            add_watch_item(
                db_path,
                item_code="shop-b:item-b",
                item_url="https://item.rakuten.co.jp/shop-b/item-b/",
                display_name="B",
                target_price=2000,
            )

            notifier = FakeNotifier(error=NotificationError("webhook failed"))
            with self.assertLogs("rakuten_tracker.checker", level=logging.ERROR):
                result = check_prices(
                    db_path,
                    FakeClient({"shop-a:item-a": 900, "shop-b:item-b": 1500}),
                    notifier,
                )

            with sqlite3.connect(db_path) as connection:
                rows = connection.execute(
                    """
                    SELECT watch_item_id, current_price, status, error_message
                    FROM notifications
                    ORDER BY id
                    """
                ).fetchall()
                snapshot_count = connection.execute(
                    "SELECT COUNT(*) FROM price_snapshots"
                ).fetchone()[0]

        self.assertEqual(result.saved_count, 2)
        self.assertEqual(snapshot_count, 2)
        self.assertEqual(len(notifier.messages), 2)
        self.assertEqual(
            rows,
            [
                (1, 900, "failed", "webhook failed"),
                (2, 1500, "failed", "webhook failed"),
            ],
        )

    def test_check_prices_skips_notification_when_notifier_is_not_configured(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            init_db(db_path)
            add_watch_item(
                db_path,
                item_code="shop-a:item-a",
                item_url="https://item.rakuten.co.jp/shop-a/item-a/",
                display_name="A",
                target_price=1000,
            )

            result = check_prices(db_path, FakeClient({"shop-a:item-a": 900}))

            with sqlite3.connect(db_path) as connection:
                notification_count = connection.execute(
                    "SELECT COUNT(*) FROM notifications"
                ).fetchone()[0]
                snapshot_count = connection.execute(
                    "SELECT COUNT(*) FROM price_snapshots"
                ).fetchone()[0]

        self.assertEqual(result.saved_count, 1)
        self.assertEqual(snapshot_count, 1)
        self.assertEqual(notification_count, 0)

    def test_check_prices_retries_temporary_api_failure(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            init_db(db_path)
            add_watch_item(
                db_path,
                item_code="shop-a:item-a",
                item_url="https://item.rakuten.co.jp/shop-a/item-a/",
                display_name="A",
                target_price=1000,
            )
            sleeps = []
            client = FakeClient(
                {
                    "shop-a:item-a": [
                        RakutenApiHttpError("temporary failure"),
                        RakutenApiHttpError("temporary failure"),
                        900,
                    ]
                }
            )

            result = check_prices(
                db_path,
                client,
                retry_attempts=3,
                retry_base_delay_seconds=0.5,
                sleep=sleeps.append,
            )

            with sqlite3.connect(db_path) as connection:
                rows = connection.execute(
                    "SELECT watch_item_id, item_price FROM price_snapshots"
                ).fetchall()

        self.assertEqual(result.saved_count, 1)
        self.assertEqual(result.failed_count, 0)
        self.assertEqual(client.requested_item_codes, ["shop-a:item-a"] * 3)
        self.assertEqual(sleeps, [0.5, 1.0])
        self.assertEqual(rows, [(1, 900)])

    def test_check_prices_credentials_error_aborts_without_retry(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            init_db(db_path)
            add_watch_item(
                db_path,
                item_code="shop-a:item-a",
                item_url="https://item.rakuten.co.jp/shop-a/item-a/",
                display_name="A",
                target_price=1000,
            )
            add_watch_item(
                db_path,
                item_code="shop-b:item-b",
                item_url="https://item.rakuten.co.jp/shop-b/item-b/",
                display_name="B",
                target_price=2000,
            )
            sleeps = []
            client = FakeClient(
                {"shop-a:item-a": RakutenApiCredentialsError("RAKUTEN_APPLICATION_ID is not set")}
            )

            with self.assertRaises(RakutenApiCredentialsError):
                check_prices(db_path, client, sleep=sleeps.append)

            with sqlite3.connect(db_path) as connection:
                snapshot_count = connection.execute(
                    "SELECT COUNT(*) FROM price_snapshots"
                ).fetchone()[0]

        self.assertEqual(client.requested_item_codes, ["shop-a:item-a"])
        self.assertEqual(sleeps, [])
        self.assertEqual(snapshot_count, 0)

    def test_check_prices_auth_error_aborts_without_retry(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            init_db(db_path)
            add_watch_item(
                db_path,
                item_code="shop-a:item-a",
                item_url="https://item.rakuten.co.jp/shop-a/item-a/",
                display_name="A",
                target_price=1000,
            )
            sleeps = []
            client = FakeClient({"shop-a:item-a": RakutenApiAuthError("forbidden")})

            with self.assertRaises(RakutenApiAuthError):
                check_prices(db_path, client, sleep=sleeps.append)

        self.assertEqual(client.requested_item_codes, ["shop-a:item-a"])
        self.assertEqual(sleeps, [])

    def test_check_prices_logs_failure_after_retry_exhaustion_and_continues(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            init_db(db_path)
            add_watch_item(
                db_path,
                item_code="shop-a:item-a",
                item_url="https://item.rakuten.co.jp/shop-a/item-a/",
                display_name="A",
                target_price=1000,
            )
            add_watch_item(
                db_path,
                item_code="shop-b:item-b",
                item_url="https://item.rakuten.co.jp/shop-b/item-b/",
                display_name="B",
                target_price=2000,
            )
            sleeps = []
            client = FakeClient(
                {
                    "shop-a:item-a": [
                        RakutenApiHttpError("temporary failure"),
                        RakutenApiHttpError("temporary failure"),
                        RakutenApiHttpError("temporary failure"),
                    ],
                    "shop-b:item-b": 1500,
                }
            )

            with self.assertLogs("rakuten_tracker.checker", level=logging.ERROR) as logs:
                result = check_prices(
                    db_path,
                    client,
                    retry_attempts=3,
                    retry_base_delay_seconds=1.0,
                    sleep=sleeps.append,
                )

            with sqlite3.connect(db_path) as connection:
                rows = connection.execute(
                    "SELECT watch_item_id, item_price FROM price_snapshots"
                ).fetchall()

        self.assertEqual(result.checked_count, 2)
        self.assertEqual(result.saved_count, 1)
        self.assertEqual(result.failed_count, 1)
        self.assertEqual(rows, [(2, 1500)])
        self.assertEqual(sleeps, [1.0, 2.0])
        self.assertIn("shop-a:item-a", "\n".join(logs.output))
