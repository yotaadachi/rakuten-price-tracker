import unittest

from rakuten_tracker.url_parser import RakutenUrlError, parse_rakuten_item_url


class RakutenUrlParserTests(unittest.TestCase):
    def test_parse_item_url_builds_item_code(self):
        parsed = parse_rakuten_item_url(
            "https://item.rakuten.co.jp/example-shop/example-item/"
        )

        self.assertEqual(parsed.shop_code, "example-shop")
        self.assertEqual(parsed.item_path, "example-item")
        self.assertEqual(parsed.item_code, "example-shop:example-item")
        self.assertEqual(
            parsed.normalized_url,
            "https://item.rakuten.co.jp/example-shop/example-item/",
        )

    def test_parse_item_url_ignores_query_and_fragment(self):
        parsed = parse_rakuten_item_url(
            "https://item.rakuten.co.jp/example-shop/example-item/?scid=x#detail"
        )

        self.assertEqual(parsed.item_code, "example-shop:example-item")

    def test_parse_item_url_supports_nested_item_path(self):
        parsed = parse_rakuten_item_url(
            "https://item.rakuten.co.jp/example-shop/category/example-item/"
        )

        self.assertEqual(parsed.item_code, "example-shop:category/example-item")

    def test_parse_item_url_rejects_non_rakuten_url(self):
        with self.assertRaisesRegex(RakutenUrlError, "item.rakuten.co.jp"):
            parse_rakuten_item_url("https://example.com/example-shop/example-item/")

    def test_parse_item_url_rejects_missing_item_path(self):
        with self.assertRaisesRegex(RakutenUrlError, "ショップコードと商品パス"):
            parse_rakuten_item_url("https://item.rakuten.co.jp/example-shop/")
