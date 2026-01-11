from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

from competitor_price_monitor.models import PriceRecord
from competitor_price_monitor.utils.block import detect_block_reason
from competitor_price_monitor.utils.price import looks_like_out_of_stock, parse_price_to_float
from competitor_price_monitor.utils.selenium_factory import build_chrome_driver
from competitor_price_monitor.utils.time import backoff_sleep
from competitor_price_monitor.utils.user_agents import UserAgentRotator

log = logging.getLogger(__name__)


@dataclass
class ParserSettings:
    fetch_mode: str
    max_retries: int
    backoff_base_sec: float
    request_timeout_sec: float
    headless: bool
    selenium_page_load_timeout_sec: int
    selenium_wait_after_load_sec: float

    # ниже — только с default (иначе dataclass падает)
    save_html_on_error: bool = True
    html_snapshot_dir: str = "data/html_snapshots"

    # optional chrome profile reuse
    chrome_user_data_dir: str | None = None
    chrome_profile_dir: str | None = None

    wb_dest: str = "-1257786"


class BaseParser:
    shop: str = "base"

    def __init__(self, settings: ParserSettings, ua: UserAgentRotator) -> None:
        self.settings = settings
        self.ua = ua

    # -------- public API --------
    def parse_url(self, *, url: str, product_name: str) -> PriceRecord:
        rec = PriceRecord(
            ts=_now_dt(),
            day=_now_day(),
            shop=self.shop,
            product_name=product_name,
            url=url,
            price=None,
            is_available=False,
            fetch_mode=self.settings.fetch_mode,
        )

        used_ua = ""
        html = ""
        try:
            html, used_ua, fetch_ms = self.get_html(url)
            rec.user_agent = used_ua
            rec.fetch_ms = fetch_ms

            # Detect obvious block/captcha pages early
            reason = detect_block_reason(html)
            if reason:
                rec.error_stage = "fetch"
                rec.error = f"Blocked/invalid page: {reason}"
                if self.settings.save_html_on_error:
                    self._save_html_snapshot(url=url, html=html, suffix=f"blocked_{reason}")

                log.info(
                    "Parsed %s | available=%s price=%s fetch_ms=%s parse_ms=%s error=%s",
                    self.shop,
                    rec.is_available,
                    rec.price,
                    rec.fetch_ms,
                    rec.parse_ms,
                    rec.error,
                )

                return rec

            p0 = time.perf_counter()
            parsed = self.parse_product(html=html, url=url, product_name=product_name)
            rec.parse_ms = int((time.perf_counter() - p0) * 1000)

            rec.price = parsed.price
            rec.currency = parsed.currency
            rec.is_available = parsed.is_available
            rec.raw_price_text = parsed.raw_price_text
            rec.parsed_title = parsed.parsed_title
            rec.error_stage = parsed.error_stage
            rec.error = parsed.error

            # Price can be absent for a legit reason: out of stock.
            # Only mark it as an error if the parser didn't explicitly decide "unavailable"
            # (or if it already provided an error).
            if rec.price is None:
                if rec.is_available is False and not rec.error_stage and not rec.error:
                    # OK: out of stock without a price (common on marketplaces)
                    pass
                else:
                    rec.is_available = False
                    rec.error_stage = rec.error_stage or "parse"
                    rec.error = (
                        rec.error
                        or "Missing price (markup changed / blocked / dynamic content not loaded)"
                    )
                    if self.settings.save_html_on_error:
                        self._save_html_snapshot(url=url, html=html, suffix="missing_price")

            log.info(
                "Parsed %s | available=%s price=%s fetch_ms=%s parse_ms=%s",
                self.shop,
                rec.is_available,
                rec.price,
                rec.fetch_ms,
                rec.parse_ms,
            )
            return rec

        except Exception as e:
            log.exception("Failed parsing %s: %s", url, e)
            rec.error_stage = rec.error_stage or "unknown"
            rec.error = f"{type(e).__name__}: {e}"
            if self.settings.save_html_on_error and html:
                try:
                    self._save_html_snapshot(url=url, html=html, suffix="exception")
                except Exception:
                    log.warning("Failed to save HTML snapshot", exc_info=True)
            return rec

    # -------- fetching with retries --------
    def get_html(self, url: str) -> tuple[str, str, int]:
        last_err: Exception | None = None
        for attempt in range(1, self.settings.max_retries + 1):
            ua = self.ua.pick()
            try:
                t0 = time.perf_counter()
                if self.settings.fetch_mode == "requests":
                    html = self._get_html_requests(url=url, user_agent=ua)
                else:
                    html = self._get_html_selenium(url=url, user_agent=ua)
                fetch_ms = int((time.perf_counter() - t0) * 1000)
                return html, ua, fetch_ms
            except Exception as e:
                last_err = e
                log.warning("Retry %s/%s for %s (%s)", attempt, self.settings.max_retries, url, e)
                backoff_sleep(self.settings.backoff_base_sec, attempt)
        raise last_err or RuntimeError("Unknown error in get_html")

    def _get_html_requests(self, *, url: str, user_agent: str) -> str:
        headers = {
            "User-Agent": user_agent,
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Connection": "close",
        }
        r = requests.get(url, headers=headers, timeout=self.settings.request_timeout_sec)
        r.raise_for_status()
        return r.text

    def ready_css_selectors(self) -> list[str]:
        # Children can override with marketplace-specific markers
        return ["h1"]

    def _get_html_selenium(self, *, url: str, user_agent: str) -> str:
        driver = build_chrome_driver(
            user_agent=user_agent,
            headless=self.settings.headless,
            page_load_timeout_sec=self.settings.selenium_page_load_timeout_sec,
            chrome_user_data_dir=self.settings.chrome_user_data_dir,
            chrome_profile_dir=self.settings.chrome_profile_dir,
        )
        try:
            driver.get(url)

            # Best-effort: дождаться полной загрузки документа
            try:
                from selenium.webdriver.support.ui import WebDriverWait

                WebDriverWait(driver, 15).until(
                    lambda d: d.execute_script("return document.readyState") == "complete"
                )

                # Best-effort: дождаться появления ключевых элементов, чтобы парсер видел цену/заголовок.
                selectors = [s for s in (self.ready_css_selectors() or []) if s]
                if selectors:
                    try:
                        from selenium.webdriver.common.by import By

                        def _any_selector_present(d) -> bool:
                            for sel in selectors:
                                try:
                                    if d.find_elements(By.CSS_SELECTOR, sel):
                                        return True
                                except Exception:
                                    continue
                            return False

                        WebDriverWait(driver, 12).until(_any_selector_present)
                    except Exception:
                        pass

            except Exception:
                pass

            # Дать время на JS-челлендж/редирект (Cloudflare часто 3–10 сек)
            import time

            deadline = time.time() + 25  # можно увеличить до 40 при необходимости
            html = driver.page_source

            while time.time() < deadline:
                reason = detect_block_reason(html)
                if reason is None and len(html) > 20_000:
                    break
                time.sleep(0.6)
                html = driver.page_source

            time.sleep(self.settings.selenium_wait_after_load_sec)

            # Wait for marketplace-specific markers (dynamic pages)
            try:
                from selenium.webdriver.common.by import By
                from selenium.webdriver.support.ui import WebDriverWait

                selectors = list(self.ready_css_selectors() or [])
                if selectors:

                    def _ok(drv):
                        src = drv.page_source
                        if detect_block_reason(src):
                            return True
                        for sel in selectors:
                            try:
                                if drv.find_elements(By.CSS_SELECTOR, sel):
                                    return True
                            except Exception:
                                continue
                        return False

                    WebDriverWait(driver, 10).until(_ok)
            except Exception:
                pass

            return html
        finally:
            try:
                driver.quit()
            except Exception:
                pass

    # -------- parsing --------
    def parse_product(self, *, html: str, url: str, product_name: str) -> PriceRecord:
        raise NotImplementedError

    # -------- extraction helpers --------
    def _extract_from_json_ld(
        self, soup: BeautifulSoup
    ) -> tuple[str | None, str | None, bool | None]:
        scripts = soup.find_all("script", attrs={"type": "application/ld+json"})
        for sc in scripts:
            text = (sc.get_text() or "").strip()
            if not text:
                continue
            try:
                data = json.loads(text)
            except Exception:
                continue

            items: list[dict[str, Any]] = []
            if isinstance(data, dict):
                items = [data]
            elif isinstance(data, list):
                items = [x for x in data if isinstance(x, dict)]

            for item in items:
                t = (item.get("@type") or "").lower()
                if "product" not in t:
                    continue

                title = item.get("name")
                offers = item.get("offers")
                price = None
                avail = None

                if isinstance(offers, dict):
                    price = offers.get("price") or offers.get("lowPrice")
                    availability = offers.get("availability")
                    if isinstance(availability, str):
                        availability = availability.lower()
                        if "instock" in availability:
                            avail = True
                        elif "outofstock" in availability:
                            avail = False

                price_text = str(price) if price is not None else None
                return title, price_text, avail

        return None, None, None

    def _extract_title_from_meta(self, soup: BeautifulSoup) -> str | None:
        for key in [("property", "og:title"), ("name", "og:title"), ("name", "title")]:
            tag = soup.find("meta", attrs={key[0]: key[1]})
            if tag and tag.get("content"):
                t = tag["content"].strip()
                if t:
                    return t
        title_tag = soup.find("title")
        if title_tag:
            t = title_tag.get_text(" ", strip=True)
            if t:
                return t
        return None

    def _generic_parse(self, soup: BeautifulSoup) -> tuple[str | None, str | None, bool | None]:
        title, price_text, avail = self._extract_from_json_ld(soup)
        if title or price_text or avail is not None:
            return title, price_text, avail

        # Title fallback
        title = self._extract_title_from_meta(soup)

        # Price meta tags
        for prop in ["product:price:amount", "og:price:amount", "price"]:
            tag = soup.find("meta", attrs={"property": prop}) or soup.find(
                "meta", attrs={"name": prop}
            )
            if tag and tag.get("content"):
                return title, tag["content"], None

        # itemprop price
        t = soup.find(attrs={"itemprop": "price"})
        if t:
            if t.get("content"):
                return title, t.get("content"), None
            txt = t.get_text(strip=True)
            if txt:
                return title, txt, None

        return title, None, None

    def _build_record(
        self,
        *,
        url: str,
        product_name: str,
        parsed_title: str | None,
        raw_price_text: str | None,
        availability_hint: bool | None,
        full_text_for_stock_check: str,
    ) -> PriceRecord:
        price = parse_price_to_float(raw_price_text or "") if raw_price_text else None

        if availability_hint is True:
            is_available = True
        elif availability_hint is False:
            is_available = False
        else:
            is_available = not looks_like_out_of_stock(full_text_for_stock_check)

        return PriceRecord(
            ts=_now_dt(),
            day=_now_day(),
            shop=self.shop,
            product_name=product_name,
            url=url,
            price=price,
            is_available=is_available,
            raw_price_text=raw_price_text,
            parsed_title=parsed_title,
            error_stage=None,
            error=None,
        )

    def _save_html_snapshot(self, *, url: str, html: str, suffix: str) -> None:
        Path(self.settings.html_snapshot_dir).mkdir(parents=True, exist_ok=True)
        safe = "".join(ch if ch.isalnum() else "_" for ch in url)[:120]
        ext = "json" if html.lstrip().startswith(("{", "[")) else "html"
        name = f"{self.shop}_{safe}_{suffix}_{int(time.time())}.{ext}"
        path = Path(self.settings.html_snapshot_dir) / name
        path.write_text(html, encoding="utf-8")


def _now_dt():
    from datetime import datetime

    return datetime.now()


def _now_day():
    from datetime import date

    return date.today()
