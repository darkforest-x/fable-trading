"""Build a headless renderer from the checked-out SpikeDesktop view and pinned V3 engine.

The temporary module exposes internal chart APIs to an offline client. It does
not start the terminal, open the workspace, or update the installed application.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path

from .. import playbook_build
from .m1a_replay import V3, sha

DESKTOP = playbook_build.CORE.parent
CLIENT = Path(__file__).with_name("radar") / "macos" / "main.swift"
MODULE = "SpikeChartArchive"


def replace_one(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Desktop export hook changed: {old}")
    return text.replace(old, new)


def build_module(directory: Path, *, family=False):
    directory.mkdir(parents=True, exist_ok=True)
    sources = []
    for path in sorted(DESKTOP.rglob("*.swift")):
        if path.name == "SpikeDesktopApp.swift":
            continue
        if path.name == "PlaybookModelV3Engine.swift":
            if sha(path) != V3:
                raise ValueError("The archived V3 engine has changed")
            # Same historical display cap removal as m1a_replay.compile_chart.
            body = replace_one(
                path.read_text(), "m1.longConfirmed.suffix(3)", "m1.longConfirmed"
            )
            if family:
                # As in radar.retest_clock for the original H1 parent, the
                # structure stays closed on the hour while 15m wicks advance.
                body = replace_one(
                    body,
                    "return closeSec <= lastClosedCloseTime + 1.0",
                    "return closeSec <= (cutoffTime ?? lastClosedCloseTime) + 1.0",
                )
                body = replace_one(
                    body, "m1.shortConfirmed.suffix(3)", "m1.shortConfirmed"
                )
        elif path.name == "DesktopCandleCanvas.swift":
            # AppKit events are not drawable in ImageRenderer. Leave both
            # production Canvas layers, axes, legend and HUD in their own view.
            body = path.read_text()
            a = body.index("                AppKitChartEventBridge(")
            b = body.index("                topLeftOverlayLegend(", a)
            body = body[:a] + body[b:]
        elif path.name == "DesktopCandleCanvas+PlaybookModelsV3.swift":
            # Avoid presenting historical signals as active orders or a live feed.
            body = replace_one(
                path.read_text(),
                r'Text("· \(stageShortCn)")',
                r'Text("· \(radar.rangeKey) 复盘")',
            )
        elif path.name == "DesktopChartModels.swift":
            # Reserve enough room for tiny-price badges without clipping.
            body = replace_one(
                path.read_text(),
                "static let rightAxisWidth: CGFloat = 72",
                "static var rightAxisWidth: CGFloat = 72",
            )
        elif path.name == "MonitorModels.swift":
            # The seven-place default can give adjacent PEPE ticks the same text.
            body = replace_one(
                path.read_text(),
                'if absVal >= 0.000001 { return String(format: "%.7f", value) }',
                'if absVal >= 0.000001 { return String(format: "%.9f", value) }',
            )
        else:
            sources.append(path)
            continue
        copy = directory / path.name
        copy.write_text(body)
        sources.append(copy)
    subprocess.run(
        [
            "xcrun",
            "swiftc",
            "-swift-version",
            "5",
            "-whole-module-optimization",
            "-Onone",
            "-module-name",
            MODULE,
            "-enable-testing",
            "-emit-library",
            "-emit-module",
            "-o",
            directory / f"lib{MODULE}.dylib",
            *sources,
        ],
        check=True,
        cwd=directory,
    )
    icons = directory / "coins"
    if not icons.exists():
        shutil.copytree(DESKTOP.parents[2] / "mobile/src/assets/coins", icons)


def build_client(directory: Path, *, family=False):
    exe = directory / "export"
    subprocess.run(
        [
            "xcrun",
            "swiftc",
            "-swift-version",
            "5",
            "-parse-as-library",
            "-I",
            directory,
            "-L",
            directory,
            "-l" + MODULE,
            "-Xlinker",
            "-rpath",
            "-Xlinker",
            "@executable_path",
            CLIENT.parent.parent / "m1_all/main.swift" if family else CLIENT,
            "-o",
            exe,
        ],
        check=True,
    )
    return exe


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--family", action="store_true")
    args = parser.parse_args()
    dest = args.directory.resolve()
    build_module(dest, family=args.family)
    print(build_client(dest, family=args.family))
