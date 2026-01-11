from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd


@dataclass
class Change:
    prev_price: float | None
    curr_price: float | None
    abs_change: float | None
    pct_change: float | None


def compute_change(prev_price: float | None, curr_price: float | None) -> Change:
    if prev_price is None or curr_price is None:
        return Change(prev_price, curr_price, None, None)
    abs_change = curr_price - prev_price
    pct_change = (abs_change / prev_price * 100.0) if prev_price != 0 else None
    return Change(prev_price, curr_price, abs_change, pct_change)


def day_summary(rows: list[dict[str, Any]], export_date: date) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(
            columns=[
                "Date",
                "Shop",
                "Product Name",
                "Latest Price",
                "Min",
                "Max",
                "Observations",
                "Availability Rate",
            ]
        )
    df["ts"] = pd.to_datetime(df["ts"])
    df["is_available"] = df["is_available"].astype(int)

    grp = df.groupby(["shop", "product_name", "url"], as_index=False)
    agg = grp.agg(
        latest_ts=("ts", "max"),
        latest_price=("price", "last"),
        min_price=("price", "min"),
        max_price=("price", "max"),
        observations=("price", "count"),
        availability_rate=("is_available", "mean"),
    )
    agg["Date"] = export_date.isoformat()
    agg.rename(
        columns={
            "shop": "Shop",
            "product_name": "Product Name",
            "url": "Link",
            "latest_price": "Latest Price",
            "min_price": "Min",
            "max_price": "Max",
            "observations": "Observations",
            "availability_rate": "Availability Rate",
        },
        inplace=True,
    )
    agg = agg[
        [
            "Date",
            "Shop",
            "Product Name",
            "Latest Price",
            "Min",
            "Max",
            "Observations",
            "Availability Rate",
            "Link",
        ]
    ]
    return agg


def build_dashboard_frames(
    rows: list[dict[str, Any]], export_date: date
) -> dict[str, pd.DataFrame]:
    df = pd.DataFrame(rows)
    if df.empty:
        return {
            "raw_records": pd.DataFrame(
                columns=["ts", "day", "shop", "product_name", "url", "price", "is_available"]
            ),
            "summary": day_summary([], export_date),
            "latest": pd.DataFrame(columns=["Shop", "Product Name", "Price", "Available", "Link"]),
        }

    df["ts"] = pd.to_datetime(df["ts"])
    df["Available"] = df["is_available"].astype(int)
    df["Shop"] = df["shop"]
    df["Product Name"] = df["product_name"]
    df["Link"] = df["url"]

    raw = df.copy()
    raw = raw[
        [
            "ts",
            "day",
            "Shop",
            "Product Name",
            "price",
            "Available",
            "Link",
            "raw_price_text",
            "parsed_title",
            "fetch_mode",
            "user_agent",
            "fetch_ms",
            "parse_ms",
            "error_stage",
            "error",
        ]
    ]

    # latest per product+shop
    df_sorted = df.sort_values("ts")
    latest = df_sorted.groupby(["Shop", "Product Name", "Link"], as_index=False).tail(1)
    latest = latest[["Shop", "Product Name", "price", "Available", "Link"]].rename(
        columns={"price": "Price"}
    )

    summary = day_summary(rows, export_date)

    return {
        "raw_records": raw,
        "latest": latest,
        "summary": summary,
    }
