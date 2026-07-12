from __future__ import annotations

import argparse
import logging
from typing import Optional

from .checker import check_prices
from .config import load_settings
from .db import (
    add_watch_item,
    disable_watch_item,
    init_db,
    list_watch_items_with_latest_price,
)
from .logging_config import configure_logging
from .notifier import CompositeNotifier, EmailNotifier, Notifier, WebhookNotifier
from .rakuten_api import RakutenApiClient, RakutenApiError
from .scheduler import FileLock, LockAlreadyHeldError
from .url_parser import RakutenUrlError, parse_rakuten_item_url

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rakuten-tracker",
        description="Track Rakuten Ichiba item prices from the command line.",
    )
    subparsers = parser.add_subparsers(dest="command")

    init_parser = subparsers.add_parser("init-db", help="Initialize the SQLite database.")
    init_parser.set_defaults(func=_init_db_command)

    add_parser = subparsers.add_parser("add", help="Add a Rakuten item to watch.")
    add_parser.add_argument("--url", required=True, help="Rakuten item URL.")
    add_parser.add_argument(
        "--target-price",
        required=True,
        type=_positive_int,
        help="Target price in JPY.",
    )
    add_parser.add_argument("--name", help="Display name for the item.")
    add_parser.set_defaults(func=_add_command)

    list_parser = subparsers.add_parser("list", help="List watched Rakuten items.")
    list_parser.set_defaults(func=_list_command)

    check_parser = subparsers.add_parser("check", help="Fetch prices for enabled items.")
    check_parser.set_defaults(func=_check_command)

    disable_parser = subparsers.add_parser("disable", help="Disable a watch item.")
    disable_parser.add_argument("--id", required=True, type=_positive_int, help="Watch item ID.")
    disable_parser.set_defaults(func=_disable_command)

    return parser


def main(argv: Optional[list] = None) -> int:
    settings = load_settings()
    configure_logging(settings.log_level, settings.log_file)

    parser = build_parser()
    args = parser.parse_args(argv)

    if not hasattr(args, "func"):
        parser.print_help()
        return 0

    return args.func(args)


def _init_db_command(_args: argparse.Namespace) -> int:
    settings = load_settings()
    init_db(settings.db_path)
    logger.info("Database ready: %s", settings.db_path)
    print(f"Initialized database: {settings.db_path}")
    return 0


def _add_command(args: argparse.Namespace) -> int:
    settings = load_settings()
    init_db(settings.db_path)

    try:
        parsed_url = parse_rakuten_item_url(args.url)
        watch_item_id = add_watch_item(
            settings.db_path,
            item_code=parsed_url.item_code,
            item_url=parsed_url.normalized_url,
            display_name=args.name,
            target_price=args.target_price,
        )
    except (RakutenUrlError, ValueError) as exc:
        print(f"Error: {exc}")
        return 1

    print(f"Added watch item #{watch_item_id}: {parsed_url.item_code}")
    return 0


def _list_command(_args: argparse.Namespace) -> int:
    settings = load_settings()
    init_db(settings.db_path)

    rows = list_watch_items_with_latest_price(settings.db_path)
    if not rows:
        print("No watch items.")
        return 0

    print("ID\tName\tTarget Price\tLatest Price\tLast Checked\tStatus")
    for row in rows:
        latest_price = _format_nullable(row["latest_price"])
        last_checked = _format_nullable(row["latest_captured_at"])
        status = "enabled" if row["enabled"] else "disabled"
        print(
            "\t".join(
                [
                    str(row["id"]),
                    str(row["display_name"]),
                    str(row["target_price"]),
                    latest_price,
                    last_checked,
                    status,
                ]
            )
        )
    return 0


def _check_command(_args: argparse.Namespace) -> int:
    settings = load_settings()
    init_db(settings.db_path)

    client = RakutenApiClient.from_settings(settings)
    notifier = _build_notifier(settings)
    try:
        with FileLock(settings.lock_file):
            result = check_prices(
                settings.db_path,
                client,
                notifier,
                retry_attempts=settings.check_retry_attempts,
                retry_base_delay_seconds=settings.check_retry_base_delay_seconds,
            )
    except LockAlreadyHeldError as exc:
        logger.warning("Skipped check because lock is already held: %s", settings.lock_file)
        print(
            "Check is already running; skipped duplicate job. "
            f"Lock file: {settings.lock_file} ({exc})"
        )
        return 0
    except RakutenApiError as exc:
        print(f"Error: {exc}")
        return 1

    print(
        "Checked {checked} items: {saved} saved, {failed} failed.".format(
            checked=result.checked_count,
            saved=result.saved_count,
            failed=result.failed_count,
        )
    )
    return 0


def _disable_command(args: argparse.Namespace) -> int:
    settings = load_settings()
    init_db(settings.db_path)

    disabled = disable_watch_item(settings.db_path, watch_item_id=args.id)
    if not disabled:
        print(f"Error: watch item not found: {args.id}")
        return 1

    print(f"Disabled watch item #{args.id}")
    return 0


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("整数で指定してください。") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("1以上の金額を指定してください。")
    return parsed


def _format_nullable(value: object) -> str:
    if value is None:
        return "-"
    return str(value)


def _build_notifier(settings) -> Notifier | None:
    notifiers: list[Notifier] = []
    if settings.notification_webhook_url:
        notifiers.append(WebhookNotifier(settings.notification_webhook_url))

    email_is_partially_configured = any(
        [
            settings.notification_email_to,
            settings.smtp_host,
            settings.smtp_username,
            settings.smtp_password,
            settings.smtp_from,
        ]
    )
    email_is_ready = (
        settings.notification_email_to
        and settings.smtp_host
        and settings.smtp_from
    )
    if email_is_ready:
        notifiers.append(
            EmailNotifier(
                smtp_host=settings.smtp_host,
                smtp_port=settings.smtp_port,
                smtp_from=settings.smtp_from,
                smtp_to=settings.notification_email_to,
                smtp_username=settings.smtp_username,
                smtp_password=settings.smtp_password,
                use_tls=settings.smtp_use_tls,
                use_ssl=settings.smtp_use_ssl,
            )
        )
    elif email_is_partially_configured:
        logger.warning(
            "Email notification is partially configured; "
            "NOTIFICATION_EMAIL_TO, SMTP_HOST, and SMTP_FROM are required."
        )

    if not notifiers:
        return None
    if len(notifiers) == 1:
        return notifiers[0]
    return CompositeNotifier(notifiers)
