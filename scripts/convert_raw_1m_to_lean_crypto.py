#!/usr/bin/env python3
"""
Convert canonical Binance ETHUSDT 1m CSV.GZ into LEAN crypto minute files.

The input can be spot or USD-M futures/perpetual OHLCV. The output format is
still LEAN crypto minute trade bars so LEAN can consume the series through a
crypto subscription. Use --source-dataset to keep the conversion report honest.

Input canonical schema:
    datetime,open,high,low,close,volume

LEAN crypto minute output structure:
    data/crypto/binance/minute/ethusdt/YYYYMMDD_trade.zip
    data/crypto/binance/minute/ethusdt/YYYYMMDD_quote.zip

Each zip contains a single no-header CSV:
    YYYYMMDD_ethusdt_minute_trade.csv

Trade rows:
    milliseconds_since_midnight,open,high,low,close,volume

Quote rows:
    milliseconds_since_midnight,bid_open,bid_high,bid_low,bid_close,bid_size,ask_open,ask_high,ask_low,ask_close,ask_size

Example:
    poetry run python3 scripts/convert_raw_1m_to_lean_crypto.py \
      --input ./data/raw/binance/usdm_futures/ETHUSDT/1m/ETHUSDT_usdm_futures_1m.csv.gz \
      --lean-data-root ./data \
      --symbol ethusdt \
      --market binance \
      --source-dataset usdm_futures \
      --overwrite
"""

from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path
from typing import Iterable

import pandas as pd

CANONICAL_COLUMNS = ["datetime", "open", "high", "low", "close", "volume"]
LEAN_COLUMNS = ["time", "open", "high", "low", "close", "volume"]
ONE_MINUTE = pd.Timedelta(minutes=1)


def parse_optional_utc(value: str | None) -> pd.Timestamp | None:
    if value is None:
        return None
    text = value.strip()
    ts = pd.Timestamp(text)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    else:
        ts = ts.tz_convert("UTC")
    return ts.floor("min")


def ensure_utc_datetime(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, utc=True).dt.floor("min")


def float_to_lean_text(x: float) -> str:
    # Keep enough precision for crypto prices/volumes while avoiding scientific notation.
    s = f"{float(x):.12f}".rstrip("0").rstrip(".")
    return s if s else "0"


def frame_to_lean_trade_csv_text(day_df: pd.DataFrame) -> str:
    dt = day_df["datetime"]
    midnight = dt.dt.normalize()
    time_ms = ((dt - midnight).dt.total_seconds() * 1000).astype("int64")

    out = pd.DataFrame(
        {
            "time": time_ms,
            "open": day_df["open"].map(float_to_lean_text),
            "high": day_df["high"].map(float_to_lean_text),
            "low": day_df["low"].map(float_to_lean_text),
            "close": day_df["close"].map(float_to_lean_text),
            "volume": day_df["volume"].map(float_to_lean_text),
        }
    )
    # LEAN data files do not include a header row.
    return out.to_csv(index=False, header=False, lineterminator="\n")


def frame_to_lean_quote_csv_text(day_df: pd.DataFrame) -> str:
    dt = day_df["datetime"]
    midnight = dt.dt.normalize()
    time_ms = ((dt - midnight).dt.total_seconds() * 1000).astype("int64")
    half_volume = (day_df["volume"].astype("float64") * 0.5).map(float_to_lean_text)

    out = pd.DataFrame(
        {
            "time": time_ms,
            "bid_open": day_df["open"].map(float_to_lean_text),
            "bid_high": day_df["high"].map(float_to_lean_text),
            "bid_low": day_df["low"].map(float_to_lean_text),
            "bid_close": day_df["close"].map(float_to_lean_text),
            "bid_size": half_volume,
            "ask_open": day_df["open"].map(float_to_lean_text),
            "ask_high": day_df["high"].map(float_to_lean_text),
            "ask_low": day_df["low"].map(float_to_lean_text),
            "ask_close": day_df["close"].map(float_to_lean_text),
            "ask_size": half_volume,
        }
    )
    return out.to_csv(index=False, header=False, lineterminator="\n")


def validate_time_continuity(df: pd.DataFrame) -> list[str]:
    issues: list[str] = []
    if df.empty:
        return issues
    duplicate_count = int(df["datetime"].duplicated().sum())
    if duplicate_count:
        issues.append(f"duplicate_datetimes={duplicate_count}")
    if not bool(df["datetime"].is_monotonic_increasing):
        issues.append("datetime_not_monotonic_increasing")
    if len(df) >= 2:
        bad_steps = int((df["datetime"].diff().iloc[1:] != ONE_MINUTE).sum())
        if bad_steps:
            issues.append(f"non_1m_steps={bad_steps}")
    return issues


def validate_lean_day(day_df: pd.DataFrame, yyyymmdd: str) -> list[str]:
    issues: list[str] = []
    dt = day_df["datetime"]
    midnight = dt.dt.normalize()
    time_ms = ((dt - midnight).dt.total_seconds() * 1000).astype("int64")
    if int(time_ms.min()) < 0 or int(time_ms.max()) > 86_340_000:
        issues.append(f"{yyyymmdd}:time_ms_out_of_day_range")
    if int(time_ms.duplicated().sum()) > 0:
        issues.append(f"{yyyymmdd}:duplicate_time_ms")
    if not bool(time_ms.is_monotonic_increasing):
        issues.append(f"{yyyymmdd}:time_ms_not_monotonic")
    if len(time_ms) >= 2:
        bad_steps = int((time_ms.diff().iloc[1:] != 60_000).sum())
        if bad_steps:
            issues.append(f"{yyyymmdd}:non_60000ms_steps={bad_steps}")
    return issues


def write_lean_day_zip(
    out_dir: Path,
    symbol: str,
    resolution: str,
    tick_type: str,
    yyyymmdd: str,
    csv_text: str,
    overwrite: bool,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"{yyyymmdd}_{tick_type}.zip"
    inner_name = f"{yyyymmdd}_{symbol}_{resolution}_{tick_type}.csv"

    if zip_path.exists() and not overwrite:
        raise FileExistsError(f"Output exists: {zip_path}. Use --overwrite to replace.")

    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(inner_name, csv_text)
    return zip_path


def write_empty_lean_day_zip(
    out_dir: Path,
    symbol: str,
    resolution: str,
    tick_type: str,
    yyyymmdd: str,
    overwrite: bool,
) -> Path:
    return write_lean_day_zip(
        out_dir=out_dir,
        symbol=symbol,
        resolution=resolution,
        tick_type=tick_type,
        yyyymmdd=yyyymmdd,
        csv_text="",
        overwrite=overwrite,
    )


def validate_chunk(df: pd.DataFrame) -> list[str]:
    issues: list[str] = []
    missing = [c for c in CANONICAL_COLUMNS if c not in df.columns]
    if missing:
        issues.append(f"missing_columns={missing}")
        return issues
    if df[CANONICAL_COLUMNS].isna().sum().sum() > 0:
        issues.append("nan_values")
    bad_ohlc = (
        (df["high"] < df[["open", "close", "low"]].max(axis=1))
        | (df["low"] > df[["open", "close", "high"]].min(axis=1))
    ).sum()
    if int(bad_ohlc) > 0:
        issues.append(f"bad_ohlc_rows={int(bad_ohlc)}")
    if int((df["volume"] < 0).sum()) > 0:
        issues.append("negative_volume")
    return issues


def convert(args: argparse.Namespace) -> dict[str, object]:
    input_path = Path(args.input)
    symbol = args.symbol.lower()
    market = args.market.lower()
    resolution = args.resolution.lower()
    tick_type = args.tick_type.lower()
    source_dataset = args.source_dataset.lower()

    if symbol != "ethusdt":
        raise ValueError("This converter is intentionally restricted to ethusdt for the current task.")
    if source_dataset not in ("spot", "usdm_futures"):
        raise ValueError("source_dataset must be either 'spot' or 'usdm_futures'.")
    if resolution != "minute":
        raise ValueError("This converter currently writes LEAN minute files only.")
    if tick_type != "trade":
        raise ValueError("This converter currently writes trade bars only.")

    out_dir = Path(args.lean_data_root) / "crypto" / market / resolution / symbol
    start = parse_optional_utc(args.start)
    end = parse_optional_utc(args.end)

    current_date: str | None = None
    current_trade_parts: list[str] = []
    current_quote_parts: list[str] = []
    written_files: list[str] = []
    total_rows = 0
    issues: list[str] = []

    def flush_current() -> None:
        nonlocal current_date, current_trade_parts, current_quote_parts, written_files
        if current_date is None or not current_trade_parts:
            return
        trade_path = write_lean_day_zip(
            out_dir=out_dir,
            symbol=symbol,
            resolution=resolution,
            tick_type="trade",
            yyyymmdd=current_date,
            csv_text="".join(current_trade_parts),
            overwrite=args.overwrite,
        )
        written_files.append(str(trade_path))
        if args.write_quote_mirror:
            quote_path = write_lean_day_zip(
                out_dir=out_dir,
                symbol=symbol,
                resolution=resolution,
                tick_type="quote",
                yyyymmdd=current_date,
                csv_text="".join(current_quote_parts),
                overwrite=args.overwrite,
            )
            written_files.append(str(quote_path))
        current_date = None
        current_trade_parts = []
        current_quote_parts = []

    chunks = pd.read_csv(
        input_path,
        compression="gzip",
        chunksize=args.chunksize,
        parse_dates=["datetime"],
    )

    previous_dt: pd.Timestamp | None = None
    for chunk in chunks:
        chunk["datetime"] = ensure_utc_datetime(chunk["datetime"])
        for col in ["open", "high", "low", "close", "volume"]:
            chunk[col] = pd.to_numeric(chunk[col], errors="coerce").astype("float64")

        if start is not None:
            chunk = chunk[chunk["datetime"] >= start]
        if end is not None:
            chunk = chunk[chunk["datetime"] < end]
        if chunk.empty:
            continue

        chunk = chunk.sort_values("datetime")
        chunk_time_issues = validate_time_continuity(chunk)
        issues.extend(chunk_time_issues)
        if args.fail_on_validation_error and chunk_time_issues:
            raise RuntimeError(f"Chunk time validation failed: {chunk_time_issues}")

        if previous_dt is not None and chunk["datetime"].iloc[0] <= previous_dt:
            issues.append("input_not_strictly_increasing_across_chunks")
        if previous_dt is not None and chunk["datetime"].iloc[0] != previous_dt + ONE_MINUTE:
            issues.append("input_has_non_1m_step_across_chunks")
        previous_dt = chunk["datetime"].iloc[-1]

        chunk_issues = validate_chunk(chunk)
        issues.extend(chunk_issues)
        if args.fail_on_validation_error and chunk_issues:
            raise RuntimeError(f"Chunk validation failed: {chunk_issues}")

        chunk["lean_date"] = chunk["datetime"].dt.strftime("%Y%m%d")
        for yyyymmdd, day_df in chunk.groupby("lean_date", sort=True):
            day_issues = validate_lean_day(day_df, yyyymmdd)
            issues.extend(day_issues)
            if args.fail_on_validation_error and day_issues:
                raise RuntimeError(f"LEAN day validation failed: {day_issues}")
            trade_text = frame_to_lean_trade_csv_text(day_df)
            quote_text = frame_to_lean_quote_csv_text(day_df)
            if current_date is None:
                current_date = yyyymmdd
            if yyyymmdd != current_date:
                flush_current()
                current_date = yyyymmdd
            current_trade_parts.append(trade_text)
            current_quote_parts.append(quote_text)
            total_rows += len(day_df)

    flush_current()

    empty_boundary_files: list[str] = []
    if args.write_empty_boundaries and written_files:
        first_day = pd.Timestamp(Path(written_files[0]).name.split("_", 1)[0]).date()
        last_day = pd.Timestamp(Path(written_files[-1]).name.split("_", 1)[0]).date()
        for boundary_day in (
            (pd.Timestamp(first_day) - pd.Timedelta(days=1)).strftime("%Y%m%d"),
            (pd.Timestamp(last_day) + pd.Timedelta(days=1)).strftime("%Y%m%d"),
        ):
            for boundary_tick_type in ("trade", "quote"):
                if boundary_tick_type == "quote" and not args.write_quote_mirror:
                    continue
                path = write_empty_lean_day_zip(
                    out_dir=out_dir,
                    symbol=symbol,
                    resolution=resolution,
                    tick_type=boundary_tick_type,
                    yyyymmdd=boundary_day,
                    overwrite=True,
                )
                empty_boundary_files.append(str(path))

    report = {
        "input": str(input_path),
        "output_dir": str(out_dir),
        "symbol": symbol,
        "market": market,
        "source_dataset": source_dataset,
        "resolution": resolution,
        "tick_type": tick_type,
        "output_format": "lean_crypto_minute_trade_and_quote_mirror",
        "notes": [
            "For usdm_futures, this writes futures OHLCV into LEAN crypto minute format.",
            "The strategy must treat this as a futures/perpetual price proxy, not Binance spot data.",
        ],
        "rows_written": total_rows,
        "files_written": len(written_files),
        "first_files": written_files[:5],
        "last_files": written_files[-5:],
        "empty_boundary_files": empty_boundary_files,
        "issues": issues,
    }
    report_path = out_dir / f"{symbol}_{resolution}_{tick_type}_conversion_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.fail_on_validation_error and issues:
        raise RuntimeError(f"Conversion validation issues: {issues}")
    return report


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Convert canonical ETHUSDT 1m csv.gz to LEAN crypto minute trade zips")
    p.add_argument("--input", required=True, help="Canonical ETHUSDT 1m csv.gz, spot or usdm_futures")
    p.add_argument("--lean-data-root", default="./data", help="LEAN workspace data root")
    p.add_argument("--symbol", default="ethusdt")
    p.add_argument("--market", default="binance")
    p.add_argument("--source-dataset", default="usdm_futures", choices=["spot", "usdm_futures"])
    p.add_argument("--resolution", default="minute")
    p.add_argument("--tick-type", default="trade")
    p.add_argument("--write-quote-mirror", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--write-empty-boundaries", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--start", default=None, help="UTC inclusive filter")
    p.add_argument("--end", default=None, help="UTC exclusive filter")
    p.add_argument("--chunksize", type=int, default=500_000)
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--fail-on-validation-error", action="store_true")
    return p


def main() -> None:
    args = build_arg_parser().parse_args()
    report = convert(args)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
