import json
import unittest
from urllib.error import URLError

from rakuten_tracker.notifier import (
    NotificationError,
    PriceAlertMessage,
    WebhookNotifier,
    should_notify,
)
from rakuten_tracker.rakuten_api import RakutenItem


def make_item(price=980):
    return RakutenItem(
        item_code="shop:item",
        item_name="API商品名",
        item_price=price,
        item_url="https://item.rakuten.co.jp/shop/item/",
        availability=1,
        postage_flag=0,
        point_rate=1,
        start_time=None,
        end_time=None,
        shop_name=None,
        shop_code=None,
    )


class NotifierTests(unittest.TestCase):
    def test_should_notify_only_when_current_price_is_at_or_below_target(self):
        self.assertTrue(
            should_notify(
                current_price=1000,
                target_price=1000,
                last_notification_price=None,
                hours_since_last_notification=None,
            )
        )
        self.assertFalse(
            should_notify(
                current_price=1001,
                target_price=1000,
                last_notification_price=None,
                hours_since_last_notification=None,
            )
        )

    def test_should_notify_suppresses_same_price_under_24_hours(self):
        self.assertFalse(
            should_notify(
                current_price=900,
                target_price=1000,
                last_notification_price=900,
                hours_since_last_notification=23.9,
            )
        )
        self.assertTrue(
            should_notify(
                current_price=900,
                target_price=1000,
                last_notification_price=900,
                hours_since_last_notification=24,
            )
        )

    def test_webhook_notifier_posts_simple_json_payload(self):
        calls = []

        def transport(url, body, timeout):
            calls.append((url, body, timeout))
            return b"ok"

        notifier = WebhookNotifier("https://example.test/webhook", transport=transport)
        notifier.send(
            PriceAlertMessage(
                watch_item_id=1,
                display_name="サンプル",
                item_url="https://item.rakuten.co.jp/shop/item/",
                target_price=1000,
                current_price=980,
                item=make_item(),
            )
        )

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "https://example.test/webhook")
        payload = json.loads(calls[0][1].decode("utf-8"))
        self.assertEqual(payload["watch_item_id"], 1)
        self.assertEqual(payload["current_price"], 980)
        self.assertIn("楽天価格アラート", payload["text"])

    def test_webhook_notifier_wraps_transport_errors(self):
        def transport(_url, _body, _timeout):
            raise URLError("down")

        notifier = WebhookNotifier("https://example.test/webhook", transport=transport)
        with self.assertRaises(NotificationError):
            notifier.send(
                PriceAlertMessage(
                    watch_item_id=1,
                    display_name="サンプル",
                    item_url="https://item.rakuten.co.jp/shop/item/",
                    target_price=1000,
                    current_price=980,
                    item=make_item(),
                )
            )
