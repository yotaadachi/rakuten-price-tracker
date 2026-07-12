import logging
import tempfile
import unittest
from pathlib import Path

from rakuten_tracker.logging_config import configure_logging


class LoggingConfigTests(unittest.TestCase):
    def tearDown(self):
        configure_logging(log_file=None)

    def test_configure_logging_closes_replaced_file_handlers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            first_log = Path(temp_dir) / "first.log"
            second_log = Path(temp_dir) / "second.log"

            configure_logging(log_file=first_log)
            old_handlers = logging.getLogger().handlers[:]
            file_handlers = [
                handler
                for handler in old_handlers
                if isinstance(handler, logging.FileHandler)
            ]
            self.assertEqual(1, len(file_handlers))

            configure_logging(log_file=second_log)

            self.assertTrue(file_handlers[0].stream is None)
            logging.getLogger(__name__).info("second log is writable")
            self.assertTrue(second_log.exists())
