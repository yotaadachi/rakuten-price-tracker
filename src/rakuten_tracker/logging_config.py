from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional


def configure_logging(level: str = "INFO", log_file: Optional[Path] = None) -> None:
    _clear_root_handlers()

    handlers: List[logging.Handler] = [logging.StreamHandler()]

    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        handlers=handlers,
    )


def _clear_root_handlers() -> None:
    root_logger = logging.getLogger()
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
        handler.flush()
        handler.close()
