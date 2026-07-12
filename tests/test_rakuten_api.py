import json
import unittest
from io import BytesIO
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

from rakuten_tracker.rakuten_api import (
    DEFAULT_ELEMENTS,
    RakutenApiAuthError,
    RakutenApiClient,
    RakutenApiCredentialsError,
    RakutenApiHttpError,
    RakutenApiResponseError,
    RakutenItemNotFoundError,
)


class RakutenApiClientTests(unittest.TestCase):
    def test_fetch_item_by_code_returns_item_and_requests_expected_elements(self):
        calls = []

        def transport(url, timeout):
            calls.append((url, timeout))
            return json.dumps(
                {
                    "Items": [
                        {
                            "Item": {
                                "itemCode": "shop:item",
                                "itemName": "Test item",
                                "itemPrice": 1980,
                                "itemUrl": "https://item.rakuten.co.jp/shop/item/",
                                "availability": 1,
                                "postageFlag": 0,
                                "pointRate": 3,
                                "startTime": "2026-07-01 00:00",
                                "endTime": "2026-07-31 23:59",
                                "shopName": "Test shop",
                                "shopCode": "shop",
                            }
                        }
                    ]
                }
            ).encode("utf-8")

        client = RakutenApiClient(
            application_id="app-id",
            access_key="access-key",
            affiliate_id="affiliate-id",
            timeout=3.0,
            transport=transport,
        )

        item = client.fetch_item_by_code("shop:item")

        self.assertEqual(item.item_code, "shop:item")
        self.assertEqual(item.item_name, "Test item")
        self.assertEqual(item.item_price, 1980)
        self.assertEqual(item.availability, 1)
        self.assertEqual(item.postage_flag, 0)
        self.assertEqual(item.point_rate, 3)
        self.assertEqual(item.shop_code, "shop")

        requested_url, timeout = calls[0]
        query = parse_qs(urlparse(requested_url).query)
        self.assertEqual(timeout, 3.0)
        self.assertEqual(query["applicationId"], ["app-id"])
        self.assertEqual(query["accessKey"], ["access-key"])
        self.assertEqual(query["affiliateId"], ["affiliate-id"])
        self.assertEqual(query["itemCode"], ["shop:item"])
        self.assertEqual(query["formatVersion"], ["2"])
        self.assertEqual(query["elements"], [",".join(DEFAULT_ELEMENTS)])

    def test_fetch_item_by_code_supports_format_version_2_response(self):
        def transport(_url, _timeout):
            return json.dumps(
                {
                    "items": [
                        {
                            "itemCode": "shop:item",
                            "itemName": "Test item",
                            "itemPrice": 1980,
                            "itemUrl": "https://item.rakuten.co.jp/shop/item/",
                            "availability": 1,
                            "postageFlag": 0,
                            "pointRate": 3,
                            "shopName": "Test shop",
                            "shopCode": "shop",
                        }
                    ]
                }
            ).encode("utf-8")

        client = RakutenApiClient(
            application_id="app-id",
            access_key="access-key",
            transport=transport,
        )

        item = client.fetch_item_by_code("shop:item")

        self.assertEqual(item.item_code, "shop:item")
        self.assertEqual(item.item_name, "Test item")
        self.assertEqual(item.item_price, 1980)

    def test_missing_application_id_raises_credentials_error(self):
        client = RakutenApiClient(
            application_id=None,
            access_key="access-key",
            transport=lambda _url, _timeout: b"{}",
        )

        with self.assertRaises(RakutenApiCredentialsError):
            client.fetch_item_by_code("shop:item")

    def test_missing_access_key_raises_credentials_error(self):
        client = RakutenApiClient(
            application_id="app-id",
            access_key=None,
            transport=lambda _url, _timeout: b"{}",
        )

        with self.assertRaises(RakutenApiCredentialsError):
            client.fetch_item_by_code("shop:item")

    def test_empty_items_raises_item_not_found(self):
        client = RakutenApiClient(
            application_id="app-id",
            access_key="access-key",
            transport=lambda _url, _timeout: b'{"Items":[]}',
        )

        with self.assertRaises(RakutenItemNotFoundError):
            client.fetch_item_by_code("shop:missing")

    def test_auth_http_error_raises_auth_error(self):
        def transport(_url, _timeout):
            raise HTTPError(
                url="https://example.test",
                code=401,
                msg="Unauthorized",
                hdrs={},
                fp=BytesIO(b'{"error_description":"invalid applicationId"}'),
            )

        client = RakutenApiClient(
            application_id="bad-app-id",
            access_key="access-key",
            transport=transport,
        )

        with self.assertRaisesRegex(RakutenApiAuthError, "invalid applicationId"):
            client.fetch_item_by_code("shop:item")

    def test_non_auth_http_error_raises_http_error(self):
        def transport(_url, _timeout):
            raise HTTPError(
                url="https://example.test",
                code=500,
                msg="Server Error",
                hdrs={},
                fp=BytesIO(b""),
            )

        client = RakutenApiClient(
            application_id="app-id",
            access_key="access-key",
            transport=transport,
        )

        with self.assertRaises(RakutenApiHttpError):
            client.fetch_item_by_code("shop:item")

    def test_malformed_response_raises_response_error(self):
        client = RakutenApiClient(
            application_id="app-id",
            access_key="access-key",
            transport=lambda _url, _timeout: b'{"Items":[{"Item":{"itemCode":"shop:item"}}]}',
        )

        with self.assertRaises(RakutenApiResponseError):
            client.fetch_item_by_code("shop:item")


if __name__ == "__main__":
    unittest.main()
