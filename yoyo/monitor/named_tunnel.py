"""Persist an owner-authorized Cloudflare hostname without retiring a working fallback early.

Uses a locally managed tunnel and exact-host ingress to the existing Caddy gate.
Registration, DNS delegation and cloudflared login are external prerequisites;
this module never creates accounts, bypasses domain holds, or prints credentials.
Source: https://developers.cloudflare.com/tunnel/features/locally-managed-tunnels/create-local-tunnel/
"""
from __future__ import annotations

from ipaddress import IPv4Address, IPv4Network
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from uuid import UUID

from . import public_tunnel as gateway


# Both global pools published for Cloudflare Tunnel, not the website's A records.
# https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/configure-tunnels/tunnel-with-firewall/
EDGE_POOLS = (
    ("198.41.192", (167, 67, 57, 107, 27, 7, 227, 47, 37, 77)),
    ("198.41.200", (13, 193, 33, 233, 53, 63, 113, 73, 43, 23)),
)


def physical_ipv4(network_info):
    """Use macOS network order. Never bind to a VPN, a proxy fake IP or a stale DHCP lease."""
    for name in re.findall(r"^\s*(en\d+)\s+: flags\s+:", network_info, re.M):
        result = subprocess.run(["/usr/sbin/ipconfig", "getifaddr", name], capture_output=True,
                                text=True, timeout=3)
        if result.returncode:
            continue
        try:
            ip = IPv4Address(result.stdout.strip())
        except ValueError:
            continue
        if not (ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast
                or ip.is_reserved or ip in IPv4Network("198.18.0.0/15")):
            return str(ip)
    raise RuntimeError("Waiting for an active physical IPv4 interface")


def connector_command(binary, tunnel_id, *, bind=None):
    args = [binary, "tunnel", "--config", str(gateway.RUNTIME / "cloudflare-named.yml"),
            "--no-autoupdate", "--protocol", "http2", "--metrics", "127.0.0.1:0"]
    if bind is not None:
        args.extend(["--edge-bind-address", str(IPv4Address(bind)), "--edge-ip-version", "4"])
        # Addressing only the edge transport preserves cloudflared's TLS identity checks.
        for prefix, suffixes in EDGE_POOLS:
            for suffix in suffixes:
                args.extend(["--edge", f"{prefix}.{suffix}:7844"])
    return [*args, "run", str(UUID(tunnel_id))]


def connector_job(url, binary, tunnel_id):
    if url == "https://spikeok.com":
        return [str(gateway.ROOT / ".venv/bin/python"), "-m", "yoyo.monitor.named_tunnel",
                "--connect-market", binary, str(UUID(tunnel_id))]
    return connector_command(binary, tunnel_id)


def connect_market(binary, tunnel_id):
    # Resolve the current source address on each launchd start, including watchdog restarts.
    info = subprocess.check_output(["/usr/sbin/scutil", "--nwi"], timeout=5, text=True)
    args = connector_command(binary, tunnel_id, bind=physical_ipv4(info))
    os.execv(binary, args)


def saved():
    endpoint = json.loads((gateway.RUNTIME / "named-endpoint.json").read_text())
    gateway.fixed_host(endpoint["url"])
    UUID(endpoint["tunnel_id"])
    return endpoint


def config(url, tunnel_id, credentials_file):
    """Build YAML with exact-host routing; JSON quoting prevents YAML interpolation."""
    host = gateway.fixed_host(url)
    tunnel_id = str(UUID(tunnel_id))
    return (f"tunnel: {json.dumps(tunnel_id)}\n"
            f"credentials-file: {json.dumps(str(credentials_file))}\n"
            "ingress:\n"
            f"  - hostname: {json.dumps(host)}\n"
            f"    service: http://127.0.0.1:{gateway.PORT}\n"
            "  - service: http_status:404\n")


def start(url, tunnel_id, credentials_file):
    gateway.fixed_host(url)
    tunnel_id = str(UUID(tunnel_id))
    source = Path(credentials_file).expanduser().resolve()
    if source.is_relative_to(gateway.ROOT):
        raise ValueError("Tunnel credentials must be outside the repository")
    try:
        credentials = json.loads(source.read_text())
        valid = (str(UUID(credentials.get("TunnelID", ""))) == tunnel_id
                 and all(isinstance(credentials.get(k), str) and credentials[k]
                         for k in ("AccountTag", "TunnelSecret")))
    except (OSError, ValueError, AttributeError, TypeError):
        raise ValueError("Invalid or unreadable tunnel credentials") from None
    if not valid:
        raise ValueError("Tunnel credentials do not match the requested tunnel")
    previous = saved() if (gateway.RUNTIME / "named-endpoint.json").exists() else {}
    if previous and (previous["url"], previous["tunnel_id"]) != (url, tunnel_id):
        raise ValueError("A different named tunnel is already configured; inspect it before replacing")

    cloudflared = gateway.binary("cloudflared")
    gateway.RUNTIME.mkdir(parents=True, exist_ok=True, mode=0o700)
    gateway.RUNTIME.chmod(0o700)
    private_credentials = gateway.RUNTIME / f"cloudflare-{tunnel_id}.json"
    gateway.private_write(private_credentials, json.dumps(credentials) + "\n")
    tunnel_config = gateway.RUNTIME / "cloudflare-named.yml"
    candidate = gateway.RUNTIME / "cloudflare-named.candidate.yml"
    gateway.private_write(candidate, config(url, tunnel_id, private_credentials))
    result = subprocess.run([cloudflared, "tunnel", "--config", str(candidate), "ingress", "validate"],
                            capture_output=True, timeout=15)
    if result.returncode:
        candidate.unlink(missing_ok=True)
        raise RuntimeError("Cloudflare ingress validation failed; existing services retained")
    candidate.replace(tunnel_config)
    old_url = gateway.saved_fixed_url()
    gateway.start_gateway(public_url=url, additional_public_urls=(old_url,) if old_url else ())
    gateway.start_job(gateway.NAMED_LABEL, connector_job(url, cloudflared, tunnel_id))
    endpoint = {**previous, "provider": "cloudflare_named", "url": url,
                "tunnel_id": tunnel_id, "credentials_file": str(private_credentials)}
    gateway.private_write(gateway.RUNTIME / "named-endpoint.json", json.dumps(endpoint) + "\n")
    reachable = gateway.public_ready(url)
    if reachable:
        endpoint.setdefault("activated_at_ms", int(time.time() * 1000))
        gateway.private_write(gateway.RUNTIME / "named-endpoint.json", json.dumps(endpoint) + "\n")
        gateway.private_write(gateway.RUNTIME / "fixed-endpoint.json",
                              json.dumps({"provider": "cloudflare_named", "url": url}) + "\n")
        # Do not retire either fallback until the real public hostname serves the app.
        for label in (gateway.LABELS[1], gateway.FIXED_LABEL):
            gateway.remove_job(label)
        gateway.private_write(gateway.RUNTIME / "access.txt",
            f"SPIKE 固定公网入口（免登录）\n地址：{url}/#market?tab=overview\n"
            "Cloudflare 正式隧道；重连后地址不变。Mac 登录后自动启动；Mac 和网络必须在线。\n"
            "持有链接即可访问原工作台；原网关访问规则保留。\n"
            "查看/恢复：.venv/bin/python -m yoyo.monitor.public_tunnel status 或 start\n")
    return status(reachable=reachable)


def start_saved():
    endpoint = saved()
    return start(endpoint["url"], endpoint["tunnel_id"], endpoint["credentials_file"])


def status(services=None, reachable=None):
    endpoint = saved()
    if services is None:
        services = {label: gateway.installed(label)
                    for label in (*gateway.LABELS, gateway.FIXED_LABEL, gateway.NAMED_LABEL)}
    if reachable is None:
        reachable = gateway.public_ready(endpoint["url"]) if services[gateway.NAMED_LABEL] else False
    return dict(services=services, gateway_ready=gateway.gateway_ready() if services[gateway.LABELS[0]] else False,
                access_mode="no_login", provider="cloudflare_named", url=endpoint["url"],
                public_ready=reachable, pending_activation=not bool(endpoint.get("activated_at_ms")),
                access_file=str(gateway.RUNTIME / "access.txt"),
                note="Persistent hostname; public_ready probes this Mac's network path. Mac and network must remain online")


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] != "--connect-market":
        raise SystemExit("Expected --connect-market CLOUDFLARED TUNNEL_ID")
    connect_market(sys.argv[2], sys.argv[3])
