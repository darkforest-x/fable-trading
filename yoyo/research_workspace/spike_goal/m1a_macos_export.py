"""Re-export the archived M1-A TP>3% reviews through the macOS Spike renderer.

The input rows and their original source are pinned by the m1a_missed receipt.
OHLC is re-read in memory through the original replay adapters, with the five-day
warm-up and native label checks retained before any JSONL packet is sent.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import tempfile
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from . import m1a_missed
from . import m1a_replay as replay
from .observe import QUARTER, ROOT, sha

INPUT_DIR = ROOT / "experiments/active/exp-spike-m1a-missed-okx26-20261223-v1"
CHARTS = INPUT_DIR / "charts.csv"
SUMMARY = INPUT_DIR / "summary.json"
DAY = 96 * QUARTER
IMAGE_COUNT = 320
MAX_FETCH_WORKERS = 5


def _load_rows() -> list[dict[str, str]]:
    summary = json.loads(SUMMARY.read_text(encoding="utf-8"))
    expected = summary.get("files", {}).get("charts.csv")
    if not expected or sha(CHARTS) != expected:
        raise ValueError("charts.csv does not match the original m1a_missed receipt")

    with CHARTS.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    if not rows or not {"event", "symbol", "week", "source", "image"}.issubset(rows[0]):
        raise ValueError("charts.csv is missing required columns")
    images = [row for row in rows if row["image"]]
    if len(images) != IMAGE_COUNT:
        raise ValueError(f"expected {IMAGE_COUNT} chart images, found {len(images)}")
    names = [row["image"] for row in images]
    if len(names) != len(set(names)):
        raise ValueError("charts.csv contains duplicate image names")
    for name in names:
        if Path(name).name != name or Path(name).suffix.lower() != ".png":
            raise ValueError(f"unsafe or non-PNG image name: {name!r}")
    return rows


def _valid_png(path: Path) -> bool:
    try:
        with Image.open(path) as image:
            native_size = image.width >= 2710 and image.height == 1450
            is_png = image.format == "PNG"
            image.verify()
        if not (is_png and native_size):
            raise RuntimeError(
                f"Unexpected image format or size, use a new directory: {path}"
            )
        return True
    except (OSError, ValueError, SyntaxError):
        return False


def _same_number(raw: str, value: Any) -> bool:
    if value is None:
        return raw == ""
    if raw == "":
        return False
    try:
        return float(raw) == float(value)
    except (TypeError, ValueError, OverflowError):
        return False


def _verify_csv_row(
    row: dict[str, str], event: dict[str, Any], label: dict[str, Any]
) -> None:
    expected_text = {
        "symbol": event["symbol"].split("-")[0],
        "week": event["week"],
        "event": event["event"],
        "missed": str(event["missed"]),
        "week_missed": str(event["week_missed"]),
    }
    for key, expected in expected_text.items():
        if row.get(key) != expected:
            raise ValueError(f"archived chart row mismatch for {event['event']}: {key}")

    expected_numbers = {
        "signal_price": label["signal_price"],
        "score": label["score"],
        "zone_high": label["zone_high"],
        "sweep_low": label["sweep_low"],
        "signal_ms": label["signal_ms"],
        "peak_ms": label["peak_ms"],
        "retest_low": label["retest_low"],
        "retest_ms": label["retest_ms"],
        "peak": label["peak"],
        "confirm_ms": label["confirm_ms"],
        "sweep_ms": label["sweep_ms"],
        "msb": label["msb"],
        "mon_high": label["mon_high"],
        "mon_low": label["mon_low"],
        "tp_pct": label["tp_pct"],
        "net_pct": event.get("net_pct"),
        "original_ms": event["t"],
        "original_price": event["reference"],
    }
    for key, expected in expected_numbers.items():
        if not _same_number(row.get(key, ""), expected):
            raise ValueError(
                f"archived chart value mismatch for {event['event']}: {key}"
            )


def _fetch_group(
    *,
    events: list[dict[str, Any]],
    rows: list[dict[str, str]],
    expected_source: str,
    output_dir: Path,
    validator: Path,
    client: Any,
    local: dict[str, Any],
) -> tuple[tuple[str, str], dict[str, Any], list[Path]]:
    event = events[0]
    symbol = event["symbol"]
    start = event["week_start"] - 5 * DAY
    end = event["week_end"]
    if any(r["symbol"] != symbol or r["week"] != event["week"] for r in events):
        raise ValueError("mixed symbol/week replay group")

    if expected_source == "local15":
        source_bars = local[symbol]
        i, j = np.searchsorted(source_bars[:, 0], [start, end])
        bars = source_bars[i:j]
    elif expected_source == "okx15":
        bars = replay.audit.okx_intraday(client, symbol, start, end, 15)
        if bars is None:
            raise ValueError(f"okx15 history unavailable for {symbol}/{event['week']}")
    else:
        raise ValueError(f"unsupported archived source: {expected_source!r}")

    # labels() reuses the original packet, full five-day preheat and V3 checks.
    labels = replay.labels(validator, events, bars)
    if not replay.valid(bars, start, end):
        raise ValueError("incomplete 15m coverage after native replay")
    label_by_event = {
        event_row["event"]: label for event_row, label in zip(events, labels)
    }
    if len(label_by_event) != len(events):
        raise ValueError("duplicate events in native replay result")

    image_records: list[dict[str, str]] = []
    output_paths: list[Path] = []
    event_by_id = {event_row["event"]: event_row for event_row in events}
    for row in rows:
        event_row = event_by_id.get(row["event"])
        if event_row is None:
            raise ValueError(f"unknown image event: {row['event']}")
        label = label_by_event[row["event"]]
        _verify_csv_row(row, event_row, label)
        if row["source"] != expected_source:
            raise ValueError(f"archived source mismatch for {row['event']}")
        path = (output_dir / row["image"]).resolve()
        if path.parent != output_dir:
            raise ValueError(f"image path escapes output directory: {row['image']}")
        image_records.append({**row, "path": str(path)})
        output_paths.append(path)

    packet = replay.packet(events, bars)
    packet["images"] = image_records
    return (symbol, event["week"]), packet, output_paths


def _start_renderer(exe: Path) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [str(exe)],
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        bufsize=1,
    )


def _send(
    process: subprocess.Popen[str],
    prepared: tuple[tuple[str, str], dict[str, Any], list[Path]],
) -> int:
    key, packet, paths = prepared
    if process.stdin is None or process.stdout is None:
        raise RuntimeError("renderer pipes were not opened")
    payload = json.dumps(packet, allow_nan=False, separators=(",", ":"))
    process.stdin.write(payload + "\n")
    process.stdin.flush()
    response = process.stdout.readline()
    if response.rstrip("\r\n") != "OK":
        code = process.poll()
        raise RuntimeError(
            f"renderer did not acknowledge {key}: {response.rstrip()!r}; exit={code}"
        )
    for path in paths:
        if not _valid_png(path):
            raise RuntimeError(f"renderer acknowledged an invalid PNG: {path}")
    return len(paths)


def _finish_renderer(process: subprocess.Popen[str], exe: Path) -> None:
    if process.stdin and not process.stdin.closed:
        process.stdin.close()
    if process.stdout is None:
        raise RuntimeError("renderer stdout was not opened")
    trailing = process.stdout.read()
    code = process.wait()
    if code != 0:
        raise subprocess.CalledProcessError(code, [str(exe)])
    if trailing.strip():
        raise RuntimeError(f"renderer printed unexpected extra output: {trailing!r}")


def _stop_renderer(process: subprocess.Popen[str]) -> None:
    if process.poll() is None:
        process.terminate()
    process.wait()
    if process.stdin and not process.stdin.closed:
        process.stdin.close()


def export(
    exe: Path, output_dir: Path, matches: list[str] | None = None
) -> dict[str, int]:
    exe = exe.expanduser().resolve()
    output_dir = output_dir.expanduser().resolve()
    if not exe.is_file() or not exe.stat().st_mode & 0o111:
        raise ValueError(f"renderer executable is missing or not executable: {exe}")
    output_dir.mkdir(parents=True, exist_ok=True)

    chart_rows = _load_rows()
    images = [row for row in chart_rows if row["image"]]
    if matches:
        images = [
            row
            for row in images
            if any(fragment in row["image"] for fragment in matches)
        ]
    pending = [row for row in images if not _valid_png(output_dir / row["image"])]
    skipped = len(images) - len(pending)
    if not pending:
        return {"selected": len(images), "skipped": skipped, "rendered": 0, "groups": 0}

    q, _, _ = m1a_missed.study()
    by_event = {event["event"]: event for event in q}
    archived_events = {row["event"] for row in chart_rows}
    if len(by_event) != len(q) or archived_events != set(by_event):
        raise ValueError(
            "charts.csv event set differs from the verified m1a_missed replay"
        )

    selected_groups: dict[tuple[str, str], list[dict[str, str]]] = {}
    for row in pending:
        event = by_event.get(row["event"])
        if (
            event is None
            or event["symbol"].split("-")[0] != row["symbol"]
            or event["week"] != row["week"]
        ):
            raise ValueError(f"charts.csv event key mismatch: {row['event']}")
        key = event["symbol"], event["week"]
        selected_groups.setdefault(key, []).append(row)

    all_groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for event in q:
        key = event["symbol"], event["week"]
        if key in selected_groups:
            all_groups.setdefault(key, []).append(event)
    if set(all_groups) != set(selected_groups):
        raise ValueError(
            "could not build all replay observations for selected chart groups"
        )

    sources: dict[tuple[str, str], str] = {}
    for key, rows in selected_groups.items():
        group_sources = {row["source"] for row in rows}
        if len(group_sources) != 1:
            raise ValueError(f"inconsistent archived sources in {key}: {group_sources}")
        sources[key] = group_sources.pop()

    local_symbols = sorted(
        {
            all_groups[key][0]["symbol"]
            for key, source in sources.items()
            if source == "local15"
        }
    )
    local = {symbol: replay.local_bars(symbol) for symbol in local_symbols}
    client = replay.audit.base.History()
    ordered_keys = sorted(selected_groups, key=lambda key: (key[1], key[0]))
    prepared_groups = 0
    rendered = 0
    next_progress = 20

    with tempfile.TemporaryDirectory(prefix="m1a-macos-export-") as temporary:
        validator = replay.compile_chart(Path(temporary))
        renderer = _start_renderer(exe)
        try:
            with ThreadPoolExecutor(max_workers=MAX_FETCH_WORKERS) as workers:
                futures = {}
                next_group = 0

                def submit_group(key: tuple[str, str]) -> None:
                    futures[
                        workers.submit(
                            _fetch_group,
                            events=all_groups[key],
                            rows=selected_groups[key],
                            expected_source=sources[key],
                            output_dir=output_dir,
                            validator=validator,
                            client=client,
                            local=local,
                        )
                    ] = key

                while next_group < min(MAX_FETCH_WORKERS, len(ordered_keys)):
                    submit_group(ordered_keys[next_group])
                    next_group += 1

                while futures:
                    done, _ = wait(futures, return_when=FIRST_COMPLETED)
                    for future in done:
                        key = futures.pop(future)
                        prepared = future.result()
                        prepared_groups += 1
                        rendered += _send(renderer, prepared)
                        if rendered >= next_progress:
                            print(
                                f"Rendered {rendered}/{len(pending)} images",
                                file=sys.stderr,
                                flush=True,
                            )
                            next_progress = (rendered // 20 + 1) * 20
                        if next_group < len(ordered_keys):
                            submit_group(ordered_keys[next_group])
                            next_group += 1
            _finish_renderer(renderer, exe)
        except BaseException:
            _stop_renderer(renderer)
            raise

    return {
        "selected": len(images),
        "skipped": skipped,
        "rendered": rendered,
        "groups": prepared_groups,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--exe", required=True, type=Path, help="macOS Spike renderer executable"
    )
    parser.add_argument(
        "--out", required=True, type=Path, help="directory for PNG output"
    )
    parser.add_argument(
        "--match",
        action="append",
        default=None,
        help="render filenames containing this substring; repeat for more substrings",
    )
    args = parser.parse_args()
    result = export(args.exe, args.out, args.match)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
