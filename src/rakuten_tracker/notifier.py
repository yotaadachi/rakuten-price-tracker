from __future__ import annotations

import json
import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Callable, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .rakuten_api import RakutenItem

logger = logging.getLogger(__name__)

WebhookTransport = Callable[[str, bytes, float], bytes]
SmtpFactory = Callable[[str, int, float], smtplib.SMTP]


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


class EmailNotifier:
    channel = "email"

    def __init__(
        self,
        *,
        smtp_host: str,
        smtp_port: int,
        smtp_from: str,
        smtp_to: str,
        smtp_username: str | None = None,
        smtp_password: str | None = None,
        use_tls: bool = True,
        use_ssl: bool = False,
        timeout: float = 10.0,
        smtp_factory: SmtpFactory | None = None,
    ) -> None:
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port
        self.smtp_from = smtp_from
        self.smtp_to = smtp_to
        self.smtp_username = smtp_username
        self.smtp_password = smtp_password
        self.use_tls = use_tls
        self.use_ssl = use_ssl
        self.timeout = timeout
        self.smtp_factory = smtp_factory or (
            smtplib.SMTP_SSL if use_ssl else smtplib.SMTP
        )

    def send(self, message: PriceAlertMessage) -> None:
        email = EmailMessage()
        email["Subject"] = (
            f"楽天価格アラート: {message.display_name} "
            f"{message.current_price:,}円"
        )
        email["From"] = self.smtp_from
        email["To"] = self.smtp_to
        email.set_content(_format_alert_text(message))

        try:
            with self.smtp_factory(
                self.smtp_host,
                self.smtp_port,
                self.timeout,
            ) as smtp:
                if self.use_tls and not self.use_ssl:
                    smtp.starttls()
                if self.smtp_username and self.smtp_password:
                    smtp.login(self.smtp_username, self.smtp_password)
                smtp.send_message(email)
        except (OSError, smtplib.SMTPException) as exc:
            logger.warning(
                "Failed to send price alert email: watch_item_id=%s error=%s",
                message.watch_item_id,
                exc,
            )
            raise NotificationError(str(exc)) from exc


class CompositeNotifier:
    def __init__(self, notifiers: list[Notifier]) -> None:
        if not notifiers:
            raise ValueError("notifiers must not be empty")
        self.notifiers = notifiers
        self.channel = ",".join(notifier.channel for notifier in notifiers)

    def send(self, message: PriceAlertMessage) -> None:
        errors = []
        for notifier in self.notifiers:
            try:
                notifier.send(message)
            except NotificationError as exc:
                errors.append(f"{notifier.channel}: {exc}")

        if errors:
            raise NotificationError("; ".join(errors))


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
