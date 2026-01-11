from __future__ import annotations

import json
import re
import time
from typing import Any

import requests
from bs4 import BeautifulSoup

from competitor_price_monitor.parsers.base import BaseParser


class WildberriesParser(BaseParser):
    shop = "wildberries"

    def get_html(self, url: str) -> tuple[str, str, int]:
        """WB product pages часто отдают цену только через XHR.
        Для стабильности берём данные из card.wb.ru JSON (не требует cookies).
        """
        nm_id = self._extract_nm_id(url)
        if not nm_id:
            # fallback to normal HTML fetch if URL pattern is unknown
            return super().get_html(url)

        api_url = "https://card.wb.ru/cards/v4/detail"
        params = {
            "appType": "1",
            "curr": "rub",
            "nm": str(nm_id),
            "dest": getattr(self.settings, "wb_dest", "123586302"),
            "locale": "ru",
        }

        last_err: Exception | None = None
        for attempt in range(1, self.settings.max_retries + 1):
            ua = self.ua.pick()
            try:
                t0 = time.perf_counter()
                r = requests.get(
                    api_url,
                    params=params,
                    headers={
                        "User-Agent": ua,
                        "Accept": "application/json,text/plain,*/*",
                        "Referer": "https://www.wildberries.ru/",
                    },
                    timeout=self.settings.request_timeout_sec,
                )

                # v4/detail returns 404 if nm is invalid/removed — treat as "not available" (no retries)
                if r.status_code == 404:
                    fetch_ms = int((time.perf_counter() - t0) * 1000)
                    return '{"products":[]}', ua, fetch_ms

                r.raise_for_status()
                fetch_ms = int((time.perf_counter() - t0) * 1000)
                return r.text, ua, fetch_ms
            except Exception as e:
                last_err = e
                # backoff
                from competitor_price_monitor.utils.time import backoff_sleep

                backoff_sleep(self.settings.backoff_base_sec, attempt)

        raise last_err or RuntimeError("WB fetch failed")

    @staticmethod
    def _extract_nm_id(url: str) -> int | None:
        m = re.search(r"/catalog/(\d+)/detail(?:\.aspx)?", url)
        if not m:
            return None
        try:
            return int(m.group(1))
        except Exception:
            return None

    def ready_css_selectors(self) -> list[str]:
        return ["h1", "span.price-block__final-price", "ins.price-block__final-price", "title"]

    def parse_product(self, *, html: str, url: str, product_name: str):
        # If get_html() returned WB card JSON, parse it directly.
        if html.lstrip().startswith("{"):
            try:
                payload: dict[str, Any] = json.loads(html)

                # v4/detail: {"products":[...]}
                # old formats sometimes: {"data":{"products":[...]}}
                products = (
                    payload.get("products") or (payload.get("data") or {}).get("products") or []
                )
                if not products:
                    rec = self._build_record(
                        url=url,
                        product_name=product_name,
                        parsed_title=None,
                        raw_price_text=None,
                        availability_hint=False,
                        full_text_for_stock_check=product_name,
                    )
                    rec.error_stage = "fetch"
                    rec.error = "WB card API: product not found / empty products"
                    return rec

                p0 = products[0] if isinstance(products[0], dict) else {}
                title = p0.get("name") or None

                # ---- price ----
                price_text: str | None = None

                # old-ish keys (kopecks*100)
                price_u = p0.get("salePriceU") or p0.get("priceU")
                if isinstance(price_u, int | float) and price_u and price_u > 0:
                    price_text = str(int(price_u) // 100)

                # v4/detail: sizes[].price.{product|basic} (also looks like kopecks*100)
                if not price_text:
                    price_kop: int | None = None
                    for sz in p0.get("sizes") or []:
                        if not isinstance(sz, dict):
                            continue
                        pr = sz.get("price")
                        if isinstance(pr, dict):
                            for key in ("product", "basic"):
                                v = pr.get(key)
                                if isinstance(v, int | float) and v and v > 0:
                                    price_kop = int(v)
                                    break
                        if price_kop:
                            break
                    if price_kop:
                        price_text = str(price_kop // 100)

                # ---- availability ----
                total_qty_val = p0.get("totalQuantity")
                total_qty: int = int(total_qty_val) if isinstance(total_qty_val, int | float) else 0

                if total_qty <= 0:
                    # fallback: sum stocks qty
                    total_qty = 0
                    for sz in p0.get("sizes") or []:
                        if not isinstance(sz, dict):
                            continue
                        for st in sz.get("stocks") or []:
                            if not isinstance(st, dict):
                                continue
                            q = st.get("qty") or 0
                            if isinstance(q, int | float):
                                total_qty += int(q)

                rec = self._build_record(
                    url=url,
                    product_name=product_name,
                    parsed_title=title,
                    raw_price_text=price_text,
                    availability_hint=(total_qty > 0),
                    full_text_for_stock_check=title or product_name,
                )

                # If product is in stock but price isn't found -> treat as parse error.
                # If it's out of stock, price may legitimately be absent.
                if rec.price is None and rec.is_available:
                    if rec.is_available:
                        rec.error_stage = "parse"
                        rec.error = (
                            "WB JSON parsed but price not found (format changed / API changed)"
                        )
                    else:
                        rec.error = (
                            rec.error
                            or f"Out of stock for dest={self.settings.wb_dest} (WB API totalQuantity=0)"
                        )
                return rec

            except Exception:
                # fallback to HTML parsing below (best effort)
                pass

        soup = BeautifulSoup(html, "lxml")

        title, price_text, avail = self._generic_parse(soup)

        if not title:
            h1 = soup.find("h1")
            if h1:
                title = h1.get_text(" ", strip=True) or None

        if not price_text:
            price_text = self._extract_price_from_embedded_state(html)

        if not price_text:
            for sel in [
                "span.price-block__final-price",
                "ins.price-block__final-price",
                "span[class*='final-price']",
                "span[class*='price']",
                "div[class*='price']",
            ]:
                el = soup.select_one(sel)
                if el:
                    txt = el.get_text(" ", strip=True)
                    if txt and any(ch.isdigit() for ch in txt):
                        price_text = txt
                        break

        full_text = soup.get_text(" ", strip=True)
        return self._build_record(
            url=url,
            product_name=product_name,
            parsed_title=title,
            raw_price_text=price_text,
            availability_hint=avail,
            full_text_for_stock_check=full_text,
        )

    def _extract_price_from_embedded_state(self, html: str) -> str | None:
        # WB часто хранит цену в "salePriceU"/"priceU" (в копейках * 100)
        for key in ["salePriceU", "priceU"]:
            m = re.search(rf'"{key}"\s*:\s*(\d{{4,10}})', html)
            if m:
                val = int(m.group(1))
                rub = val / 100.0
                # sanity range
                if 100 <= rub <= 5_000_000:
                    # return as "12345.0"
                    return str(int(rub)) if rub.is_integer() else str(rub)
        return None
