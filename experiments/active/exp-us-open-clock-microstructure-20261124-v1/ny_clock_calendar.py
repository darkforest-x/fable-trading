"""Exact 2020-2026 America/New_York trading calendar, NYSE holidays/early-closes,
US 08:30 ET macro release dates (CPI / NFP / PPI), and 14:00 ET FOMC decision dates.

All timestamps are computed strictly via ``zoneinfo.ZoneInfo("America/New_York")``
converted to UTC milliseconds using explicit ``int(round(ts.timestamp() * 1000))``
(never naive offset arithmetic across 02:00 ET DST transitions) and pandas 3.x safe
``.as_unit("ms").astype("int64")`` wherever Series/DatetimeIndex conversions occur.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

NY_TZ = ZoneInfo("America/New_York")
UTC_TZ = ZoneInfo("UTC")

IS_START_MS = 1583020800000   # 2020-03-01 00:00:00 UTC
OOS_START_MS = 1751328000000  # 2025-07-01 00:00:00 UTC
OOS_END_MS = 1793145600000    # 2026-10-28 00:00:00 UTC (exact)
ETF_LAUNCH_DATE = date(2024, 1, 11)

# ---------------------------------------------------------------------------
# Official 2020-2026 BLS 08:30 ET release dates (CPI, NFP, PPI) & FOMC dates
# Verified against federalreserve.gov, bls.gov, and NYSE holiday schedules.
# ---------------------------------------------------------------------------

# Official scheduled FOMC decision dates (day 2, 14:00 ET statement) + 2020-03 emergency cuts
FOMC_DECISION_DATES: frozenset[str] = frozenset({
    # 2020 (incl. March 3 emergency cut; March 15 was Sunday 17:00 ET emergency cut)
    "2020-01-29", "2020-03-03", "2020-03-15", "2020-03-18", "2020-04-29",
    "2020-06-10", "2020-07-29", "2020-09-16", "2020-11-05", "2020-12-16",
    # 2021
    "2021-01-27", "2021-03-17", "2021-04-28", "2021-06-16",
    "2021-07-28", "2021-09-22", "2021-11-03", "2021-12-15",
    # 2022
    "2022-01-26", "2022-03-16", "2022-05-04", "2022-06-15",
    "2022-07-27", "2022-09-21", "2022-11-02", "2022-12-14",
    # 2023
    "2023-02-01", "2023-03-22", "2023-05-03", "2023-06-14",
    "2023-07-26", "2023-09-20", "2023-11-01", "2023-12-13",
    # 2024
    "2024-01-31", "2024-03-20", "2024-05-01", "2024-06-12",
    "2024-07-31", "2024-09-18", "2024-11-07", "2024-12-18",
    # 2025
    "2025-01-29", "2025-03-19", "2025-05-07", "2025-06-18",
    "2025-07-30", "2025-09-17", "2025-10-29", "2025-12-10",
    # 2026
    "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17",
    "2026-07-29", "2026-09-16", "2026-10-28", "2026-12-09",
})

# Official BLS Consumer Price Index (CPI) 08:30 ET release dates (2020-2026)
CPI_RELEASE_DATES: frozenset[str] = frozenset({
    # 2020 (Feb 2020 CPI released Wed 2020-03-11 per BLS USDL-20-0402)
    "2020-01-14", "2020-02-13", "2020-03-11", "2020-04-10", "2020-05-12", "2020-06-10",
    "2020-07-14", "2020-08-12", "2020-09-11", "2020-10-13", "2020-11-12", "2020-12-10",
    # 2021
    "2021-01-13", "2021-02-10", "2021-03-10", "2021-04-13", "2021-05-12", "2021-06-10",
    "2021-07-13", "2021-08-11", "2021-09-14", "2021-10-13", "2021-11-10", "2021-12-10",
    # 2022
    "2022-01-12", "2022-02-10", "2022-03-10", "2022-04-12", "2022-05-11", "2022-06-10",
    "2022-07-13", "2022-08-10", "2022-09-13", "2022-10-13", "2022-11-10", "2022-12-13",
    # 2023
    "2023-01-12", "2023-02-14", "2023-03-14", "2023-04-12", "2023-05-10", "2023-06-13",
    "2023-07-12", "2023-08-10", "2023-09-13", "2023-10-12", "2023-11-14", "2023-12-12",
    # 2024
    "2024-01-11", "2024-02-13", "2024-03-12", "2024-04-10", "2024-05-15", "2024-06-12",
    "2024-07-11", "2024-08-14", "2024-09-11", "2024-10-10", "2024-11-13", "2024-12-11",
    # 2025 (Oct 2025 CPI omitted due to federal appropriations lapse;
    # Sept 2025 released Oct 24; Nov 2025 released Dec 18; Jun/Jul/Aug verified against BLS & BTC 08:30 spikes)
    "2025-01-15", "2025-02-12", "2025-03-12", "2025-04-10", "2025-05-13", "2025-06-11",
    "2025-07-15", "2025-08-12", "2025-09-11", "2025-10-24", "2025-12-18",
    # 2026 (Jan 2026 CPI delayed to Feb 13 after brief early-Feb shutdown)
    "2026-01-13", "2026-02-13", "2026-03-11", "2026-04-10", "2026-05-12", "2026-06-10",
    "2026-07-14", "2026-08-12", "2026-09-11", "2026-10-14", "2026-11-10", "2026-12-10",
})

# Official BLS Employment Situation (NFP) 08:30 ET release dates (2020-2026)
NFP_RELEASE_DATES: frozenset[str] = frozenset({
    # 2020
    "2020-01-10", "2020-02-07", "2020-03-06", "2020-04-03", "2020-05-08", "2020-06-05",
    "2020-07-02", "2020-08-07", "2020-09-04", "2020-10-02", "2020-11-06", "2020-12-04",
    # 2021
    "2021-01-08", "2021-02-05", "2021-03-05", "2021-04-02", "2021-05-07", "2021-06-04",
    "2021-07-02", "2021-08-06", "2021-09-03", "2021-10-08", "2021-11-05", "2021-12-03",
    # 2022
    "2022-01-07", "2022-02-04", "2022-03-04", "2022-04-01", "2022-05-06", "2022-06-03",
    "2022-07-08", "2022-08-05", "2022-09-02", "2022-10-07", "2022-11-04", "2022-12-02",
    # 2023
    "2023-01-06", "2023-02-03", "2023-03-10", "2023-04-07", "2023-05-05", "2023-06-02",
    "2023-07-07", "2023-08-04", "2023-09-01", "2023-10-06", "2023-11-03", "2023-12-08",
    # 2024
    "2024-01-05", "2024-02-02", "2024-03-08", "2024-04-05", "2024-05-03", "2024-06-07",
    "2024-07-05", "2024-08-02", "2024-09-06", "2024-10-04", "2024-11-01", "2024-12-06",
    # 2025 (Sept 2025 delayed to Nov 20; Oct omitted; Nov delayed to Dec 16)
    "2025-01-10", "2025-02-07", "2025-03-07", "2025-04-04", "2025-05-02", "2025-06-06",
    "2025-07-03", "2025-08-01", "2025-09-05", "2025-11-20", "2025-12-16",
    # 2026 (Jan 2026 rescheduled to Feb 11)
    "2026-01-09", "2026-02-11", "2026-03-06", "2026-04-03", "2026-05-08", "2026-06-05",
    "2026-07-02", "2026-08-07", "2026-09-04", "2026-10-02", "2026-11-06", "2026-12-04",
})

# Official BLS Producer Price Index (PPI) 08:30 ET release dates (2020-2026)
PPI_RELEASE_DATES: frozenset[str] = frozenset({
    # 2020
    "2020-01-15", "2020-02-19", "2020-03-12", "2020-04-09", "2020-05-13", "2020-06-11",
    "2020-07-10", "2020-08-11", "2020-09-10", "2020-10-14", "2020-11-13", "2020-12-11",
    # 2021
    "2021-01-15", "2021-02-17", "2021-03-12", "2021-04-09", "2021-05-13", "2021-06-15",
    "2021-07-14", "2021-08-12", "2021-09-10", "2021-10-14", "2021-11-09", "2021-12-14",
    # 2022
    "2022-01-13", "2022-02-15", "2022-03-15", "2022-04-13", "2022-05-12", "2022-06-14",
    "2022-07-14", "2022-08-11", "2022-09-14", "2022-10-12", "2022-11-15", "2022-12-09",
    # 2023
    "2023-01-18", "2023-02-16", "2023-03-15", "2023-04-13", "2023-05-11", "2023-06-14",
    "2023-07-13", "2023-08-11", "2023-09-14", "2023-10-11", "2023-11-15", "2023-12-13",
    # 2024
    "2024-01-12", "2024-02-16", "2024-03-14", "2024-04-11", "2024-05-14", "2024-06-13",
    "2024-07-12", "2024-08-13", "2024-09-12", "2024-10-11", "2024-11-14", "2024-12-12",
    # 2025 (Sept 2025 rescheduled to Nov 25; Oct skipped; Nov 2025 delayed to 2026-01-14, NOT 2025-12-11)
    "2025-01-14", "2025-02-13", "2025-03-13", "2025-04-11", "2025-05-15", "2025-06-12",
    "2025-07-16", "2025-08-14", "2025-09-10", "2025-11-25",
    # 2026
    "2026-01-14", "2026-01-30", "2026-02-27", "2026-03-18", "2026-04-14", "2026-05-13",
    "2026-06-11", "2026-07-15", "2026-08-13", "2026-09-10", "2026-10-15", "2026-11-13",
    "2026-12-15",
})

# Special unscheduled NYSE full closures (2020-2026): National Day of Mourning for Jimmy Carter
NYSE_SPECIAL_CLOSURES: dict[date, str] = {
    date(2025, 1, 9): "Jimmy Carter National Day of Mourning",
}


def _easter_sunday(year: int) -> date:
    """Anonymous Gregorian algorithm (Meeus/Jones/Butcher) for Easter Sunday."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """Return the n-th (1-indexed) occurrence of weekday (0=Mon..6=Sun) in (year, month)."""
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + (n - 1) * 7)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    """Return the last occurrence of weekday (0=Mon..6=Sun) in (year, month)."""
    if month == 12:
        last = date(year, 12, 31)
    else:
        last = date(year, month + 1, 1) - timedelta(days=1)
    offset = (last.weekday() - weekday) % 7
    return last - timedelta(days=offset)


def _observed_nyse(d: date) -> date | None:
    """NYSE weekend observation rule: Sat -> Fri (except New Year's Day on Sat is not observed on Dec 31), Sun -> Mon."""
    if d.weekday() == 5:  # Saturday
        if d.month == 1 and d.day == 1:
            return None  # NYSE does not close on Dec 31 of the prior year (e.g. 2022-01-01 Sat -> 2021-12-31 OPEN!)
        return d - timedelta(days=1)
    if d.weekday() == 6:  # Sunday
        return d + timedelta(days=1)
    return d


def get_nyse_holidays(year: int) -> dict[date, str]:
    """Return all NYSE full weekday closures for ``year`` (exact official rules)."""
    hols: dict[date, str] = {}
    nyd = _observed_nyse(date(year, 1, 1))
    if nyd is not None and nyd.year == year:
        hols[nyd] = "New Year's Day"
    hols[_nth_weekday(year, 1, 0, 3)] = "MLK Day"
    hols[_nth_weekday(year, 2, 0, 3)] = "Washington's Birthday"
    hols[_easter_sunday(year) - timedelta(days=2)] = "Good Friday"
    hols[_last_weekday(year, 5, 0)] = "Memorial Day"
    if year >= 2022:
        jt = _observed_nyse(date(year, 6, 19))
        if jt is not None:
            hols[jt] = "Juneteenth"
    ind = _observed_nyse(date(year, 7, 4))
    if ind is not None:
        hols[ind] = "Independence Day"
    hols[_nth_weekday(year, 9, 0, 1)] = "Labor Day"
    hols[_nth_weekday(year, 11, 3, 4)] = "Thanksgiving Day"
    xmas = _observed_nyse(date(year, 12, 25))
    if xmas is not None:
        hols[xmas] = "Christmas Day"
    for sd, label in NYSE_SPECIAL_CLOSURES.items():
        if sd.year == year:
            hols[sd] = label
    return hols


def get_nyse_early_closes(year: int) -> dict[date, str]:
    """Return all NYSE 13:00 ET early-close half-days for ``year`` (exact official rules)."""
    hols = get_nyse_holidays(year)
    early: dict[date, str] = {}
    # Day before Independence Day (July 3 if Mon-Fri and not itself an observed holiday)
    j3 = date(year, 7, 3)
    if j3.weekday() < 5 and j3 not in hols:
        early[j3] = "Day Before Independence Day (13:00 ET)"
    # Black Friday (day after Thanksgiving)
    bf = _nth_weekday(year, 11, 3, 4) + timedelta(days=1)
    if bf.weekday() < 5 and bf not in hols:
        early[bf] = "Day After Thanksgiving (13:00 ET)"
    # Christmas Eve (Dec 24 if Mon-Fri and not itself an observed holiday)
    ce = date(year, 12, 24)
    if ce.weekday() < 5 and ce not in hols:
        early[ce] = "Christmas Eve (13:00 ET)"
    return early


def ny_local_to_utc_ms(d: date, hour: int, minute: int) -> int:
    """Convert exact America/New_York wall-clock time on date ``d`` to UTC ms."""
    ts = pd.Timestamp(year=d.year, month=d.month, day=d.day, hour=hour, minute=minute, tz=NY_TZ)
    return round(ts.tz_convert(UTC_TZ).timestamp() * 1000)


def build_ny_calendar(
    start_date: str = "2020-03-01",
    end_date: str = "2026-10-27",
    shared_cal_path: Path | None = None,
) -> pd.DataFrame:
    """Build enriched daily NY calendar with exact UTC ms boundaries & holiday/macro tags."""
    dates = pd.date_range(start_date, end_date, freq="D")
    hol_map: dict[date, str] = {}
    early_map: dict[date, str] = {}
    for y in range(dates[0].year, dates[-1].year + 1):
        hol_map.update(get_nyse_holidays(y))
        early_map.update(get_nyse_early_closes(y))

    rows: list[dict[str, Any]] = []
    for dt_ts in dates:
        d = dt_ts.date()
        ds = d.strftime("%Y-%m-%d")
        wd = int(d.weekday())
        is_weekday = wd < 5
        is_weekend = not is_weekday
        hol_name = hol_map.get(d, "")
        is_nyse_holiday = bool(hol_name)
        early_name = early_map.get(d, "")
        is_nyse_half_day = bool(early_name)
        is_nyse_open = is_weekday and (not is_nyse_holiday)
        is_nyse_regular_full = is_nyse_open and (not is_nyse_half_day)

        is_cpi = ds in CPI_RELEASE_DATES
        is_nfp = ds in NFP_RELEASE_DATES
        is_ppi = ds in PPI_RELEASE_DATES
        is_macro_0830 = is_cpi or is_nfp or is_ppi
        is_fomc = ds in FOMC_DECISION_DATES
        is_clean_nyse_day = is_nyse_regular_full and (not is_macro_0830) and (not is_fomc)

        ny_0930 = pd.Timestamp(year=d.year, month=d.month, day=d.day, hour=9, minute=30, tz=NY_TZ)
        open_ms = ny_local_to_utc_ms(d, 9, 30)
        if open_ms >= OOS_START_MS and open_ms < OOS_END_MS:
            split = "OOS"
        elif open_ms >= IS_START_MS and open_ms < OOS_START_MS:
            split = "IS"
        else:
            split = "POST_OOS"

        if is_weekend:
            day_regime = "weekend"
        elif is_nyse_holiday:
            day_regime = "nyse_holiday"
        elif is_nyse_half_day:
            day_regime = "nyse_half_day"
        elif is_macro_0830 and is_fomc:
            day_regime = "macro_and_fomc"
        elif is_macro_0830:
            day_regime = "macro_0830"
        elif is_fomc:
            day_regime = "fomc_day"
        else:
            day_regime = "clean_nyse"

        rows.append({
            "ny_date": ds,
            "weekday": wd,
            "is_weekday": is_weekday,
            "is_weekend": is_weekend,
            "is_dst": bool(ny_0930.dst().total_seconds() != 0),
            "utc_offset_hours": float(ny_0930.utcoffset().total_seconds() / 3600.0),
            "is_nyse_holiday": is_nyse_holiday,
            "nyse_holiday_name": hol_name,
            "is_nyse_half_day": is_nyse_half_day,
            "nyse_half_day_name": early_name,
            "is_nyse_open": is_nyse_open,
            "is_nyse_regular_full": is_nyse_regular_full,
            "is_cpi": is_cpi,
            "is_nfp": is_nfp,
            "is_ppi": is_ppi,
            "is_macro_0830": is_macro_0830,
            "is_fomc": is_fomc,
            "is_clean_nyse_day": is_clean_nyse_day,
            "day_regime": day_regime,
            "etf_era": "post_etf" if d >= ETF_LAUNCH_DATE else "pre_etf",
            "split": split,
            "ny_0000_ms": ny_local_to_utc_ms(d, 0, 0),
            "ny_0800_ms": ny_local_to_utc_ms(d, 8, 0),
            "ny_0830_ms": ny_local_to_utc_ms(d, 8, 30),
            "ny_0930_ms": open_ms,
            "ny_1000_ms": ny_local_to_utc_ms(d, 10, 0),
            "ny_1130_ms": ny_local_to_utc_ms(d, 11, 30),
            "ny_1300_ms": ny_local_to_utc_ms(d, 13, 0),
            "ny_1400_ms": ny_local_to_utc_ms(d, 14, 0),
            "ny_1600_ms": ny_local_to_utc_ms(d, 16, 0),
            "ny_1900_ms": ny_local_to_utc_ms(d, 19, 0),
        })

    df = pd.DataFrame(rows)
    if shared_cal_path is not None and shared_cal_path.exists():
        ref = pd.read_parquet(shared_cal_path)
        chk = df[["ny_date", "ny_0930_ms", "ny_1130_ms", "is_dst", "etf_era", "split"]].merge(
            ref[["ny_date", "us_open_0930_ms", "us_open_1130_ms", "is_dst", "etf_era", "split"]],
            on="ny_date", suffixes=("", "_ref"),
        )
        assert (chk["ny_0930_ms"] == chk["us_open_0930_ms"]).all(), "09:30 ET mismatch vs shared calendar"
        assert (chk["ny_1130_ms"] == chk["us_open_1130_ms"]).all(), "11:30 ET mismatch vs shared calendar"
        assert (chk["is_dst"] == chk["is_dst_ref"]).all(), "DST mismatch vs shared calendar"
        assert (chk["etf_era"] == chk["etf_era_ref"]).all(), "etf_era mismatch vs shared calendar"
        assert (chk["split"] == chk["split_ref"]).all(), "split mismatch vs shared calendar"
    return df


def classify_timestamps_ny(ts_ms: np.ndarray | pd.Series, cal_df: pd.DataFrame) -> pd.DataFrame:
    """Map UTC ms timestamps to exact America/New_York date, clock minutes, session bucket, and day tags."""
    arr = np.asarray(ts_ms, dtype=np.int64)
    dt_ny = pd.to_datetime(arr, unit="ms", utc=True).tz_convert(NY_TZ)
    ny_dates = dt_ny.strftime("%Y-%m-%d")
    minutes_of_day = dt_ny.hour.to_numpy(np.int64) * 60 + dt_ny.minute.to_numpy(np.int64)

    # Session buckets in exact NY local minutes:
    #   asia_1900_0200:  [19:00, 24:00) U [00:00, 02:00)
    #   europe_0200_0800: [02:00, 08:00)
    #   pre_us_0800_0930: [08:00, 09:30)
    #   us_open_0930_1130: [09:30, 11:30)
    #   us_mid_1130_1600: [11:30, 16:00)
    #   us_after_1600_1900: [16:00, 19:00)
    sessions = np.full(len(arr), "asia_1900_0200", dtype=object)
    sessions[(minutes_of_day >= 120) & (minutes_of_day < 480)] = "europe_0200_0800"
    sessions[(minutes_of_day >= 480) & (minutes_of_day < 570)] = "pre_us_0800_0930"
    sessions[(minutes_of_day >= 570) & (minutes_of_day < 690)] = "us_open_0930_1130"
    sessions[(minutes_of_day >= 690) & (minutes_of_day < 960)] = "us_mid_1130_1600"
    sessions[(minutes_of_day >= 960) & (minutes_of_day < 1140)] = "us_after_1600_1900"

    out = pd.DataFrame({
        "ny_date": ny_dates,
        "ny_hour": dt_ny.hour.to_numpy(np.int64),
        "ny_minute": dt_ny.minute.to_numpy(np.int64),
        "ny_session": sessions,
    })
    tag_cols = [
        "ny_date", "is_nyse_open", "is_nyse_regular_full", "is_nyse_holiday",
        "is_nyse_half_day", "is_weekend", "is_macro_0830", "is_fomc",
        "is_clean_nyse_day", "day_regime", "etf_era", "is_dst",
    ]
    out = out.merge(cal_df[tag_cols], on="ny_date", how="left")
    return out
