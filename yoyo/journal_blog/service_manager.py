"""Manage LaunchAgents for Spike Journal (static server, Cloudflare tunnel, scheduled rebuild)."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

TUNNEL_ID = "9ef8dd1e-fb88-41d3-83a4-a61ddb2f085f"
HOST = "blog.spikeok.com"
PORT = 8792

RUNTIME = Path.home() / "Library/Application Support/SpikeJournal/public"
CONFIG = RUNTIME / "cloudflared.json"
CREDENTIALS = RUNTIME / "tunnel-credentials.json"
LAUNCH_AGENTS = Path.home() / "Library/LaunchAgents"
REPO_ROOT = Path("/Users/zhangzc/fable-trading")
PYTHON_BIN = str(REPO_ROOT / ".venv/bin/python")

LABEL_SERVER = "com.spike.journal.server"
LABEL_TUNNEL = "com.spike.journal.cloudflared"
LABEL_REBUILD = "com.spike.journal.rebuild"


def _bootstrap_agent(label: str, doc: dict) -> None:
    domain = f"gui/{os.getuid()}"
    target = f"{domain}/{label}"
    plist_path = LAUNCH_AGENTS / f"{label}.plist"
    LAUNCH_AGENTS.mkdir(parents=True, exist_ok=True)
    plist_path.write_bytes(plistlib.dumps(doc))
    plist_path.chmod(0o600)

    loaded = subprocess.run(["launchctl", "print", target], capture_output=True).returncode == 0
    if loaded:
        subprocess.run(["launchctl", "bootout", target], check=False)
    subprocess.run(["launchctl", "bootstrap", domain, str(plist_path)], check=True)


def install_all(tunnel_id: str = TUNNEL_ID) -> None:
    binary = shutil.which("cloudflared") or "/opt/homebrew/bin/cloudflared"
    os.umask(0o077)
    RUNTIME.mkdir(parents=True, exist_ok=True, mode=0o700)
    if CREDENTIALS.exists():
        CREDENTIALS.chmod(0o600)

    config = {
        "tunnel": tunnel_id,
        "credentials-file": str(CREDENTIALS),
        "metrics": "127.0.0.1:0",
        "protocol": "http2",
        "edge-ip-version": "4",
        "loglevel": "info",
        "ingress": [
            {"hostname": HOST, "service": f"http://127.0.0.1:{PORT}"},
            {"service": "http_status:404"},
        ],
    }
    CONFIG.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    CONFIG.chmod(0o600)
    subprocess.run([binary, "tunnel", "--config", str(CONFIG), "ingress", "validate"], check=True)

    server_log = RUNTIME / "server.log"
    tunnel_log = RUNTIME / "connector.log"
    rebuild_log = RUNTIME / "rebuild_agent.log"
    for lg in (server_log, tunnel_log, rebuild_log):
        lg.touch(mode=0o600, exist_ok=True)
        lg.chmod(0o600)

    server_doc = {
        "Label": LABEL_SERVER,
        "ProgramArguments": [
            PYTHON_BIN,
            "-m",
            "yoyo.journal_blog.server",
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
        ],
        "EnvironmentVariables": {"PYTHONPATH": str(REPO_ROOT)},
        "WorkingDirectory": str(REPO_ROOT),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 10,
        "ProcessType": "Background",
        "StandardOutPath": str(server_log),
        "StandardErrorPath": str(server_log),
    }

    tunnel_doc = {
        "Label": LABEL_TUNNEL,
        "ProgramArguments": [
            binary,
            "tunnel",
            "--config",
            str(CONFIG),
            "--no-autoupdate",
            "run",
            tunnel_id,
        ],
        "WorkingDirectory": str(RUNTIME),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 15,
        "ProcessType": "Background",
        "StandardOutPath": str(tunnel_log),
        "StandardErrorPath": str(tunnel_log),
    }

    rebuild_doc = {
        "Label": LABEL_REBUILD,
        "ProgramArguments": [
            PYTHON_BIN,
            "-m",
            "yoyo.journal_blog.scheduled_rebuild",
        ],
        "EnvironmentVariables": {"PYTHONPATH": str(REPO_ROOT)},
        "WorkingDirectory": str(REPO_ROOT),
        "RunAtLoad": True,
        "StartCalendarInterval": [
            {"Hour": 8, "Minute": 5},
            {"Hour": 20, "Minute": 5},
        ],
        "ProcessType": "Background",
        "StandardOutPath": str(rebuild_log),
        "StandardErrorPath": str(rebuild_log),
    }

    _bootstrap_agent(LABEL_SERVER, server_doc)
    _bootstrap_agent(LABEL_TUNNEL, tunnel_doc)
    _bootstrap_agent(LABEL_REBUILD, rebuild_doc)
    print(f"Installed and started {LABEL_SERVER}, {LABEL_TUNNEL}, {LABEL_REBUILD} -> https://{HOST}")


def status_all() -> None:
    domain = f"gui/{os.getuid()}"
    for label in (LABEL_SERVER, LABEL_TUNNEL, LABEL_REBUILD):
        target = f"{domain}/{label}"
        r = subprocess.run(["launchctl", "print", target], capture_output=True, text=True)
        print(f"=== {label} (rc={r.returncode}) ===")
        for line in r.stdout.splitlines():
            if line.strip().startswith(("state = ", "pid = ", "last exit code = ")):
                print(" ", line.strip())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["install", "status"])
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("macOS only")
    if args.command == "install":
        install_all()
    else:
        status_all()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
