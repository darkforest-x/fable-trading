from datetime import datetime, timezone

import numpy as np
import pytest
from PIL import Image

from yoyo.research_workspace.spike_goal.m1a_chart_export import render_case


def sample_case():
    start = int(datetime(2026, 12, 21, 5, tzinfo=timezone.utc).timestamp() * 1000)
    index = np.arange(672, dtype=float)
    close = 100 + index * 0.018 + 2 * np.sin(index / 18)
    opening = np.concatenate(([close[0] - 0.2], close[:-1]))
    high = np.maximum(opening, close) + 0.32
    low = np.minimum(opening, close) - 0.32
    bars = np.column_stack((start + index * 900_000, opening, high, low, close)).astype(
        np.float64
    )
    row = {
        "symbol": "ETH",
        "week": "2026-12-21",
        "sweep_ms": int(bars[12, 0]),
        "sweep_low": float(low[12]),
        "msb": 102.1,
        "confirm_ms": int(bars[20, 0] + 900_000),
        "retest_ms": int(bars[29, 0]),
        "retest_low": 100.8,
        "signal_ms": int(bars[32, 0] + 900_000),
        "signal_price": 101.2,
        "original_ms": int(bars[24, 0] + 900_000),
        "original_price": 102.6,
        "zone_high": 102.8,
        "mon_high": 103.0,
        "mon_low": 97.0,
        "peak_ms": int(bars[284, 0]),
        "peak": float(high[284]),
        "tp_pct": 8.4,
        "missed": True,
        "net_pct": 1.76,
    }
    return row, bars


def test_render_case_exports_a_full_week_and_setup_zoom(tmp_path):
    row, bars = sample_case()
    destination = tmp_path / "nested" / "ETH-review.png"

    result = render_case(row, bars, destination)

    assert result == destination
    assert destination.is_file()
    with Image.open(destination) as image:
        assert image.format == "PNG"
        assert image.width >= 1800
        assert image.height >= 1000
        assert image.mode in {"RGB", "RGBA"}
        assert image.getbbox() == (0, 0, image.width, image.height)
    assert destination.stat().st_size > 40_000


def test_render_case_accepts_missing_realized_net_result(tmp_path):
    row, bars = sample_case()
    row["net_pct"] = None
    row.pop("zone_high")

    destination = render_case(row, bars, tmp_path / "no-net.png")

    assert destination.is_file()


@pytest.mark.parametrize(
    "bars",
    [np.zeros((5, 4)), np.zeros((1, 5)), np.array([[1, 1, 1, 1, 1], [1, 1, 1, 1, 1]])],
)
def test_render_case_rejects_invalid_bar_arrays(tmp_path, bars):
    row, _ = sample_case()
    with pytest.raises(ValueError):
        render_case(row, bars, tmp_path / "invalid.png")
