"""Contracts for the offline desktop renderer, without opening a terminal or a feed."""

import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image

from yoyo.research_workspace.spike_goal import m1a_macos_build as build
from yoyo.research_workspace.spike_goal import m1a_macos_export as export


def test_only_original_images_survive_the_receipt_check(monkeypatch, tmp_path):
    data = tmp_path / "charts.csv"
    receipt = tmp_path / "summary.json"
    monkeypatch.setattr(export, "CHARTS", data)
    monkeypatch.setattr(export, "SUMMARY", receipt)
    monkeypatch.setattr(export, "IMAGE_COUNT", 1)
    data.write_text(
        "event,symbol,week,source,image\n"
        "one,ETH,2026-04-06,local15,one.png\n"
        "two,ETH,2026-04-06,local15,\n"
    )
    receipt.write_text(json.dumps({"files": {"charts.csv": export.sha(data)}}))
    assert [r["image"] for r in export._load_rows() if r["image"]] == ["one.png"]
    data.write_text(data.read_text().replace("one.png", "two.png"))
    with pytest.raises(ValueError, match="receipt"):
        export._load_rows()


def test_reading_png_is_required_even_when_the_renderer_replies_ok(tmp_path):
    process = SimpleNamespace(stdin=io.StringIO(), stdout=io.StringIO("OK\n"))
    damaged = tmp_path / "partial.png"
    damaged.write_bytes(b"\x89PNG\r\n\x1a\n")
    packet = {"symbol": "ETH-USDT-SWAP", "images": [{"path": str(damaged)}]}
    with pytest.raises(RuntimeError, match="invalid PNG"):
        export._send(process, (("ETH", "2026-04-06"), packet, [damaged]))
    assert json.loads(process.stdin.getvalue()) == packet


def test_export_hook_rejects_missing_or_ambiguous_desktop_sources():
    assert build.replace_one("view", "view", "archive") == "archive"
    for changed in ("unrelated", "view view"):
        with pytest.raises(ValueError, match="hook changed"):
            build.replace_one(changed, "view", "archive")


def test_resume_does_not_accept_or_replace_an_old_panel_image(tmp_path):
    path = tmp_path / "existing.png"
    Image.new("RGB", (1975, 1310)).save(path)
    original = path.read_bytes()
    with pytest.raises(RuntimeError, match="use a new directory"):
        export._valid_png(path)
    assert path.read_bytes() == original
