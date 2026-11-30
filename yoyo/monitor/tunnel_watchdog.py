"""Recover the existing named tunnel from confirmed, sustained Cloudflare 1033.

Two 2026-10-26 incidents left cloudflared alive and locally ready while Cloudflare
reported no active connector. launchd KeepAlive cannot recover a living process.
Check actual public reachability independently of the monitor/market scan loop.
Only three consecutive 1033 responses with healthy local origin and gateway may
restart the exact existing connector job. DNS/timeout/403/502 failures never do.
Source: https://developers.cloudflare.com/support/troubleshooting/http-status-codes/
cloudflare-1xxx-errors/error-1033/
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import argparse
import fcntl
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request

from . import public_tunnel as gateway

LABEL = "com.spike.public-tunnel-health"
INTERVAL = 60
COOLDOWN = 600
# Brief proxy/TUN drops turn public probes into "unreachable" between real 1033s;
# hold the prior 1033 streak within this span without counting unreachable as a failure.
UNREACHABLE_GRACE = INTERVAL * 4.5
PROBE_TIMEOUT = 6
SERVICE = "spike Impulse Monitor"
_PRINT_LOCK = threading.Lock()

# Discipline app tunnel (owner 2026-11-08 “app报错了 今天好几次了 能稳定一点吗”): the same
# cloudflared silent-1033 failure hit discipline.spikeok.com, whose connector is a separate job.
# Same rule (3 confirmed 1033 with a healthy local origin, 10 min cooldown, 3/hour), and only the
# connector restarts — never the trading service. Opt-in: inert until the enable file exists.
DISCIPLINE_LABEL = "com.spike.discipline.cloudflared"
DISCIPLINE_RUNTIME = Path.home() / "Library/Application Support/SpikeDiscipline/public"
DISCIPLINE_URL = "https://discipline.spikeok.com/health"
DISCIPLINE_LOCAL = "http://127.0.0.1:8897/health"
DISCIPLINE_SERVICE = "spike-discipline"
DISCIPLINE_ENABLED = DISCIPLINE_RUNTIME / "tunnel-health.enabled"

# Journal blog tunnel (owner 2026-11-17): blog.spikeok.com uses the same proxy path and
# silently dropped into 1033 without a watchdog. Probe the small dynamic RSS feed.
JOURNAL_LABEL = "com.spike.journal.cloudflared"
JOURNAL_RUNTIME = Path.home() / "Library/Application Support/SpikeJournal/public"
JOURNAL_URL = "https://blog.spikeok.com/index.xml"
JOURNAL_LOCAL = "http://127.0.0.1:8792/index.xml"
JOURNAL_MARKER = "Spike Journal"


def probe(url, headers=None, service=SERVICE, marker=None):
    """Read a bounded response without system HTTP proxies or redirect following."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    request = urllib.request.Request(url, headers={
        "User-Agent": "SPIKE-Public-Health/1.0", "Cache-Control": "no-cache",
        **(headers or {})})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        try:
            response = opener.open(request, timeout=PROBE_TIMEOUT)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            body = response.read(65536).decode("utf-8", "replace")
            code = response.code
            cloudflare = (response.headers.get("Server", "").lower() == "cloudflare"
                          and bool(response.headers.get("CF-Ray")))
        if code == 200:
            if marker is not None:
                return "healthy" if marker in body else "http_200"
            try:
                payload = json.loads(body)
                if isinstance(payload, dict) and payload.get("service") == service:
                    return "healthy"
            except ValueError:
                pass
        # Both curl's plain-text page and Cloudflare's browser error template.
        if code == 530 and cloudflare and re.search(
            r"error\s+code\s*:\s*1033\b|\bError\s+1033\b|error-code[^>]*>\s*1033\b|\"error_code\"\s*:\s*1033\b",
            body, re.I,
        ):
            return "cloudflare_1033"
        return "http_" + str(code)
    except (OSError, ValueError):
        return "unreachable"


def decide(previous, now, identity, local, edge, public, installed):
    """Require consecutive real failures and bound all restart attempts."""
    same = previous.get("identity") == identity
    # Preserve future timestamps after a backwards clock adjustment: uncertainty
    # must delay another restart, not erase the cooldown/rate limit.
    attempts = [t for t in previous.get("attempts", [])
                if isinstance(t, (int, float)) and now - t < 3600]
    elapsed = now - previous.get("checked_at", 0)
    in_window = same and 0 < elapsed <= INTERVAL * 1.5
    last_1033_at = previous.get("last_1033_at")
    if not isinstance(last_1033_at, (int, float)) and previous.get("public") == "cloudflare_1033":
        last_1033_at = previous.get("checked_at", 0)
    streak_alive = (in_window and isinstance(last_1033_at, (int, float))
                    and 0 < now - last_1033_at <= UNREACHABLE_GRACE)

    candidate = installed and local == edge == "healthy" and public == "cloudflare_1033"
    transient_unreachable = installed and local == edge == "healthy" and public == "unreachable"

    if candidate:
        failures = (previous.get("failures", 0) + 1) if streak_alive else 1
        new_last_1033_at = now
    elif transient_unreachable and streak_alive and previous.get("failures", 0) > 0:
        failures = previous.get("failures", 0)
        new_last_1033_at = last_1033_at
    else:
        failures = 0
        new_last_1033_at = None

    action = "healthy" if public == "healthy" else "observe"
    if not installed:
        action = "connector_disabled"
    elif candidate and failures >= 3:
        if attempts and now - attempts[-1] < COOLDOWN:
            action = "cooldown"
        elif len(attempts) >= 3:
            action = "hourly_limit"
        else:
            action = "restart_connector"
            attempts.append(now)
            failures = 0
            new_last_1033_at = None
    result = dict(identity=identity, checked_at=now, local=local, gateway=edge,
                  public=public, failures=failures, attempts=attempts, action=action)
    if new_last_1033_at is not None:
        result["last_1033_at"] = new_last_1033_at
    return result


def restart_connector(label=None):
    # Never bootstrap a deliberately stopped job or touch the application worker.
    label = label or gateway.NAMED_LABEL
    if not gateway.installed(label):
        return "connector_disabled"
    try:
        result = subprocess.run(
            ["launchctl", "kickstart", "-k", gateway.target(label)],
            capture_output=True, timeout=25, check=False)
        return "requested" if result.returncode == 0 else "failed"
    except (OSError, subprocess.SubprocessError):
        return "failed"


def _emit_state(previous, state, target=None):
    if state["action"] != previous.get("action") or state["action"] == "restart_connector":
        payload = dict(state, target=target) if target else state
        with _PRINT_LOCK:
            print(json.dumps(payload), flush=True)


def check():
    from .named_tunnel import saved

    runtime = gateway.RUNTIME
    if not (runtime / "named-endpoint.json").exists():
        return {"action": "not_configured"}
    runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_fd = os.open(runtime / "tunnel-health.lock", os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(lock_fd, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"action": "already_checking"}
        endpoint = saved()
        state_path = runtime / "tunnel-health.json"
        previous = json.loads(state_path.read_text()) if state_path.exists() else {}
        installed = gateway.installed(gateway.NAMED_LABEL)
        local = edge = public = "not_checked"
        if installed:
            local = probe("http://127.0.0.1:8766/api/status")
            edge = probe(f"http://127.0.0.1:{gateway.PORT}/api/status", {
                "Host": gateway.fixed_host(endpoint["url"]), "X-Forwarded-Proto": "https"})
            public = probe(endpoint["url"] + "/api/status")
        state = decide(previous, time.time(), endpoint["url"] + "/" + endpoint["tunnel_id"],
                       local, edge, public, installed)
        # Record the attempt BEFORE the side effect; a timeout cannot cause a loop.
        gateway.private_write(state_path, json.dumps(state) + "\n")
        if state["action"] == "restart_connector":
            state["restart_result"] = restart_connector()
            gateway.private_write(state_path, json.dumps(state) + "\n")
        _emit_state(previous, state)
        return state


def _check_direct_tunnel(*, runtime, label, public_url, local_url, service=SERVICE, marker=None, target=None):
    """Shared health check and bounded connector restart for direct cloudflared tunnels."""
    config_path = runtime / "cloudflared.json"
    if not config_path.exists():
        return {"action": "not_configured"}
    lock_fd = os.open(runtime / "tunnel-health.lock", os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(lock_fd, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"action": "already_checking"}
        tunnel = str(json.loads(config_path.read_text()).get("tunnel") or "")
        state_path = runtime / "tunnel-health.json"
        previous = json.loads(state_path.read_text()) if state_path.exists() else {}
        installed = gateway.installed(label)
        local = public = "not_checked"
        if installed:
            if marker is not None:
                local = probe(local_url, marker=marker)
                public = probe(public_url, marker=marker)
            else:
                local = probe(local_url, service=service)
                public = probe(public_url, service=service)
        # No separate gateway: cloudflared forwards straight to the service, so the origin stands in.
        state = decide(previous, time.time(), public_url + "/" + tunnel, local, local, public, installed)
        gateway.private_write(state_path, json.dumps(state) + "\n")
        if state["action"] == "restart_connector":
            state["restart_result"] = restart_connector(label)
            gateway.private_write(state_path, json.dumps(state) + "\n")
        _emit_state(previous, state, target=target)
        return state


def check_discipline(runtime=None, enabled=None):
    """Discipline tunnel check; inert unless the owner-approved enable file exists."""
    runtime = runtime or DISCIPLINE_RUNTIME
    if not (enabled or DISCIPLINE_ENABLED).exists():
        return {"action": "discipline_not_enabled"}
    return _check_direct_tunnel(
        runtime=runtime,
        label=DISCIPLINE_LABEL,
        public_url=DISCIPLINE_URL,
        local_url=DISCIPLINE_LOCAL,
        service=DISCIPLINE_SERVICE,
        target="discipline",
    )


def check_journal(runtime=None):
    """Journal blog tunnel check; active whenever its connector configuration exists."""
    return _check_direct_tunnel(
        runtime=runtime or JOURNAL_RUNTIME,
        label=JOURNAL_LABEL,
        public_url=JOURNAL_URL,
        local_url=JOURNAL_LOCAL,
        marker=JOURNAL_MARKER,
        target="journal",
    )


def install():
    """Install a separate one-shot check; no changes to the connector or monitor."""
    from .named_tunnel import saved

    saved()  # Require a valid existing named endpoint before installing anything.
    path = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    config = dict(Label=LABEL,
                  ProgramArguments=[str(gateway.ROOT / ".venv/bin/python"), "-m",
                                    "yoyo.monitor.tunnel_watchdog", "check"],
                  WorkingDirectory=str(gateway.ROOT), StartInterval=INTERVAL,
                  RunAtLoad=True, ProcessType="Background", ExitTimeOut=10,
                  StandardOutPath=str(gateway.RUNTIME / (LABEL + ".log")),
                  StandardErrorPath=str(gateway.RUNTIME / (LABEL + ".log")))
    if path.exists() and plistlib.loads(path.read_bytes()) != config:
        raise RuntimeError("Existing tunnel health job differs; inspect before replacing")
    path.parent.mkdir(parents=True, exist_ok=True)
    gateway.private_write(path, plistlib.dumps(config))
    if not gateway.installed(LABEL):
        subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(path)],
                       check=True, capture_output=True, timeout=15)
    print("Tunnel health check installed: 60s interval, 3 confirmed failures, 10min cooldown")


def _read_state(path):
    return json.loads(path.read_text()) if path.exists() else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "install", "stop", "status", "enable-discipline", "disable-discipline"])
    action = parser.parse_args().action
    if action == "install":
        install()
    elif action == "stop":
        gateway.remove_job(LABEL)
    elif action == "status":
        print(json.dumps(dict(
            installed=gateway.installed(LABEL),
            last_check=_read_state(gateway.RUNTIME / "tunnel-health.json"),
            discipline=_read_state(DISCIPLINE_RUNTIME / "tunnel-health.json"),
            journal=_read_state(JOURNAL_RUNTIME / "tunnel-health.json"),
        )))
    elif action == "enable-discipline":
        gateway.private_write(DISCIPLINE_ENABLED, "owner-approved\n")
        print("Discipline tunnel recovery enabled (same 60s check job)")
    elif action == "disable-discipline":
        DISCIPLINE_ENABLED.unlink(missing_ok=True)
        print("Discipline tunnel recovery disabled")
    else:
        # Run each tunnel check concurrently so one proxy timeout does not stall the rest
        # past launchd's ExitTimeOut or delay the next 60s interval.
        checks = (check, check_discipline, check_journal)
        with ThreadPoolExecutor(max_workers=len(checks)) as pool:
            futures = {pool.submit(run): run.__name__ for run in checks}
            for future, name in futures.items():
                try:
                    future.result()
                except Exception as error:  # noqa: BLE001 - report and continue with the next tunnel
                    with _PRINT_LOCK:
                        print(json.dumps({"action": "check_error", "check": name, "error": type(error).__name__}), flush=True)


if __name__ == "__main__":
    main()
