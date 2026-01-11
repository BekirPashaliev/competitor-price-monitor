from __future__ import annotations

import json
import re
from typing import Any

from bs4 import BeautifulSoup

from competitor_price_monitor.parsers.base import BaseParser


class OzonParser(BaseParser):
    shop = "ozon"

    def ready_css_selectors(self) -> list[str]:
        # best-effort markers that usually appear on product pages
        return ["h1", "[data-widget*='webPrice']", "[data-widget*='price']", "title"]

    def parse_product(self, *, html: str, url: str, product_name: str):
        soup = BeautifulSoup(html, "lxml")

        title, price_text, avail = self._generic_parse(soup)

        if not title:
            h1 = soup.find("h1")
            if h1:
                title = h1.get_text(" ", strip=True) or None

        if not price_text:
            price_text = self._extract_price_from_widget_states(soup)
        if not price_text:
            price_text = self._extract_price_from_next_data(soup) or self._extract_price_by_regex(
                html
            )

        if not price_text:
            # try visible text blocks
            candidates = []
            for sel in [
                "[data-widget*='webPrice']",
                "[data-widget*='price']",
                "span[class*='price']",
                "div[class*='price']",
            ]:
                candidates.extend(soup.select(sel))
            for c in candidates:
                txt = c.get_text(" ", strip=True)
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

    def _extract_price_from_widget_states(self, soup: BeautifulSoup) -> str | None:
        """Try to read price from Ozon internal JSON widgets (data-state).

        This is often more stable than scraping visible HTML price blocks.
        """
        from html import unescape

        for el in soup.select("[data-widget][data-state]"):
            state = el.get("data-state")
            if not state:
                continue
            try:
                obj = json.loads(unescape(state))
            except Exception:
                continue

            picked = self._pick_best_price_from_obj(obj)
            if picked is not None:
                return str(int(picked)) if float(picked).is_integer() else str(picked)

        return None

    @staticmethod
    def _pick_best_price_from_obj(obj: Any) -> float | None:
        """Walk arbitrary JSON-like objects and pick the most plausible RUB price."""
        candidates: list[float] = []

        def norm(v: Any) -> float | None:
            if isinstance(v, int | float):
                fv = float(v)
                if 100 <= fv <= 5_000_000:
                    return fv
                # Sometimes values are in "kopeks" (x100)
                if fv > 5_000_000 and fv <= 500_000_000 and fv % 100 == 0:
                    rub = fv / 100.0
                    if 100 <= rub <= 5_000_000:
                        return rub
            if isinstance(v, str):
                m = re.search(r"(\d{3,})(?:[.,](\d{1,2}))?", v.replace(" ", ""))
                if m:
                    try:
                        fv = float(m.group(0).replace(",", "."))
                        if 100 <= fv <= 5_000_000:
                            return fv
                    except Exception:
                        return None
            return None

        def walk(x: Any) -> None:
            if isinstance(x, dict):
                for k, v in x.items():
                    kl = str(k).lower()
                    if any(
                        w in kl
                        for w in [
                            "price",
                            "amount",
                            "value",
                            "final",
                            "current",
                            "sale",
                            "discount",
                        ]
                    ):
                        nv = norm(v)
                        if nv is not None:
                            candidates.append(nv)
                    walk(v)
            elif isinstance(x, list):
                for it in x:
                    walk(it)

        walk(obj)
        if not candidates:
            return None
        return min(candidates)

    def _extract_price_from_next_data(self, soup: BeautifulSoup) -> str | None:
        script = soup.find("script", id="__NEXT_DATA__")
        if not script:
            return None
        text = (script.get_text() or "").strip()
        if not text:
            return None
        try:
            data = json.loads(text)
        except Exception:
            return None

        picked = self._pick_best_price_from_obj(data)
        if picked is None:
            return None
        return str(int(picked)) if float(picked).is_integer() else str(picked)

    def _extract_price_by_regex(self, html: str) -> str | None:
        # fallback for embedded JSON
        patterns = [
            r'"finalPrice"\s*:\s*"?(\d{3,7}(?:\.\d{1,2})?)"?',
            r'"salePrice"\s*:\s*"?(\d{3,7}(?:\.\d{1,2})?)"?',
            r'"currentPrice"\s*:\s*"?(\d{3,7}(?:\.\d{1,2})?)"?',
        ]
        for pat in patterns:
            m = re.search(pat, html)
            if m:
                return m.group(1)
        return None
