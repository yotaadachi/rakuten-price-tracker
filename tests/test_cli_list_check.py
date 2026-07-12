import contextlib
import io
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rakuten_tracker.cli import main
from rakuten_tracker.rakuten_api import RakutenApiCredentialsError, RakutenItem


def notification_env_disabled():
    return {
        "NOTIFICATION_WEBHOOK_URL": "",
        "NOTIFICATION_EMAIL_TO": "",
        "SMTP_HOST": "",
        "SMTP_USERNAME": "",
        "SMTP_PASSWORD": "",
        "SMTP_FROM": "",
    }


class FakeClient:
    def __init__(self, error=None):
        self.error = error

    def fetch_item_by_code(self, item_code):
        if self.error:
            raise self.error
        return RakutenItem(
            item_code=item_code,
            item_name="API商品名",
            item_price=1234,
            item_url="https://item.rakuten.co.jp/example-shop/example-item/",
            availability=1,
            postage_flag=0,
            point_rate=1,
            start_time=None,
            end_time=None,
            shop_name=None,
            shop_code=None,
        )


class CliListCheckTests(unittest.TestCase):
    def test_check_saves_snapshot_and_list_prints_latest_price(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            env = {
                "RAKUTEN_TRACKER_DB_PATH": str(db_path),
                **notification_env_disabled(),
            }

            with patch.dict(os.environ, env, clear=False):
                self.assertEqual(
                    main(
                        [
                            "add",
                            "--url",
                            "https://item.rakuten.co.jp/example-shop/example-item/",
                            "--target-price",
                            "1500",
                            "--name",
                            "サンプル",
                        ]
                    ),
                    0,
                )
                with patch(
                    "rakuten_tracker.cli.RakutenApiClient.from_settings",
                    return_value=FakeClient(),
                ):
                    check_stdout = io.StringIO()
                    with contextlib.redirect_stdout(check_stdout):
                        check_exit = main(["check"])

                list_stdout = io.StringIO()
                with contextlib.redirect_stdout(list_stdout):
                    list_exit = main(["list"])

            self.assertEqual(check_exit, 0)
            self.assertEqual(list_exit, 0)
            self.assertIn("1 saved, 0 failed", check_stdout.getvalue())
            list_output = list_stdout.getvalue()
            self.assertIn("ID\tName\tTarget Price\tLatest Price\tLast Checked\tStatus", list_output)
            self.assertIn("1\tサンプル\t1500\t1234\t", list_output)
            self.assertIn("\tenabled", list_output)

    def test_disable_marks_watch_item_disabled(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"

            with patch.dict(
                os.environ,
                {
                    "RAKUTEN_TRACKER_DB_PATH": str(db_path),
                    **notification_env_disabled(),
                },
                clear=False,
            ):
                main(
                    [
                        "add",
                        "--url",
                        "https://item.rakuten.co.jp/example-shop/example-item/",
                        "--target-price",
                        "1500",
                    ]
                )
                disable_stdout = io.StringIO()
                with contextlib.redirect_stdout(disable_stdout):
                    exit_code = main(["disable", "--id", "1"])

            with sqlite3.connect(db_path) as connection:
                enabled = connection.execute(
                    "SELECT enabled FROM watch_items WHERE id = 1"
                ).fetchone()[0]

        self.assertEqual(exit_code, 0)
        self.assertEqual(enabled, 0)
        self.assertIn("Disabled watch item #1", disable_stdout.getvalue())

    def test_check_skips_when_lock_file_exists(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"
            lock_path = Path(temp_dir) / "check.lock"
            lock_path.write_text("pid=123\nstarted_at=2026-07-11 09:00:00\n", encoding="utf-8")

            with patch.dict(
                os.environ,
                {
                    "RAKUTEN_TRACKER_DB_PATH": str(db_path),
                    "RAKUTEN_TRACKER_LOCK_FILE": str(lock_path),
                    **notification_env_disabled(),
                },
                clear=False,
            ):
                stdout = io.StringIO()
                with patch(
                    "rakuten_tracker.cli.RakutenApiClient.from_settings",
                    return_value=FakeClient(),
                ), contextlib.redirect_stdout(stdout):
                    exit_code = main(["check"])
            lock_still_exists = lock_path.exists()

        self.assertEqual(exit_code, 0)
        self.assertIn("already running", stdout.getvalue())
        self.assertTrue(lock_still_exists)

    def test_check_exits_nonzero_for_credentials_error(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "tracker.sqlite3"

            with patch.dict(
                os.environ,
                {
                    "RAKUTEN_TRACKER_DB_PATH": str(db_path),
                    **notification_env_disabled(),
                },
                clear=False,
            ):
                main(
                    [
                        "add",
                        "--url",
                        "https://item.rakuten.co.jp/example-shop/example-item/",
                        "--target-price",
                        "1500",
                    ]
                )
                stdout = io.StringIO()
                with patch(
                    "rakuten_tracker.cli.RakutenApiClient.from_settings",
                    return_value=FakeClient(
                        error=RakutenApiCredentialsError(
                            "RAKUTEN_APPLICATION_ID is not set"
                        )
                    ),
                ), contextlib.redirect_stdout(stdout):
                    exit_code = main(["check"])

        self.assertEqual(exit_code, 1)
        self.assertIn("RAKUTEN_APPLICATION_ID is not set", stdout.getvalue())
