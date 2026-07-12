from __future__ import annotations

import json
import logging
import socket
from dataclasses import dataclass
from contextlib import contextmanager
from typing import Any, Callable, Dict, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from rakuten_tracker.config import Settings

logger = logging.getLogger(__name__)


ICHIBA_ITEM_SEARCH_URL = "https://openapi.rakuten.co.jp/ichibams/api/IchibaItem/Search/20260701"

DEFAULT_ELEMENTS = (
    "itemCode",
    "itemName",
    "itemPrice",
    "itemUrl",
    "availability",
    "postageFlag",
    "pointRate",
    "startTime",
    "endTime",
    "shopName",
    "shopCode",
)

Transport = Callable[[str, float], bytes]


class RakutenApiError(Exception):
    """Base class for Rakuten API client errors."""


class RakutenApiCredentialsError(RakutenApiError):
    """Raised when required API credentials are missing."""


class RakutenApiAuthError(RakutenApiError):
    """Raised when Rakuten rejects API credentials or authorization."""


class RakutenApiHttpError(RakutenApiError):
    """Raised for non-auth HTTP or network errors."""


class RakutenItemNotFoundError(RakutenApiError):
    """Raised when the API returns no item for the requested itemCode."""


class RakutenApiResponseError(RakutenApiError):
    """Raised when the API response cannot be parsed or is malformed."""


@dataclass(frozen=True)
class RakutenItem:
    item_code: str
    item_name: str
    item_price: int
    item_url: str
    availability: Optional[int]
    postage_flag: Optional[int]
    point_rate: Optional[int]
    start_time: Optional[str]
    end_time: Optional[str]
    shop_name: Optional[str]
    shop_code: Optional[str]

    @classmethod
    def from_api_item(cls, item: Dict[str, Any]) -> "RakutenItem":
        try:
            return cls(
                item_code=str(item["itemCode"]),
                item_name=str(item["itemName"]),
                item_price=int(item["itemPrice"]),
                item_url=str(item["itemUrl"]),
                availability=_optional_int(item.get("availability")),
                postage_flag=_optional_int(item.get("postageFlag")),
                point_rate=_optional_int(item.get("pointRate")),
                start_time=_optional_str(item.get("startTime")),
                end_time=_optional_str(item.get("endTime")),
                shop_name=_optional_str(item.get("shopName")),
                shop_code=_optional_str(item.get("shopCode")),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise RakutenApiResponseError("Rakuten item response is malformed") from exc


class RakutenApiClient:
    def __init__(
        self,
        application_id: Optional[str],
        access_key: Optional[str] = None,
        affiliate_id: Optional[str] = None,
        *,
        endpoint: str = ICHIBA_ITEM_SEARCH_URL,
        timeout: float = 10.0,
        force_ipv4: bool = False,
        transport: Optional[Transport] = None,
    ) -> None:
        self.application_id = application_id
        self.access_key = access_key
        self.affiliate_id = affiliate_id
        self.endpoint = endpoint
        self.timeout = timeout
        self.force_ipv4 = force_ipv4
        self.transport = transport or _urlopen_transport

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        transport: Optional[Transport] = None,
    ) -> "RakutenApiClient":
        return cls(
            application_id=settings.rakuten_application_id,
            access_key=settings.rakuten_access_key,
            affiliate_id=settings.rakuten_affiliate_id,
            timeout=settings.api_timeout_seconds,
            force_ipv4=settings.api_force_ipv4,
            transport=transport,
        )

    def fetch_item_by_code(self, item_code: str) -> RakutenItem:
        if not self.application_id:
            raise RakutenApiCredentialsError("RAKUTEN_APPLICATION_ID is not set")
        if not self.access_key:
            raise RakutenApiCredentialsError("RAKUTEN_ACCESS_KEY is not set")

        url = self._build_url(item_code)
        logger.debug("Fetching Rakuten item: item_code=%s", item_code)

        try:
            if self.force_ipv4:
                with _force_ipv4_dns():
                    raw_body = self.transport(url, self.timeout)
            else:
                raw_body = self.transport(url, self.timeout)
        except HTTPError as exc:
            message = _read_http_error_message(exc)
            if exc.code in {401, 403, 429}:
                logger.warning(
                    "Rakuten API authentication/rate error: status=%s item_code=%s",
                    exc.code,
                    item_code,
                )
                raise RakutenApiAuthError(message) from exc
            logger.error(
                "Rakuten API HTTP error: status=%s item_code=%s",
                exc.code,
                item_code,
            )
            raise RakutenApiHttpError(message) from exc
        except URLError as exc:
            logger.error("Rakuten API network error: item_code=%s error=%s", item_code, exc)
            raise RakutenApiHttpError(str(exc.reason)) from exc

        payload = _parse_json(raw_body)
        items = payload.get("items", payload.get("Items"))
        if not isinstance(items, list):
            raise RakutenApiResponseError("Rakuten response does not contain Items")
        if not items:
            logger.info("Rakuten item not found: item_code=%s", item_code)
            raise RakutenItemNotFoundError(f"Rakuten item not found: {item_code}")

        first = items[0]
        if not isinstance(first, dict):
            raise RakutenApiResponseError("Rakuten response item is malformed")

        item_payload = first.get("Item", first.get("item", first))
        if not isinstance(item_payload, dict):
            raise RakutenApiResponseError("Rakuten response item is malformed")

        return RakutenItem.from_api_item(item_payload)

    def _build_url(self, item_code: str) -> str:
        params = {
            "format": "json",
            "formatVersion": "2",
            "applicationId": self.application_id,
            "accessKey": self.access_key,
            "itemCode": item_code,
            "elements": ",".join(DEFAULT_ELEMENTS),
        }
        if self.affiliate_id:
            params["affiliateId"] = self.affiliate_id
        return f"{self.endpoint}?{urlencode(params)}"


def _urlopen_transport(url: str, timeout: float) -> bytes:
    with urlopen(url, timeout=timeout) as response:
        return response.read()


@contextmanager
def _force_ipv4_dns():
    original_getaddrinfo = socket.getaddrinfo

    def getaddrinfo_ipv4(*args, **kwargs):
        return [
            result
            for result in original_getaddrinfo(*args, **kwargs)
            if result[0] == socket.AF_INET
        ]

    socket.getaddrinfo = getaddrinfo_ipv4
    try:
        yield
    finally:
        socket.getaddrinfo = original_getaddrinfo


def _parse_json(raw_body: bytes) -> Dict[str, Any]:
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RakutenApiResponseError("Rakuten response is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise RakutenApiResponseError("Rakuten response JSON must be an object")
    return payload


def _read_http_error_message(exc: HTTPError) -> str:
    try:
        body = exc.read()
    except OSError:
        body = b""
    if body:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return f"Rakuten API HTTP {exc.code}"
        description = payload.get("error_description") or payload.get("message")
        if description:
            return str(description)
    return f"Rakuten API HTTP {exc.code}"


def _optional_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    return int(value)


def _optional_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    return str(value)
