import os
import tempfile
import unittest
from pathlib import Path

from rakuten_tracker.config import load_settings


class ConfigTests(unittest.TestCase):
    def test_load_settings_reads_env_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env_file = Path(temp_dir) / ".env"
            env_file.write_text(
                "RAKUTEN_TRACKER_DB_PATH=custom.sqlite3\n"
                "RAKUTEN_TRACKER_LOG_LEVEL=debug\n"
                "RAKUTEN_TRACKER_LOG_FILE=\n"
                "RAKUTEN_TRACKER_LOCK_FILE=custom.lock\n"
                "RAKUTEN_API_TIMEOUT_SECONDS=5.5\n"
                "RAKUTEN_API_FORCE_IPV4=true\n"
                "RAKUTEN_CHECK_RETRY_ATTEMPTS=2\n"
                "RAKUTEN_CHECK_RETRY_BASE_DELAY_SECONDS=0.25\n"
                "RAKUTEN_APPLICATION_ID=app-id\n"
                "RAKUTEN_ACCESS_KEY=access-key\n"
                "NOTIFICATION_WEBHOOK_URL=https://example.test/webhook\n"
                "NOTIFICATION_EMAIL_TO=to@example.test\n"
                "SMTP_HOST=smtp.example.test\n"
                "SMTP_PORT=2525\n"
                "SMTP_USERNAME=user@example.test\n"
                "SMTP_PASSWORD=pass word\n"
                "SMTP_FROM=from@example.test\n"
                "SMTP_USE_TLS=false\n"
                "SMTP_USE_SSL=true\n",
                encoding="utf-8",
            )
            keys = [
                "RAKUTEN_TRACKER_DB_PATH",
                "RAKUTEN_TRACKER_LOG_LEVEL",
                "RAKUTEN_TRACKER_LOG_FILE",
                "RAKUTEN_TRACKER_LOCK_FILE",
                "RAKUTEN_API_TIMEOUT_SECONDS",
                "RAKUTEN_API_FORCE_IPV4",
                "RAKUTEN_CHECK_RETRY_ATTEMPTS",
                "RAKUTEN_CHECK_RETRY_BASE_DELAY_SECONDS",
                "RAKUTEN_APPLICATION_ID",
                "RAKUTEN_ACCESS_KEY",
                "NOTIFICATION_WEBHOOK_URL",
                "NOTIFICATION_EMAIL_TO",
                "SMTP_HOST",
                "SMTP_PORT",
                "SMTP_USERNAME",
                "SMTP_PASSWORD",
                "SMTP_FROM",
                "SMTP_USE_TLS",
                "SMTP_USE_SSL",
            ]
            old_values = {key: os.environ.get(key) for key in keys}
            for key in keys:
                os.environ.pop(key, None)

            try:
                settings = load_settings(env_file)
            finally:
                for key, value in old_values.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value

            self.assertEqual(settings.db_path.name, "custom.sqlite3")
            self.assertEqual(settings.log_level, "DEBUG")
            self.assertIsNone(settings.log_file)
            self.assertEqual(settings.lock_file.name, "custom.lock")
            self.assertEqual(settings.api_timeout_seconds, 5.5)
            self.assertTrue(settings.api_force_ipv4)
            self.assertEqual(settings.check_retry_attempts, 2)
            self.assertEqual(settings.check_retry_base_delay_seconds, 0.25)
            self.assertEqual(settings.rakuten_application_id, "app-id")
            self.assertEqual(settings.rakuten_access_key, "access-key")
            self.assertEqual(
                settings.notification_webhook_url,
                "https://example.test/webhook",
            )
            self.assertEqual(settings.notification_email_to, "to@example.test")
            self.assertEqual(settings.smtp_host, "smtp.example.test")
            self.assertEqual(settings.smtp_port, 2525)
            self.assertEqual(settings.smtp_username, "user@example.test")
            self.assertEqual(settings.smtp_password, "password")
            self.assertEqual(settings.smtp_from, "from@example.test")
            self.assertFalse(settings.smtp_use_tls)
            self.assertTrue(settings.smtp_use_ssl)
