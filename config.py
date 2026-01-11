from __future__ import annotations

import os
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


class AlertSettings(BaseModel):
    # Alerts are optional. For Telegram set env vars:
    #   TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID
    enabled: bool = False
    channel: Literal["telegram", "none"] = "none"

    # Trigger conditions
    drop_percent: float = 7.0  # e.g. 7% drop vs previous record
    drop_amount_rub: float = 3000.0  # e.g. 3000 RUB drop vs previous record
    availability_change: bool = True


class Target(BaseModel):
    shop: Literal["ozon", "wildberries"] = Field(..., description="Marketplace code")
    product_name: str = Field(..., min_length=2)
    url: HttpUrl

    # Per-target overrides (optional)
    drop_percent: float | None = None
    drop_amount_rub: float | None = None


class Settings(BaseModel):
    # Fetch mode:
    # - "selenium" for dynamic pages (often required for Ozon/WB)
    # - "requests" for simple/static pages (faster)
    fetch_mode: Literal["selenium", "requests"] = "selenium"

    # Reliability
    max_retries: int = 3
    backoff_base_sec: float = 1.2
    request_timeout_sec: float = 20.0

    # Selenium
    headless: bool = True
    selenium_page_load_timeout_sec: int = 35
    selenium_wait_after_load_sec: float = 1.2

    # Optional: reuse your real Chrome profile to reduce captcha frequency on some sites.
    # Windows example:
    # CHROME_USER_DATA_DIR=C:\Users\<you>\AppData\Local\Google\Chrome\User Data
    # CHROME_PROFILE_DIR=Default
    chrome_user_data_dir: str | None = Field(
        default_factory=lambda: os.getenv("CHROME_USER_DATA_DIR")
    )
    chrome_profile_dir: str | None = Field(default_factory=lambda: os.getenv("CHROME_PROFILE_DIR"))

    # Ethical / stability delays
    min_delay_sec: float = 0.8
    max_delay_sec: float = 2.2

    # DB
    sqlite_path: str = "data/price_monitor.sqlite3"

    # Export
    export_dir: str = "data"

    # Debug
    save_html_on_error: bool = True
    html_snapshot_dir: str = "data/html_snapshots"

    # Logging
    log_dir: str = "data/logs"
    log_level: str = "INFO"

    # Alerts
    alerts: AlertSettings = AlertSettings()

    # Telegram creds via env
    telegram_bot_token: str = Field(default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", ""))
    telegram_chat_id: str = Field(default_factory=lambda: os.getenv("TELEGRAM_CHAT_ID", ""))

    # Wildberries region code ("dest" query param for card.wb.ru)
    wb_dest: str = Field(default_factory=lambda: os.getenv("WB_DEST", "123586302"))


SETTINGS = Settings()

# ✅ Fill your real product URLs here
# TARGETS: list[Target] = [
#     Target(
#         shop="ozon",
#         product_name="iPhone 15 128GB",
#         url="https://www.ozon.ru/product/XXXXXXXX/",
#         drop_percent=6.0,
#     ),
#     Target(
#         shop="wildberries",
#         product_name="iPhone 15 128GB",
#         url="https://www.wildberries.ru/catalog/XXXXXXXX/detail.aspx",
#     ),
# ]

TARGETS = [
    # AirPods Pro 2
    Target(
        shop="ozon",
        product_name="Apple AirPods Pro 2 (USB-C)",
        url="https://www.ozon.ru/product/apple-airpods-pro-2-usb-c-naushniki-belye-1313843277/",
    ),
    Target(
        shop="wildberries",
        product_name="Apple AirPods Pro 2 (USB-C)",
        url="https://www.wildberries.ru/catalog/103324608/detail.aspx",
    ),
    # Xiaomi Smart Band 8
    Target(
        shop="ozon",
        product_name="Xiaomi Smart Band 8 (Global)",
        url="https://www.ozon.ru/product/fitnes-braslet-xiaomi-smart-band-8-graphite-black-bhr7165gl-globalnaya-versiya-1187852637/",
    ),
    Target(
        shop="wildberries",
        product_name="Xiaomi Smart Band 8 (Global)",
        url="https://www.wildberries.ru/catalog/178929323/detail.aspx",
    ),
    # JBL Charge 5
    Target(
        shop="ozon",
        product_name="JBL Charge 5",
        url="https://www.ozon.ru/product/besprovodnaya-kolonka-portativnaya-kolonka-jbl-charge-5-jblcharge5grn-zelenyy-1007887397/",
    ),
    Target(
        shop="wildberries",
        product_name="JBL Charge 5",
        url="https://www.wildberries.ru/catalog/174787386/detail.aspx",
    ),
    # Logitech MX Master 3S
    Target(
        shop="ozon",
        product_name="Logitech MX Master 3S",
        url="https://www.ozon.ru/product/logitech-mysh-besprovodnaya-logitech-mx-master-3s-chernyy-1057360916/",
    ),
    Target(
        shop="wildberries",
        product_name="Logitech MX Master 3S",
        url="https://www.wildberries.ru/catalog/497764599/detail.aspx",
    ),
]
