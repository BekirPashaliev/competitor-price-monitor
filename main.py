from __future__ import annotations

import argparse
import os
import sys
from datetime import date

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from config import SETTINGS, TARGETS  # noqa: E402

from competitor_price_monitor.services.monitor import PriceMonitor  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="competitor-price-monitor")
    sub = p.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="Collect prices and write to DB")
    run.add_argument("--export", choices=["none", "csv", "xlsx"], default="csv")
    run.add_argument(
        "--dashboard", choices=["none", "xlsx"], default="xlsx", help="XLSX dashboard with charts"
    )
    run.add_argument("--date", default=None, help="Export date YYYY-MM-DD (default: today)")
    run.add_argument(
        "--extended", action="store_true", help="Add extra columns (raw/error/UA/timings)"
    )
    run.add_argument(
        "--workers", type=int, default=1, help="Parallel workers (requests mode recommended)"
    )
    run.add_argument(
        "--wb-dest", default=None, help="WB region code (dest) override (or set WB_DEST env)"
    )

    # Alerts
    run.add_argument(
        "--alerts", choices=["none", "telegram"], default=None, help="Override alert channel"
    )
    run.add_argument("--alerts-enabled", action="store_true", help="Enable alerts for this run")
    run.add_argument(
        "--drop-percent", type=float, default=None, help="Override global drop percent"
    )
    run.add_argument(
        "--drop-amount", type=float, default=None, help="Override global drop amount (RUB)"
    )

    exp = sub.add_parser("export", help="Export existing DB data for a date")
    exp.add_argument("--export", choices=["csv", "xlsx"], default="csv")
    exp.add_argument("--dashboard", choices=["none", "xlsx"], default="none")
    exp.add_argument("--date", default=None, help="Export date YYYY-MM-DD (default: today)")
    exp.add_argument(
        "--extended", action="store_true", help="Add extra columns (raw/error/UA/timings)"
    )

    stats = sub.add_parser("stats", help="Show quick stats for a date")
    stats.add_argument("--date", default=None, help="YYYY-MM-DD (default: today)")

    return p


def main() -> int:
    args = build_parser().parse_args()

    export_date = date.today()
    if getattr(args, "date", None):
        export_date = date.fromisoformat(args.date)

    if getattr(args, "wb_dest", None):
        SETTINGS.wb_dest = str(args.wb_dest)

    monitor = PriceMonitor(settings=SETTINGS)

    if args.cmd == "run":
        monitor.run(
            targets=TARGETS,
            workers=args.workers,
            alerts_enabled=(args.alerts_enabled or SETTINGS.alerts.enabled),
            alerts_channel=(args.alerts if args.alerts is not None else SETTINGS.alerts.channel),
            drop_percent_override=args.drop_percent,
            drop_amount_override=args.drop_amount,
        )

        if args.export != "none":
            path = monitor.export_report(
                export_date=export_date, fmt=args.export, extended=args.extended
            )
            print(f"OK: report saved: {path}")

        if args.dashboard != "none":
            dash = monitor.export_dashboard(export_date=export_date)
            print(f"OK: dashboard saved: {dash}")

        return 0

    if args.cmd == "export":
        if args.export != "none":
            path = monitor.export_report(
                export_date=export_date, fmt=args.export, extended=args.extended
            )
            print(f"OK: report saved: {path}")
        if args.dashboard != "none":
            dash = monitor.export_dashboard(export_date=export_date)
            print(f"OK: dashboard saved: {dash}")
        return 0

    if args.cmd == "stats":
        rows = monitor.get_day_stats(export_date)
        for line in rows:
            print(line)
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
