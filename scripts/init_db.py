from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from rakuten_tracker.config import load_settings
from rakuten_tracker.db import init_db
from rakuten_tracker.logging_config import configure_logging


def main() -> int:
    settings = load_settings()
    configure_logging(settings.log_level, settings.log_file)
    init_db(settings.db_path)
    print(f"Initialized database: {settings.db_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
