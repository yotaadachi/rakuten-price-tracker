from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import unquote, urlparse


class RakutenUrlError(ValueError):
    """Raised when a URL is not a supported Rakuten Ichiba item URL."""


@dataclass(frozen=True)
class ParsedRakutenUrl:
    shop_code: str
    item_path: str
    item_code: str
    normalized_url: str


def parse_rakuten_item_url(url: str) -> ParsedRakutenUrl:
    parsed = urlparse(url.strip())

    if parsed.scheme not in {"http", "https"}:
        raise RakutenUrlError("楽天商品URLは http または https で指定してください。")

    if parsed.netloc.lower() != "item.rakuten.co.jp":
        raise RakutenUrlError(
            "楽天商品URLは item.rakuten.co.jp の商品ページを指定してください。"
        )

    path_parts = [unquote(part).strip() for part in parsed.path.split("/") if part]
    if len(path_parts) < 2:
        raise RakutenUrlError(
            "楽天商品URLからショップコードと商品パスを取得できませんでした。"
        )

    shop_code = _normalize_code_part(path_parts[0], "ショップコード")
    item_path = "/".join(
        _normalize_code_part(part, "商品パス") for part in path_parts[1:]
    )
    item_code = normalize_item_code(shop_code, item_path)
    normalized_url = f"https://item.rakuten.co.jp/{shop_code}/{item_path}/"

    return ParsedRakutenUrl(
        shop_code=shop_code,
        item_path=item_path,
        item_code=item_code,
        normalized_url=normalized_url,
    )


def normalize_item_code(shop_code: str, item_path: str) -> str:
    shop = _normalize_code_part(shop_code, "ショップコード")
    item = "/".join(
        _normalize_code_part(part, "商品パス")
        for part in item_path.strip("/").split("/")
        if part
    )
    if not item:
        raise RakutenUrlError("商品パスが空です。")
    return f"{shop}:{item}"


def _normalize_code_part(value: str, label: str) -> str:
    normalized = value.strip().lower()
    if not normalized:
        raise RakutenUrlError(f"{label}が空です。")
    if any(char.isspace() for char in normalized):
        raise RakutenUrlError(f"{label}に空白は使用できません。")
    return normalized
