from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Callable, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .rakuten_api import RakutenItem

logger = logging.getLogger(__name__)

WebhookTransport = Callable[[str, bytes, float], bytes]


class NotificationError(Exception):
    """Raised when a notification channel cannot deliver a message."""


class Notifier(Protocol):
    channel: str

    def send(self, message: "PriceAlertMessage") -> None:
        """Send a price alert."""


@dataclass(frozen=True)
class PriceAlertMessage:
    watch_item_id: int
    display_name: str
    item_url: str
    target_price: int
    current_price: int
    item: RakutenItem
    reason: str = "target_price_reached"


class WebhookNotifier:
    channel = "webhook"

    def __init__(
        self,
        webhook_url: str,
        *,
        timeout: float = 10.0,
        transport: WebhookTransport | None = None,
    ) -> None:
        self.webhook_url = webhook_url
        self.timeout = timeout
        self.transport = transport or _urlopen_json_transport

    def send(self, message: PriceAlertMessage) -> None:
        payload = {
            "text": _format_alert_text(message),
            "watch_item_id": message.watch_item_id,
            "display_name": message.display_name,
            "item_url": message.item_url,
            "target_price": message.target_price,
            "current_price": message.current_price,
            "reason": message.reason,
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.transport(self.webhook_url, body, self.timeout)
        except (HTTPError, URLError, OSError) as exc:
            logger.warning(
                "Failed to send price alert webhook: watch_item_id=%s error=%s",
                message.watch_item_id,
                exc,
            )
            raise NotificationError(str(exc)) from exc


def should_notify(
    *,
    current_price: int,
    target_price: int,
    last_notification_price: int | None,
    hours_since_last_notification: float | None,
) -> bool:
    if current_price > target_price:
        return False
    if last_notification_price != current_price:
        return True
    if hours_since_last_notification is None:
        return True
    return hours_since_last_notification >= 24


def _urlopen_json_transport(url: str, body: bytes, timeout: float) -> bytes:
    request = Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=timeout) as response:
        return response.read()


def _format_alert_text(message: PriceAlertMessage) -> str:
    return (
        "楽天価格アラート\n"
        f"商品: {message.display_name}\n"
        f"現在価格: {message.current_price:,}円\n"
        f"希望価格: {message.target_price:,}円\n"
        f"URL: {message.item_url}"
    )
