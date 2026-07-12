from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass(frozen=True)
class WatchItem:
    id: int
    item_code: str
    item_url: str
    display_name: str
    target_price: int
    enabled: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class PriceSnapshot:
    id: int
    watch_item_id: int
    item_price: int
    availability: Optional[int]
    postage_flag: Optional[int]
    point_rate: Optional[int]
    raw_item_name: Optional[str]
    captured_at: datetime


@dataclass(frozen=True)
class Notification:
    id: int
    watch_item_id: int
    reason: str
    target_price: int
    current_price: int
    channel: str
    sent_at: datetime
    status: str
    error_message: Optional[str]
