from __future__ import annotations

import logging
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from .db import (
    get_enabled_watch_items,
    get_last_sent_notification,
    save_notification,
    save_price_snapshot,
)
from .notifier import NotificationError, Notifier, PriceAlertMessage, should_notify
from .rakuten_api import (
    RakutenApiAuthError,
    RakutenApiClient,
    RakutenApiCredentialsError,
    RakutenApiError,
    RakutenItem,
)

logger = logging.getLogger(__name__)

JOB_FATAL_API_ERRORS = (RakutenApiCredentialsError, RakutenApiAuthError)


@dataclass(frozen=True)
class CheckResult:
    checked_count: int
    saved_count: int
    failed_count: int


def check_prices(
    db_path: Path,
    client: RakutenApiClient,
    notifier: Notifier | None = None,
    *,
    now: datetime | None = None,
    retry_attempts: int = 3,
    retry_base_delay_seconds: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> CheckResult:
    if retry_attempts <= 0:
        raise ValueError("retry_attempts must be greater than 0")
    if retry_base_delay_seconds <= 0:
        raise ValueError("retry_base_delay_seconds must be greater than 0")

    watch_items = get_enabled_watch_items(db_path)
    saved_count = 0
    failed_count = 0
    checked_at = now or datetime.now()

    for watch_item in watch_items:
        item_id = int(watch_item["id"])
        item_code = str(watch_item["item_code"])
        try:
            fetched_item = _fetch_item_with_retry(
                client,
                item_code,
                attempts=retry_attempts,
                base_delay_seconds=retry_base_delay_seconds,
                sleep=sleep,
            )
            save_price_snapshot(db_path, watch_item_id=item_id, item=fetched_item)
        except JOB_FATAL_API_ERRORS:
            logger.exception(
                "Rakuten API credentials/authentication failure; aborting check job"
            )
            raise
        except RakutenApiError:
            failed_count += 1
            logger.exception(
                "Failed to check Rakuten item: watch_item_id=%s item_code=%s",
                item_id,
                item_code,
            )
            continue

        saved_count += 1
        _maybe_send_notification(
            db_path,
            watch_item=watch_item,
            fetched_item=fetched_item,
            notifier=notifier,
            now=checked_at,
        )
        logger.info(
            "Saved Rakuten price snapshot: watch_item_id=%s item_code=%s price=%s",
            item_id,
            item_code,
            fetched_item.item_price,
        )

    return CheckResult(
        checked_count=len(watch_items),
        saved_count=saved_count,
        failed_count=failed_count,
    )


def _fetch_item_with_retry(
    client: RakutenApiClient,
    item_code: str,
    *,
    attempts: int,
    base_delay_seconds: float,
    sleep: Callable[[float], None],
) -> RakutenItem:
    for attempt in range(1, attempts + 1):
        try:
            return client.fetch_item_by_code(item_code)
        except JOB_FATAL_API_ERRORS:
            raise
        except RakutenApiError:
            if attempt >= attempts:
                raise
            delay = base_delay_seconds * (2 ** (attempt - 1))
            logger.warning(
                "Retrying Rakuten item fetch after failure: item_code=%s attempt=%s/%s delay=%s",
                item_code,
                attempt + 1,
                attempts,
                delay,
                exc_info=True,
            )
            sleep(delay)
    raise AssertionError("unreachable")


def _maybe_send_notification(
    db_path: Path,
    *,
    watch_item: sqlite3.Row,
    fetched_item: RakutenItem,
    notifier: Notifier | None,
    now: datetime,
) -> None:
    item_id = int(watch_item["id"])
    target_price = int(watch_item["target_price"])
    current_price = int(fetched_item.item_price)
    last_notification = get_last_sent_notification(db_path, watch_item_id=item_id)
    last_price = None
    hours_since_last = None
    if last_notification is not None:
        last_price = int(last_notification["current_price"])
        last_sent_at = datetime.fromisoformat(str(last_notification["sent_at"]))
        hours_since_last = (now - last_sent_at).total_seconds() / 3600

    if not should_notify(
        current_price=current_price,
        target_price=target_price,
        last_notification_price=last_price,
        hours_since_last_notification=hours_since_last,
    ):
        return

    if notifier is None:
        logger.info(
            "Skipping price alert because webhook is not configured: watch_item_id=%s",
            item_id,
        )
        return

    message = PriceAlertMessage(
        watch_item_id=item_id,
        display_name=str(watch_item["display_name"]),
        item_url=str(watch_item["item_url"]),
        target_price=target_price,
        current_price=current_price,
        item=fetched_item,
    )
    try:
        notifier.send(message)
    except NotificationError as exc:
        save_notification(
            db_path,
            watch_item_id=item_id,
            reason=message.reason,
            target_price=target_price,
            current_price=current_price,
            channel=notifier.channel,
            status="failed",
            error_message=str(exc),
            sent_at=now,
        )
        logger.exception("Price alert notification failed: watch_item_id=%s", item_id)
        return

    save_notification(
        db_path,
        watch_item_id=item_id,
        reason=message.reason,
        target_price=target_price,
        current_price=current_price,
        channel=notifier.channel,
        status="sent",
        sent_at=now,
    )
