from __future__ import annotations

import logging
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

import pandas as pd

from competitor_price_monitor.alerts.telegram import send_telegram_message
from competitor_price_monitor.analytics.stats import build_dashboard_frames, compute_change
from competitor_price_monitor.database.sqlite import SQLiteRepo
from competitor_price_monitor.parsers.base import ParserSettings
from competitor_price_monitor.parsers.ozon import OzonParser
from competitor_price_monitor.parsers.wildberries import WildberriesParser
from competitor_price_monitor.utils.time import polite_delay
from competitor_price_monitor.utils.user_agents import UserAgentRotator

log = logging.getLogger(__name__)


@dataclass
class SettingsView:
    fetch_mode: str
    max_retries: int
    backoff_base_sec: float
    request_timeout_sec: float
    headless: bool
    selenium_page_load_timeout_sec: int
    selenium_wait_after_load_sec: float
    min_delay_sec: float
    max_delay_sec: float
    wb_dest: str
    sqlite_path: str
    export_dir: str
    save_html_on_error: bool
    html_snapshot_dir: str
    log_dir: str
    log_level: str
    telegram_bot_token: str
    telegram_chat_id: str
    chrome_user_data_dir: str | None = None
    chrome_profile_dir: str | None = None


class PriceMonitor:
    def __init__(self, settings) -> None:
        self.settings = SettingsView(
            fetch_mode=settings.fetch_mode,
            max_retries=settings.max_retries,
            backoff_base_sec=settings.backoff_base_sec,
            request_timeout_sec=settings.request_timeout_sec,
            headless=settings.headless,
            selenium_page_load_timeout_sec=settings.selenium_page_load_timeout_sec,
            selenium_wait_after_load_sec=settings.selenium_wait_after_load_sec,
            min_delay_sec=settings.min_delay_sec,
            max_delay_sec=settings.max_delay_sec,
            wb_dest=getattr(settings, "wb_dest", "123586302"),
            sqlite_path=settings.sqlite_path,
            export_dir=settings.export_dir,
            save_html_on_error=settings.save_html_on_error,
            html_snapshot_dir=settings.html_snapshot_dir,
            log_dir=settings.log_dir,
            log_level=settings.log_level,
            telegram_bot_token=settings.telegram_bot_token,
            telegram_chat_id=settings.telegram_chat_id,
            chrome_user_data_dir=getattr(settings, "chrome_user_data_dir", None),
            chrome_profile_dir=getattr(settings, "chrome_profile_dir", None),
        )

        self.repo = SQLiteRepo(self.settings.sqlite_path)
        self.ua = UserAgentRotator()

        ps = ParserSettings(
            fetch_mode=self.settings.fetch_mode,
            max_retries=self.settings.max_retries,
            backoff_base_sec=self.settings.backoff_base_sec,
            request_timeout_sec=self.settings.request_timeout_sec,
            headless=self.settings.headless,
            selenium_page_load_timeout_sec=self.settings.selenium_page_load_timeout_sec,
            selenium_wait_after_load_sec=self.settings.selenium_wait_after_load_sec,
            chrome_user_data_dir=self.settings.chrome_user_data_dir,
            chrome_profile_dir=self.settings.chrome_profile_dir,
            save_html_on_error=self.settings.save_html_on_error,
            html_snapshot_dir=self.settings.html_snapshot_dir,
            wb_dest=settings.wb_dest,
        )

        self.parsers = {
            "ozon": OzonParser(settings=ps, ua=self.ua),
            "wildberries": WildberriesParser(settings=ps, ua=self.ua),
        }

        self._setup_logging()

    def _setup_logging(self) -> None:
        Path(self.settings.log_dir).mkdir(parents=True, exist_ok=True)
        level = getattr(logging, (self.settings.log_level or "INFO").upper(), logging.INFO)

        root = logging.getLogger()
        if root.handlers:
            return

        fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")

        # Console
        sh = logging.StreamHandler()
        sh.setLevel(level)
        sh.setFormatter(fmt)

        # File (rotating-ish via size)
        from logging.handlers import RotatingFileHandler

        fh = RotatingFileHandler(
            filename=str(Path(self.settings.log_dir) / "app.log"),
            maxBytes=2_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        fh.setLevel(level)
        fh.setFormatter(fmt)

        root.setLevel(level)
        root.addHandler(sh)
        root.addHandler(fh)

    def run(
        self,
        *,
        targets: Iterable,
        workers: int = 1,
        alerts_enabled: bool = False,
        alerts_channel: Literal["none", "telegram"] = "none",
        drop_percent_override: float | None = None,
        drop_amount_override: float | None = None,
    ) -> None:
        # Selenium + multiple workers is heavy; allow but warn
        if self.settings.fetch_mode == "selenium" and workers > 1:
            log.warning(
                "workers>1 with selenium may be heavy. Consider workers=1 or fetch_mode=requests."
            )

        def job(t):
            parser = self.parsers.get(t.shop)
            if not parser:
                raise RuntimeError(f"No parser for shop={t.shop}")
            polite_delay(self.settings.min_delay_sec, self.settings.max_delay_sec)
            rec = parser.parse_url(url=str(t.url), product_name=t.product_name)
            self.repo.insert(rec)
            return t, rec

        results = []
        if workers <= 1:
            for t in targets:
                try:
                    results.append(job(t))
                except Exception:
                    log.exception("Job failed for %s", t)
        else:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(job, t) for t in targets]
                for f in as_completed(futs):
                    try:
                        results.append(f.result())
                    except Exception:
                        log.exception("Job failed")

        if alerts_enabled and alerts_channel != "none":
            self._run_alerts(
                results,
                channel=alerts_channel,
                drop_percent_override=drop_percent_override,
                drop_amount_override=drop_amount_override,
            )

    def _run_alerts(
        self,
        results,
        *,
        channel: str,
        drop_percent_override: float | None,
        drop_amount_override: float | None,
    ) -> None:
        messages = []
        for t, rec in results:
            if rec.error or rec.price is None:
                continue

            latest = self.repo.fetch_latest_by_url(rec.url)
            if not latest:
                continue
            prev = self.repo.fetch_prev_by_url(rec.url, latest["ts"])
            if not prev:
                continue

            prev_price = prev.get("price")
            curr_price = latest.get("price")
            ch = compute_change(prev_price, curr_price)

            # thresholds (target overrides first, then overrides, then defaults)
            drop_percent = (
                t.drop_percent
                if getattr(t, "drop_percent", None) is not None
                else drop_percent_override
            )
            drop_amount = (
                t.drop_amount_rub
                if getattr(t, "drop_amount_rub", None) is not None
                else drop_amount_override
            )

            # fallback defaults if still None
            if drop_percent is None:
                drop_percent = 7.0
            if drop_amount is None:
                drop_amount = 3000.0

            # Availability change
            prev_av = bool(prev.get("is_available", 0))
            curr_av = bool(latest.get("is_available", 0))
            if prev_av != curr_av:
                messages.append(
                    f"📦 Availability changed: {t.shop} | {t.product_name}\n"
                    f"was: {'IN STOCK' if prev_av else 'OUT'} -> now: {'IN STOCK' if curr_av else 'OUT'}\n{t.url}"
                )

            # Price drop detection
            if ch.abs_change is not None and ch.pct_change is not None:
                if ch.abs_change < 0 and (
                    abs(ch.pct_change) >= drop_percent or abs(ch.abs_change) >= drop_amount
                ):
                    messages.append(
                        f"💸 Price drop: {t.shop} | {t.product_name}\n"
                        f"{prev_price:.0f} -> {curr_price:.0f} RUB "
                        f"({ch.abs_change:.0f} / {ch.pct_change:.2f}%)\n{t.url}"
                    )

        if not messages:
            log.info("No alerts triggered")
            return

        text = "\n\n".join(messages)[:3800]
        if channel == "telegram":
            send_telegram_message(
                token=self.settings.telegram_bot_token,
                chat_id=self.settings.telegram_chat_id,
                text=text,
            )

    def export_report(
        self,
        *,
        export_date: date,
        fmt: Literal["csv", "xlsx"],
        extended: bool = False,
    ) -> str:
        rows = self.repo.fetch_day(export_date)
        df = pd.DataFrame(rows)

        if df.empty:
            base_cols = ["Date", "Shop", "Product Name", "Price", "Link"]
            out = pd.DataFrame(columns=base_cols)
        else:
            df["Date"] = df["day"]
            df["Shop"] = df["shop"]
            df["Product Name"] = df["product_name"]
            df["Price"] = df["price"]
            df["Link"] = df["url"]

            # By default report should have 1 latest row per (Shop, Link) for the day
            if not extended:
                df = df.sort_values("ts").groupby(["shop", "url"], as_index=False).tail(1)

            cols = ["Date", "Shop", "Product Name", "Price", "Link"]
            if extended:
                df["Available"] = df["is_available"].astype(int)
                df["RawPrice"] = df["raw_price_text"]
                df["ParsedTitle"] = df["parsed_title"]
                df["FetchMode"] = df["fetch_mode"]
                df["UserAgent"] = df["user_agent"]
                df["FetchMS"] = df["fetch_ms"]
                df["ParseMS"] = df["parse_ms"]
                df["ErrorStage"] = df["error_stage"]
                df["Error"] = df["error"]
                cols += [
                    "Available",
                    "RawPrice",
                    "ParsedTitle",
                    "FetchMode",
                    "UserAgent",
                    "FetchMS",
                    "ParseMS",
                    "ErrorStage",
                    "Error",
                ]

            out = df[cols].copy()

        Path(self.settings.export_dir).mkdir(parents=True, exist_ok=True)
        filename = f"report_{export_date.isoformat()}.{fmt}"
        path = str(Path(self.settings.export_dir) / filename)

        if fmt == "csv":
            out.to_csv(path, index=False, encoding="utf-8-sig")
        else:
            out.to_excel(path, index=False)

        return path

    def export_dashboard(self, *, export_date: date) -> str:
        rows = self.repo.fetch_day(export_date)
        frames = build_dashboard_frames(rows, export_date)

        Path(self.settings.export_dir).mkdir(parents=True, exist_ok=True)
        filename = f"dashboard_{export_date.isoformat()}.xlsx"
        path = str(Path(self.settings.export_dir) / filename)

        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            for name, df in frames.items():
                df.to_excel(writer, sheet_name=name[:31], index=False)

        # Add charts with openpyxl (simple line charts per product from raw_records)
        try:
            from openpyxl import load_workbook
            from openpyxl.chart import LineChart, Reference

            wb = load_workbook(path)
            if "raw_records" in wb.sheetnames:
                ws = wb["raw_records"]
                # find columns by header
                headers = {ws.cell(row=1, column=c).value: c for c in range(1, ws.max_column + 1)}
                ts_col = headers.get("ts")
                price_col = headers.get("price") or headers.get("Price")
                prod_col = headers.get("Product Name")
                shop_col = headers.get("Shop")

                if ts_col and price_col and prod_col and shop_col and ws.max_row > 2:
                    # Make a chart for first N distinct products
                    import collections

                    key_rows = collections.OrderedDict()
                    for r in range(2, ws.max_row + 1):
                        key = f"{ws.cell(r, shop_col).value} | {ws.cell(r, prod_col).value}"
                        key_rows.setdefault(key, []).append(r)

                    # Create a chart sheet
                    if "charts" not in wb.sheetnames:
                        cs = wb.create_sheet("charts")
                    else:
                        cs = wb["charts"]
                    cs.cell(1, 1).value = "Price history charts (per product)"

                    row_cursor = 3
                    charts_made = 0
                    for key, rows_list in list(key_rows.items())[:6]:
                        # write a small table for this product: ts, price
                        cs.cell(row_cursor, 1).value = key
                        cs.cell(row_cursor + 1, 1).value = "ts"
                        cs.cell(row_cursor + 1, 2).value = "price"
                        for i, r in enumerate(rows_list[:80], start=0):
                            cs.cell(row_cursor + 2 + i, 1).value = ws.cell(r, ts_col).value
                            cs.cell(row_cursor + 2 + i, 2).value = ws.cell(r, price_col).value

                        min_row = row_cursor + 1
                        max_row = row_cursor + 2 + min(len(rows_list), 80) - 1
                        data = Reference(cs, min_col=2, min_row=min_row, max_row=max_row)
                        cats = Reference(cs, min_col=1, min_row=min_row + 1, max_row=max_row)
                        chart = LineChart()
                        chart.title = key
                        chart.y_axis.title = "RUB"
                        chart.x_axis.title = "time"
                        chart.add_data(data, titles_from_data=True)
                        chart.set_categories(cats)
                        chart.height = 9
                        chart.width = 22

                        cs.add_chart(chart, f"D{row_cursor}")
                        row_cursor += 18
                        charts_made += 1

                    if charts_made == 0:
                        pass

            wb.save(path)
        except Exception:
            log.warning("Dashboard charts build failed", exc_info=True)

        return path

    def get_day_stats(self, export_date: date) -> list[str]:
        rows = self.repo.fetch_day(export_date)
        if not rows:
            return [f"{export_date.isoformat()}: no data"]

        df = pd.DataFrame(rows)
        total = len(df)
        ok = df["error"].isna().sum() if "error" in df.columns else total
        avail = df["is_available"].astype(int).mean() if "is_available" in df.columns else 0.0
        priced = df["price"].notna().sum() if "price" in df.columns else 0

        return [
            f"{export_date.isoformat()} | rows={total} ok={ok} priced={priced} availability_rate={avail:.2f}",
            f"shops: {', '.join(sorted(set(df['shop'].astype(str))))}",
        ]
