import tempfile
import unittest
from pathlib import Path

from rakuten_tracker.scheduler import FileLock, LockAlreadyHeldError


class SchedulerTests(unittest.TestCase):
    def test_file_lock_prevents_duplicate_acquisition(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            lock_path = Path(temp_dir) / "locks" / "check.lock"

            with FileLock(lock_path):
                self.assertTrue(lock_path.exists())
                with self.assertRaises(LockAlreadyHeldError) as caught:
                    with FileLock(lock_path):
                        pass

            self.assertIn("pid=", str(caught.exception))
            self.assertFalse(lock_path.exists())

    def test_file_lock_removes_lock_after_exception(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            lock_path = Path(temp_dir) / "check.lock"

            with self.assertRaises(RuntimeError):
                with FileLock(lock_path):
                    raise RuntimeError("boom")

            self.assertFalse(lock_path.exists())
