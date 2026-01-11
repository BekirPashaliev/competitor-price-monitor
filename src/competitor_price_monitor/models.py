from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class PriceRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    ts: datetime = Field(..., description="Timestamp of scraping")
    day: date = Field(..., description="Report date (YYYY-MM-DD)")

    shop: str = Field(..., min_length=2)
    product_name: str = Field(..., min_length=2)
    url: str = Field(..., min_length=8)

    price: float | None = Field(default=None, description="Normalized price in RUB")
    currency: str = Field(default="RUB")
    is_available: bool = Field(default=False)

    raw_price_text: str | None = None
    parsed_title: str | None = None

    # Observability
    fetch_mode: str | None = None
    user_agent: str | None = None
    fetch_ms: int | None = None
    parse_ms: int | None = None

    # Error handling
    error_stage: str | None = None  # fetch / parse / unknown
    error: str | None = None
