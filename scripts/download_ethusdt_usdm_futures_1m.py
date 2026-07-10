#!/usr/bin/env python3
"""
Download ETHUSDT Binance USD-M Futures 1m klines into a canonical gzip CSV.

Design goals:
- ETHUSDT only by default; no accidental extra ticker.
- Split by UTC calendar year, cache each year to disk.
- Parallelize independent yearly downloads, but paginate sequentially inside each year.
- Resume safely from existing final CSV by reading the last datetime and appending only newer rows.
- Keep Binance futures volume as float64. Do NOT cast volume to int64.
- Produce validation and manifest JSON files for audit.

Canonical output schema:
    datetime,open,high,low,close,volume

"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import os
import random
import re
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

import aiohttp
import pandas as pd

BINANCE_USDM_FUTURES_KLINES_URL = "https://fapi.binance.com/fapi/v1/klines"
DATASET_ID = "usdm_futures"
INTERVAL_MS = 60_000
KLINE_LIMIT = 1000
RAW_COLUMNS = [
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_asset_volume",
    "number_of_trades",
    "taker_buy_base_asset_volume",
    "taker_buy_quote_asset_volume",
    "ignore",
]
CANONICAL_COLUMNS = ["open", "high", "low", "close", "volume"]
DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class YearRange:
    year: int
    start: pd.Timestamp       # UTC, inclusive
    end_exclusive: pd.Timestamp  # UTC, exclusive


@dataclass
class ValidationReport:
    path: str
    rows: int
    start: str | None
    end: str | None
    duplicate_datetimes: int
    monotonic_increasing: bool
    missing_minutes_inside_observed_range: int
    nan_cells: int
    bad_ohlc_rows: int
    negative_volume_rows: int
    warnings: list[str]
    issues: list[str]

    @property
    def ok(self) -> bool:
        return len(self.issues) == 0


def parse_start_utc(value: str) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    else:
        ts = ts.tz_convert("UTC")
    return ts.floor("min")


def parse_end_exclusive_utc(value: str | None) -> pd.Timestamp | None:
    if value is None:
        return None
    text = value.strip()
    ts = pd.Timestamp(text)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    else:
        ts = ts.tz_convert("UTC")

    # CLI convention: --end 2024-12-31 means include the whole date 2024-12-31.
    if DATE_ONLY_RE.match(text):
        ts = ts + pd.Timedelta(days=1)
    return ts.floor("min")


def split_by_year(start: pd.Timestamp, end_exclusive: pd.Timestamp) -> list[YearRange]:
    if end_exclusive <= start:
        raise ValueError(f"end_exclusive must be after start: {end_exclusive} <= {start}")

    out: list[YearRange] = []
    cursor = pd.Timestamp(year=start.year, month=1, day=1, tz="UTC")
    while cursor < end_exclusive:
        next_year = pd.Timestamp(year=cursor.year + 1, month=1, day=1, tz="UTC")
        yr_start = max(start, cursor)
        yr_end = min(end_exclusive, next_year)
        if yr_start < yr_end:
            out.append(YearRange(cursor.year, yr_start, yr_end))
        cursor = next_year
    return out


def ts_to_ms(ts: pd.Timestamp) -> int:
    return int(ts.timestamp() * 1000)


def ms_to_utc_datetime_index(values: Iterable[int]) -> pd.DatetimeIndex:
    return pd.to_datetime(list(values), unit="ms", utc=True)


def rows_to_dataframe(rows: list[list[Any]]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=CANONICAL_COLUMNS).rename_axis("datetime")

    raw = pd.DataFrame(rows, columns=RAW_COLUMNS)
    idx = pd.to_datetime(raw["open_time"].astype("int64"), unit="ms", utc=True)

    # Build the OHLCV frame before assigning the datetime index. Assigning a
    # RangeIndex Series into a DateTimeIndex frame aligns labels and produces NaN.
    df = raw[CANONICAL_COLUMNS].apply(pd.to_numeric, errors="coerce").astype("float64")
    df.index = idx

    df.index.name = "datetime"
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df


def save_canonical_csv_gz(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df = df.sort_index()
    df.to_csv(
        path,
        compression="gzip",
        date_format="%Y-%m-%dT%H:%M:%SZ",
        float_format="%.12g",
    )


def read_canonical_csv_gz(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, compression="gzip", parse_dates=["datetime"])
    df["datetime"] = pd.to_datetime(df["datetime"], utc=True)
    df = df.set_index("datetime").sort_index()
    for col in CANONICAL_COLUMNS:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
    df.index.name = "datetime"
    return df


def read_last_datetime_from_csv_gz(path: Path) -> pd.Timestamp | None:
    """Stream through gzip to find the last data line without loading full CSV into memory."""
    if not path.exists() or path.stat().st_size == 0:
        return None

    last_line: str | None = None
    with gzip.open(path, "rt", encoding="utf-8") as f:
        _header = next(f, None)
        for line in f:
            line = line.strip()
            if line:
                last_line = line

    if not last_line:
        return None
    dt_text = last_line.split(",", 1)[0]
    return pd.to_datetime(dt_text, utc=True)


def backfill_missing_minutes(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    if len(df) < 2:
        return df, 0

    df = df[~df.index.duplicated(keep="last")].sort_index()
    expected = pd.date_range(df.index.min(), df.index.max(), freq="min", tz="UTC")
    missing_count = int(len(expected.difference(df.index)))
    if missing_count == 0:
        return df, 0

    backfilled = df.reindex(expected)
    previous_close = backfilled["close"].ffill()
    missing_mask = backfilled["close"].isna()

    for col in ["open", "high", "low", "close"]:
        backfilled.loc[missing_mask, col] = previous_close.loc[missing_mask]
    backfilled.loc[missing_mask, "volume"] = 0.0

    # If the first observed row somehow cannot provide a previous close, keep
    # validation strict instead of inventing a price from nowhere.
    backfilled.index.name = "datetime"
    return backfilled.astype("float64"), missing_count


def validate_dataframe(df: pd.DataFrame, path: Path) -> ValidationReport:
    issues: list[str] = []
    warnings: list[str] = []
    rows = len(df)

    if rows == 0:
        issues.append("empty_dataframe")
        return ValidationReport(str(path), 0, None, None, 0, True, 0, 0, 0, 0, warnings, issues)

    duplicate_count = int(df.index.duplicated().sum())
    if duplicate_count:
        issues.append(f"duplicate_datetimes={duplicate_count}")

    monotonic = bool(df.index.is_monotonic_increasing)
    if not monotonic:
        issues.append("index_not_monotonic_increasing")

    missing_inside = 0
    if rows >= 2:
        expected = pd.date_range(df.index.min(), df.index.max(), freq="min", tz="UTC")
        missing_inside = int(len(expected.difference(df.index.unique())))
        if missing_inside:
            warnings.append(f"missing_minutes_inside_observed_range={missing_inside}")

    required_missing = [c for c in CANONICAL_COLUMNS if c not in df.columns]
    if required_missing:
        issues.append(f"missing_columns={required_missing}")

    nan_cells = int(df[CANONICAL_COLUMNS].isna().sum().sum()) if not required_missing else -1
    if nan_cells > 0:
        issues.append(f"nan_cells={nan_cells}")

    bad_ohlc = int(
        (
            (df["high"] < df[["open", "close", "low"]].max(axis=1))
            | (df["low"] > df[["open", "close", "high"]].min(axis=1))
        ).sum()
    )
    if bad_ohlc:
        issues.append(f"bad_ohlc_rows={bad_ohlc}")

    negative_volume = int((df["volume"] < 0).sum())
    if negative_volume:
        issues.append(f"negative_volume_rows={negative_volume}")

    return ValidationReport(
        path=str(path),
        rows=rows,
        start=df.index.min().isoformat(),
        end=df.index.max().isoformat(),
        duplicate_datetimes=duplicate_count,
        monotonic_increasing=monotonic,
        missing_minutes_inside_observed_range=missing_inside,
        nan_cells=nan_cells,
        bad_ohlc_rows=bad_ohlc,
        negative_volume_rows=negative_volume,
        warnings=warnings,
        issues=issues,
    )


async def get_json_with_retry(
    session: aiohttp.ClientSession,
    semaphore: asyncio.Semaphore,
    params: dict[str, Any],
    retries: int,
    base_sleep: float,
) -> list[list[Any]]:
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            async with semaphore:
                async with session.get(BINANCE_USDM_FUTURES_KLINES_URL, params=params) as resp:
                    if resp.status in (418, 429):
                        retry_after = float(resp.headers.get("Retry-After", "1"))
                        await asyncio.sleep(retry_after + random.uniform(0.05, 0.50))
                        continue
                    resp.raise_for_status()
                    payload = await resp.json()
                    if not isinstance(payload, list):
                        raise RuntimeError(f"Unexpected Binance response: {payload}")
                    return payload
        except Exception as exc:  # network/API transient errors
            last_error = exc
            if attempt >= retries:
                break
            await asyncio.sleep(base_sleep * (2 ** attempt) + random.uniform(0.05, 0.50))

    raise RuntimeError(f"Failed Binance request after {retries + 1} attempts: {last_error}")


async def fetch_year_range(
    session: aiohttp.ClientSession,
    semaphore: asyncio.Semaphore,
    symbol: str,
    year_range: YearRange,
    retries: int,
    sleep_between_requests: float,
) -> pd.DataFrame:
    cursor_ms = ts_to_ms(year_range.start)
    end_ms_exclusive = ts_to_ms(year_range.end_exclusive)
    rows: list[list[Any]] = []
    request_count = 0

    while cursor_ms < end_ms_exclusive:
        request_end_ms = min(end_ms_exclusive - 1, cursor_ms + INTERVAL_MS * KLINE_LIMIT - 1)
        params = {
            "symbol": symbol.upper(),
            "interval": "1m",
            "startTime": cursor_ms,
            "endTime": request_end_ms,
            "limit": KLINE_LIMIT,
        }
        batch = await get_json_with_retry(
            session=session,
            semaphore=semaphore,
            params=params,
            retries=retries,
            base_sleep=0.5,
        )
        request_count += 1

        if not batch:
            if request_end_ms < end_ms_exclusive - 1:
                cursor_ms = request_end_ms + 1
                if sleep_between_requests > 0:
                    await asyncio.sleep(sleep_between_requests)
                continue
            break

        rows.extend(batch)
        last_open_ms = int(batch[-1][0])
        next_cursor_ms = last_open_ms + INTERVAL_MS
        if next_cursor_ms <= cursor_ms:
            raise RuntimeError(f"Pagination did not advance for {symbol} {year_range.year}")
        cursor_ms = next_cursor_ms

        if sleep_between_requests > 0:
            await asyncio.sleep(sleep_between_requests)

        # If Binance returns fewer than the limit, this range is complete.
        if len(batch) < KLINE_LIMIT and request_end_ms >= end_ms_exclusive - 1:
            break

    df = rows_to_dataframe(rows)
    print(
        f"[year={year_range.year}] fetched rows={len(df):,}, "
        f"requests={request_count}, start={df.index.min() if len(df) else None}, "
        f"end={df.index.max() if len(df) else None}"
    )
    return df


async def download_all_years(args: argparse.Namespace, year_ranges: list[YearRange]) -> dict[int, Path]:
    root = Path(args.root)
    yearly_dir = root / "yearly"
    yearly_dir.mkdir(parents=True, exist_ok=True)

    timeout = aiohttp.ClientTimeout(total=args.http_timeout)
    semaphore = asyncio.Semaphore(args.request_concurrency)
    connector = aiohttp.TCPConnector(limit=args.request_concurrency)

    out: dict[int, Path] = {}
    errors: list[str] = []

    async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
        queue: asyncio.Queue[YearRange] = asyncio.Queue()
        for yr in year_ranges:
            await queue.put(yr)

        async def worker(worker_id: int) -> None:
            while True:
                try:
                    yr = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return

                year_path = yearly_dir / f"{args.symbol.upper()}_{DATASET_ID}_1m_{yr.year}.csv.gz"
                try:
                    if year_path.exists() and not args.overwrite_year_cache:
                        try:
                            cached = read_canonical_csv_gz(year_path)
                            report = validate_dataframe(cached, year_path)
                            if args.backfill_missing_minutes and report.missing_minutes_inside_observed_range:
                                cached, filled = backfill_missing_minutes(cached)
                                save_canonical_csv_gz(cached, year_path)
                                report = validate_dataframe(cached, year_path)
                                report_path = yearly_dir / f"{args.symbol.upper()}_{DATASET_ID}_1m_{yr.year}_validation.json"
                                report_path.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
                                print(f"[worker={worker_id}] backfilled cache {yr.year}: {filled:,} minutes")
                            if report.ok:
                                print(f"[worker={worker_id}] skip valid cache: {year_path}")
                                out[yr.year] = year_path
                                continue
                            print(f"[worker={worker_id}] cache invalid, redownload: {report.issues}")
                        except Exception as exc:
                            print(f"[worker={worker_id}] cache unreadable, redownload: {exc}")

                    df = await fetch_year_range(
                        session=session,
                        semaphore=semaphore,
                        symbol=args.symbol,
                        year_range=yr,
                        retries=args.retries,
                        sleep_between_requests=args.sleep_between_requests,
                    )
                    # Keep only exact requested range for safety.
                    df = df[(df.index >= yr.start) & (df.index < yr.end_exclusive)]
                    if args.backfill_missing_minutes:
                        df, filled = backfill_missing_minutes(df)
                        if filled:
                            print(f"[year={yr.year}] backfilled missing minutes={filled:,}")
                    save_canonical_csv_gz(df, year_path)
                    out[yr.year] = year_path

                    report = validate_dataframe(df, year_path)
                    report_path = yearly_dir / f"{args.symbol.upper()}_{DATASET_ID}_1m_{yr.year}_validation.json"
                    report_path.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
                    if args.fail_on_validation_error and not report.ok:
                        raise RuntimeError(f"Validation failed for {year_path}: {report.issues}")

                except Exception as exc:
                    message = f"year={yr.year}: {exc}"
                    errors.append(message)
                    print(f"[worker={worker_id}] ERROR {message}", file=sys.stderr)
                finally:
                    queue.task_done()

        workers = [asyncio.create_task(worker(i + 1)) for i in range(args.workers)]
        await queue.join()
        for task in workers:
            task.cancel()
        await asyncio.gather(*workers, return_exceptions=True)

    if errors:
        raise RuntimeError("One or more yearly downloads failed:\n  " + "\n  ".join(errors))

    return dict(sorted(out.items()))


def append_yearly_caches_to_final(args: argparse.Namespace, year_paths: dict[int, Path]) -> tuple[Path, ValidationReport]:
    root = Path(args.root)
    final_path = root / f"{args.symbol.upper()}_{DATASET_ID}_1m.csv.gz"
    tmp_path = final_path.with_suffix(final_path.suffix + ".tmp")

    if args.rebuild_final and final_path.exists():
        final_path.unlink()
    elif final_path.exists() and final_path.stat().st_size > 0:
        try:
            existing_report = validate_dataframe(read_canonical_csv_gz(final_path), final_path)
            if not existing_report.ok:
                print(f"[final] existing final invalid, rebuilding: {existing_report.issues}")
                final_path.unlink()
            elif args.backfill_missing_minutes and existing_report.missing_minutes_inside_observed_range:
                print(f"[final] existing final has missing minutes, rebuilding: {existing_report.warnings}")
                final_path.unlink()
        except Exception as exc:
            print(f"[final] existing final unreadable, rebuilding: {exc}")
            final_path.unlink()

    if tmp_path.exists():
        tmp_path.unlink()

    final_df: pd.DataFrame | None = None
    if final_path.exists() and final_path.stat().st_size > 0:
        final_df = read_canonical_csv_gz(final_path)

    parts: list[pd.DataFrame] = []
    if final_df is not None and not final_df.empty:
        parts.append(final_df)
        last_dt = final_df.index.max()
    else:
        last_dt = None
    print(f"[final] existing last datetime: {last_dt}")

    for year, path in sorted(year_paths.items()):
        df = read_canonical_csv_gz(path)
        if last_dt is not None:
            df = df[df.index > last_dt]
        if df.empty:
            print(f"[final] no new rows from {year}")
            continue
        parts.append(df)
        last_dt = df.index.max()
        print(f"[final] staged {len(df):,} rows from {year}")

    if not parts:
        final_df = pd.DataFrame(columns=CANONICAL_COLUMNS).rename_axis("datetime")
    else:
        final_df = pd.concat(parts).sort_index()
        if final_df.index.duplicated().any() or not final_df.index.is_monotonic_increasing:
            print("[final] detected duplicate/non-monotonic rows; rewriting canonical final file")
            final_df = final_df[~final_df.index.duplicated(keep="last")].sort_index()
        if args.backfill_missing_minutes:
            final_df, filled = backfill_missing_minutes(final_df)
            if filled:
                print(f"[final] backfilled missing minutes={filled:,}")

    save_canonical_csv_gz(final_df, tmp_path)
    tmp_path.replace(final_path)

    report = validate_dataframe(final_df, final_path)
    report_path = root / f"{args.symbol.upper()}_{DATASET_ID}_1m_validation.json"
    report_path.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
    if args.fail_on_validation_error and not report.ok:
        raise RuntimeError(f"Final validation failed: {report.issues}")

    return final_path, report


def write_manifest(args: argparse.Namespace, year_ranges: list[YearRange], year_paths: dict[int, Path], final_report: ValidationReport) -> Path:
    root = Path(args.root)
    manifest = {
        "symbol": args.symbol.upper(),
        "exchange": "binance",
        "market_type": "usdm_futures",
        "interval": "1m",
        "requested_start_utc": year_ranges[0].start.isoformat() if year_ranges else None,
        "requested_end_exclusive_utc": year_ranges[-1].end_exclusive.isoformat() if year_ranges else None,
        "yearly_files": {str(k): str(v) for k, v in year_paths.items()},
        "final_validation": asdict(final_report),
        "created_at_utc": pd.Timestamp.utcnow().isoformat(),
        "notes": [
            "Volume is kept as float64 because Binance futures volume is decimal quantity.",
            "Source endpoint is Binance USD-M Futures /fapi/v1/klines.",
            "Default start is conservative; Binance returns available candles for ETHUSDT USD-M futures.",
            "End date passed as YYYY-MM-DD is interpreted as inclusive whole UTC date.",
        ],
    }
    path = root / f"{args.symbol.upper()}_{DATASET_ID}_1m_manifest.json"
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Download Binance ETHUSDT USD-M Futures 1m data to canonical csv.gz")
    p.add_argument("--symbol", default="ETHUSDT", help="Default ETHUSDT. Do not add extra tickers for this task.")
    p.add_argument("--start", default="2019-01-01", help="UTC start date/datetime, inclusive")
    p.add_argument("--end", default="2026-06-30", help="UTC end date/datetime. YYYY-MM-DD means inclusive whole date.")
    p.add_argument("--root", default="./data/raw/binance/usdm_futures/ETHUSDT/1m", help="Output root for raw canonical futures data")
    p.add_argument("--workers", type=int, default=4, help="Number of year-level workers")
    p.add_argument("--request-concurrency", type=int, default=6, help="Global concurrent HTTP request limit")
    p.add_argument("--retries", type=int, default=6)
    p.add_argument("--http-timeout", type=float, default=60.0)
    p.add_argument("--sleep-between-requests", type=float, default=0.02)
    p.add_argument("--overwrite-year-cache", action="store_true", help="Redownload yearly files even if cache validates")
    p.add_argument("--rebuild-final", action="store_true", help="Delete and rebuild final csv.gz from yearly caches")
    p.add_argument(
        "--backfill-missing-minutes",
        action="store_true",
        help="Fill missing 1m bars with previous close OHLC and zero volume.",
    )
    p.add_argument("--fail-on-validation-error", action="store_true")
    return p


async def async_main() -> None:
    args = build_arg_parser().parse_args()
    if args.symbol.upper() != "ETHUSDT":
        raise ValueError("This script is intentionally restricted to ETHUSDT for the current task.")

    start = parse_start_utc(args.start)
    end_exclusive = parse_end_exclusive_utc(args.end)
    if end_exclusive is None:
        end_exclusive = pd.Timestamp.utcnow().tz_convert("UTC").floor("min")

    year_ranges = split_by_year(start, end_exclusive)
    print("[plan]")
    for yr in year_ranges:
        print(f"  {yr.year}: {yr.start} -> {yr.end_exclusive} exclusive")

    t0 = time.time()
    year_paths = await download_all_years(args, year_ranges)
    final_path, final_report = append_yearly_caches_to_final(args, year_paths)
    manifest_path = write_manifest(args, year_ranges, year_paths, final_report)

    print("\n[done]")
    print(f"  final:    {final_path}")
    print(f"  rows:     {final_report.rows:,}")
    print(f"  range:    {final_report.start} -> {final_report.end}")
    print(f"  warnings: {final_report.warnings}")
    print(f"  issues:   {final_report.issues}")
    print(f"  manifest: {manifest_path}")
    print(f"  elapsed:  {time.time() - t0:.1f}s")


def main() -> None:
    try:
        asyncio.run(async_main())
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        raise SystemExit(130)


if __name__ == "__main__":
    main()
