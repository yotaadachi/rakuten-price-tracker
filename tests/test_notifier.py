import json
import unittest
from urllib.error import URLError

from rakuten_tracker.notifier import (
    CompositeNotifier,
    EmailNotifier,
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

    def test_email_notifier_sends_price_alert_email(self):
        smtp = FakeSmtp()
        notifier = EmailNotifier(
            smtp_host="smtp.example.test",
            smtp_port=587,
            smtp_from="from@example.test",
            smtp_to="to@example.test",
            smtp_username="user@example.test",
            smtp_password="password",
            smtp_factory=lambda host, port, timeout: smtp.connect(host, port, timeout),
        )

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

        self.assertEqual(smtp.host, "smtp.example.test")
        self.assertEqual(smtp.port, 587)
        self.assertTrue(smtp.started_tls)
        self.assertEqual(smtp.login_call, ("user@example.test", "password"))
        self.assertEqual(len(smtp.sent_messages), 1)
        sent = smtp.sent_messages[0]
        self.assertEqual(sent["From"], "from@example.test")
        self.assertEqual(sent["To"], "to@example.test")
        self.assertIn("楽天価格アラート", sent.get_content())
        self.assertIn("980円", sent.get_content())

    def test_email_notifier_wraps_smtp_errors(self):
        smtp = FakeSmtp(error=OSError("smtp down"))
        notifier = EmailNotifier(
            smtp_host="smtp.example.test",
            smtp_port=587,
            smtp_from="from@example.test",
            smtp_to="to@example.test",
            smtp_factory=lambda host, port, timeout: smtp.connect(host, port, timeout),
        )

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

    def test_composite_notifier_sends_to_all_destinations(self):
        first = FakeNotifier("first")
        second = FakeNotifier("second")
        notifier = CompositeNotifier([first, second])
        message = PriceAlertMessage(
            watch_item_id=1,
            display_name="サンプル",
            item_url="https://item.rakuten.co.jp/shop/item/",
            target_price=1000,
            current_price=980,
            item=make_item(),
        )

        notifier.send(message)

        self.assertEqual(notifier.channel, "first,second")
        self.assertEqual(first.messages, [message])
        self.assertEqual(second.messages, [message])


class FakeSmtp:
    def __init__(self, error=None):
        self.error = error
        self.host = None
        self.port = None
        self.timeout = None
        self.started_tls = False
        self.login_call = None
        self.sent_messages = []

    def connect(self, host, port, timeout):
        self.host = host
        self.port = port
        self.timeout = timeout
        return self

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return None

    def starttls(self):
        self.started_tls = True

    def login(self, username, password):
        self.login_call = (username, password)

    def send_message(self, message):
        if self.error:
            raise self.error
        self.sent_messages.append(message)


class FakeNotifier:
    def __init__(self, channel):
        self.channel = channel
        self.messages = []

    def send(self, message):
        self.messages.append(message)
