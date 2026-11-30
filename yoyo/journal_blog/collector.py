"""Read-only OKX real positions-history collector for Spike Journal V4 (Full History).

Strictly reads real closed positions from OKX (`GET /api/v5/account/positions-history`)
with local incremental cache (`~/spike-journal/cache/okx_positions_history.json`),
covering the full available history (2025-06 through present, 3,000+ closed positions).

Never reads simulated paper databases; never executes any write request.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
import hashlib
import hmac
import json
from pathlib import Path
import stat
import time
from typing import Any
from urllib.parse import urlencode
import urllib.request

TZ_CN = timezone(timedelta(hours=8))

CLOSE_TYPE_LABELS = {
    "1": "分批平仓",
    "2": "全部平仓",
    "3": "强制平仓",
    "4": "强制减仓",
    "5": "ADL减仓",
}


def ms_to_dt(ms: int | float) -> datetime:
    return datetime.fromtimestamp(float(ms) / 1000.0, tz=TZ_CN)


def ms_to_date(ms: int | float) -> str:
    return ms_to_dt(ms).strftime("%Y-%m-%d")


def ms_to_str(ms: int | float, fmt: str = "%Y-%m-%d %H:%M") -> str:
    return ms_to_dt(ms).strftime(fmt)


def clean_symbol(sym: str) -> str:
    s = (sym or "").upper().replace("-SWAP", "")
    if s.endswith("USDT") and "-" not in s:
        s = s[:-4] + "-USDT"
    return s


def short_coin(sym: str) -> str:
    return clean_symbol(sym).replace("-USDT", "")


@dataclass
class TradeRecord:
    trade_id: str
    slug: str
    symbol: str
    raw_symbol: str
    side: int  # 1 long, -1 short
    leverage: float
    entry_ms: int
    exit_ms: int
    entry_price: float
    exit_price: float
    close_pos: float
    gross_pnl_u: float
    fee_u: float
    funding_u: float
    pnl_u: float  # realizedPnl (net USDT)
    pnl_ratio_pct: float  # pnlRatio * 100
    price_move_pct: float
    close_type: str
    close_type_cn: str
    mgn_mode: str = "cross"
    account: str = "master"
    account_label: str = "母账户"
    is_liquidation: bool = False
    liq_penalty_u: float = 0.0
    note: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def date(self) -> str:
        return ms_to_date(self.exit_ms)

    @property
    def month(self) -> str:
        return self.date[:7]

    @property
    def year(self) -> str:
        return self.date[:4]

    @property
    def coin(self) -> str:
        return short_coin(self.symbol)

    @property
    def side_cn(self) -> str:
        return "做多" if self.side > 0 else "做空"

    @property
    def side_short(self) -> str:
        return "多" if self.side > 0 else "空"

    @property
    def is_liq(self) -> bool:
        return self.is_liquidation or self.close_type in ("3", "4") or self.liq_penalty_u != 0.0

    @property
    def duration_str(self) -> str:
        sec = max(0, int((self.exit_ms - self.entry_ms) / 1000))
        if sec < 60:
            return f"{sec}s"
        mins = sec // 60
        if mins < 60:
            return f"{mins}m"
        hrs, rem_m = divmod(mins, 60)
        if hrs < 48:
            return f"{hrs}h {rem_m}m" if rem_m else f"{hrs}h"
        days, rem_h = divmod(hrs, 24)
        return f"{days}d {rem_h}h"


@dataclass
class DailyReviewRecord:
    date: str
    slug: str
    trades: list[TradeRecord]
    trade_count: int
    win_count: int
    loss_count: int
    win_rate: float
    gross_pnl_u: float
    total_fee_u: float
    total_funding_u: float
    net_pnl_u: float
    coins: list[str]
    featured_trades: list[TradeRecord]
    accounts: list[str] = field(default_factory=list)

    @property
    def month(self) -> str:
        return self.date[:7]


# OKX 实盘只读凭证（写死配置，母账户与子账户）
STATIC_OKX_ACCOUNTS: list[dict[str, str]] = [
    {
        "account_id": "master",
        "name": "均线密集",
        "key": "16c30aa1-b6fc-4bb1-948d-d2ba1ef0a030",
        "secret": "1172AAF8DBBAA86F54C460E63318E2AB",
        "passphrase": "Zzc12138.",
    },
    {
        "account_id": "hankz12138",
        "name": "hankz12138",
        "key": "d5b4e4e8-f50f-4f50-a0ec-7e75ef3deb26",
        "secret": "5C2010DF104D440CB8C79906FE1E326B",
        "passphrase": "Zzc12138.",
    },
]


def _okx_readonly_get(creds: dict[str, str], path: str, params: dict[str, str], time_offset: float = 0.0) -> list[dict[str, Any]]:
    """Pure read-only GET request to https://www.okx.com using stdlib urllib."""
    if not path.startswith("/api/v5/account/positions-history"):
        raise ValueError("Only read-only positions-history is permitted")
    req_path = path + ("?" + urlencode(params) if params else "")
    now = time.time() + time_offset
    ts = datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    msg = f"{ts}GET{req_path}"
    sig = base64.b64encode(
        hmac.new(creds["secret"].encode("utf-8"), msg.encode("utf-8"), hashlib.sha256).digest()
    ).decode("utf-8")
    req = urllib.request.Request(
        "https://www.okx.com" + req_path,
        method="GET",
        headers={
            "OK-ACCESS-KEY": creds["key"],
            "OK-ACCESS-SIGN": sig,
            "OK-ACCESS-PASSPHRASE": creds["passphrase"],
            "OK-ACCESS-TIMESTAMP": ts,
            "x-simulated-trading": "0",
            "Content-Type": "application/json",
            "User-Agent": "SpikeJournal/4.0",
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        body = json.loads(resp.read())
    if str(body.get("code")) != "0":
        raise RuntimeError(f"OKX API error: {body.get('code')}")
    return body.get("data", [])


def _sync_single_account(
    account_id: str,
    sub_cache_file: Path,
    creds: dict[str, str] | None = None,
    cred_path: Path | None = None,
    max_pages: int | None = None,
) -> list[dict[str, Any]]:
    """Fetch positions-history for a specific account using its credentials (static or file)."""
    existing: list[dict[str, Any]] = []
    if sub_cache_file.exists():
        try:
            existing = json.loads(sub_cache_file.read_text(encoding="utf-8"))
        except Exception:
            existing = []

    by_key: dict[str, dict[str, Any]] = {}
    for row in existing:
        k = f"{row.get('posId')}_{row.get('uTime')}_{row.get('instId')}"
        row["_account"] = account_id
        by_key[k] = row

    pages_to_fetch = max_pages if max_pages is not None else (100 if len(by_key) < 2000 else 3)

    active_creds: dict[str, str] | None = None
    if creds and creds.get("key") and creds.get("secret") and creds.get("passphrase"):
        active_creds = {
            "key": creds["key"],
            "secret": creds["secret"],
            "passphrase": creds["passphrase"],
        }
    elif cred_path and cred_path.is_file() and not cred_path.is_symlink() and not (stat.S_IMODE(cred_path.stat().st_mode) & 0o077):
        try:
            raw_cred = json.loads(cred_path.read_text(encoding="utf-8"))
            if raw_cred.get("environment") == "okx_live":
                active_creds = {
                    "key": raw_cred["key"],
                    "secret": raw_cred["secret"],
                    "passphrase": raw_cred["passphrase"],
                }
        except Exception:
            active_creds = None

    if active_creds:
        try:
            time_offset = 0.0
            try:
                with urllib.request.urlopen("https://www.okx.com/api/v5/public/time", timeout=5) as tr:
                    tdata = json.loads(tr.read())
                    time_offset = int(tdata["data"][0]["ts"]) / 1000.0 - time.time()
            except Exception:
                pass

            after: str | None = None
            for _ in range(pages_to_fetch):
                params = {"limit": "100"}
                if after:
                    params["after"] = after
                batch = _okx_readonly_get(active_creds, "/api/v5/account/positions-history", params, time_offset=time_offset)
                if not batch:
                    break
                new_in_batch = 0
                for r in batch:
                    k = f"{r.get('posId')}_{r.get('uTime')}_{r.get('instId')}"
                    r["_account"] = account_id
                    if k not in by_key:
                        new_in_batch += 1
                    by_key[k] = r
                if len(batch) < 100:
                    break
                if pages_to_fetch <= 5 and new_in_batch == 0:
                    break
                after = str(batch[-1].get("uTime") or "")
                if not after:
                    break
        except Exception:
            pass

    merged = sorted(by_key.values(), key=lambda x: int(x.get("uTime") or 0), reverse=True)
    if merged:
        sub_cache_file.parent.mkdir(parents=True, exist_ok=True)
        sub_cache_file.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return merged


def sync_okx_positions_history(
    cache_file: Path,
    discipline_dir: Path | None = None,
    max_pages: int | None = None,
) -> list[dict[str, Any]]:
    """Fetch real positions-history across Master and all Sub-accounts and merge into cache_file."""
    all_account_rows: list[dict[str, Any]] = []

    # 1. 优先使用写死配置的静态账户凭据（母账户与 hankz12138 子账户）
    for acc in STATIC_OKX_ACCOUNTS:
        acct_id = acc["account_id"]
        sub_cache = cache_file.parent / (
            "okx_positions_master.json" if acct_id == "master" else f"okx_positions_sub_{acct_id}.json"
        )
        creds = {
            "key": acc["key"],
            "secret": acc["secret"],
            "passphrase": acc["passphrase"],
        }
        rows = _sync_single_account(
            account_id=acct_id,
            sub_cache_file=sub_cache,
            creds=creds,
            max_pages=max_pages,
        )
        all_account_rows.extend(rows)

    # 2. 检查本地是否有额外新增的未写死子账户凭据
    discipline_dir = discipline_dir or (Path.home() / "Library/Application Support/SpikeDiscipline")
    if discipline_dir.exists():
        for sub_cred in sorted(discipline_dir.glob("okx-sub-*-credentials.json")):
            sub_name = sub_cred.name.replace("okx-sub-", "").replace("-credentials.json", "")
            if any(a["account_id"] == sub_name for a in STATIC_OKX_ACCOUNTS):
                continue
            sub_cache = cache_file.parent / f"okx_positions_sub_{sub_name}.json"
            sub_rows = _sync_single_account(
                account_id=sub_name,
                sub_cache_file=sub_cache,
                cred_path=sub_cred,
                max_pages=max_pages,
            )
            all_account_rows.extend(sub_rows)

    # 3. Merge & Deduplicate
    all_by_key: dict[str, dict[str, Any]] = {}
    for r in all_account_rows:
        acct = str(r.get("_account") or "master")
        k = f"{acct}_{r.get('posId')}_{r.get('uTime')}_{r.get('instId')}"
        all_by_key[k] = r

    merged = sorted(all_by_key.values(), key=lambda x: int(x.get("uTime") or 0), reverse=True)
    if merged:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return merged


def parse_okx_history_rows(
    raw_rows: list[dict[str, Any]],
    since_date: str = "",
) -> list[TradeRecord]:
    """Convert raw OKX positions-history dicts into clean TradeRecord objects."""
    from yoyo.journal_links import settlement_key

    trades: list[TradeRecord] = []
    for r in raw_rows:
        try:
            exit_ms = int(r["uTime"])
            entry_ms = int(r.get("cTime") or exit_ms)
            date_str = ms_to_date(exit_ms)
            if since_date and date_str < since_date:
                continue
            raw_sym = str(r.get("instId") or "")
            if not raw_sym:
                continue
            sym = clean_symbol(raw_sym)
            direction = str(r.get("direction") or "long").lower()
            side = 1 if direction == "long" else -1
            lev = float(r.get("lever") or 1.0)
            entry_px = float(r.get("openAvgPx") or 0.0)
            exit_px = float(r.get("closeAvgPx") or entry_px)
            close_pos = float(r.get("closeTotalPos") or 0.0)
            gross_pnl = float(r.get("pnl") or 0.0)
            fee_u = float(r.get("fee") or 0.0)
            funding_u = float(r.get("fundingFee") or 0.0)
            realized_pnl = float(r.get("realizedPnl") or (gross_pnl + fee_u + funding_u))
            pnl_ratio_pct = float(r.get("pnlRatio") or 0.0) * 100.0
            if entry_px > 0:
                price_move_pct = (exit_px - entry_px) / entry_px * 100.0 * side
            else:
                price_move_pct = 0.0
            ctype = str(r.get("type") or "2")
            ctype_cn = CLOSE_TYPE_LABELS.get(ctype, "平仓")
            liq_penalty = float(r.get("liqPenalty") or 0.0)
            is_liq = (ctype in ("3", "4")) or (liq_penalty != 0.0)
            acct = str(r.get("_account") or "master")
            acct_label = "母账户" if acct == "master" else f"子账户 · {acct}"
            short_hash = hashlib.sha1(f"{acct}_{r.get('posId')}_{exit_ms}_{raw_sym}".encode()).hexdigest()[:6]
            slug = f"{date_str}-{sym.lower()}-{short_hash}"
            trades.append(
                TradeRecord(
                    trade_id=f"okx-{short_hash}",
                    slug=slug,
                    symbol=sym,
                    raw_symbol=raw_sym,
                    side=side,
                    leverage=lev,
                    entry_ms=entry_ms,
                    exit_ms=exit_ms,
                    entry_price=entry_px,
                    exit_price=exit_px,
                    close_pos=close_pos,
                    gross_pnl_u=round(gross_pnl, 4),
                    fee_u=round(fee_u, 4),
                    funding_u=round(funding_u, 4),
                    pnl_u=round(realized_pnl, 4),
                    pnl_ratio_pct=round(pnl_ratio_pct, 2),
                    price_move_pct=round(price_move_pct, 2),
                    close_type=ctype,
                    close_type_cn=ctype_cn,
                    mgn_mode=str(r.get("mgnMode") or "cross"),
                    account=acct,
                    account_label=acct_label,
                    is_liquidation=is_liq,
                    liq_penalty_u=round(liq_penalty, 4),
                    extra={"journal_key": settlement_key(acct == "master", r.get("posId"), raw_sym,
                                                         r.get("direction"), exit_ms)},
                )
            )
        except Exception:
            continue

    trades.sort(key=lambda t: (t.exit_ms, t.trade_id))
    return trades


def build_daily_reviews(trades: list[TradeRecord]) -> list[DailyReviewRecord]:
    """Group real OKX trades by CN trading date (YYYY-MM-DD)."""
    by_date: dict[str, list[TradeRecord]] = {}
    for t in trades:
        by_date.setdefault(t.date, []).append(t)

    reviews: list[DailyReviewRecord] = []
    for d in sorted(by_date.keys()):
        day_trades = sorted(by_date[d], key=lambda x: x.exit_ms, reverse=True)
        wins = [x for x in day_trades if x.pnl_u > 0]
        losses = [x for x in day_trades if x.pnl_u <= 0]
        win_rate = (len(wins) / len(day_trades) * 100.0) if day_trades else 0.0
        gross = sum(x.gross_pnl_u for x in day_trades)
        fees = sum(x.fee_u for x in day_trades)
        funding = sum(x.funding_u for x in day_trades)
        net = sum(x.pnl_u for x in day_trades)

        coin_pnl: dict[str, float] = {}
        for x in day_trades:
            coin_pnl[x.coin] = coin_pnl.get(x.coin, 0.0) + abs(x.pnl_u)
        coins = [c for c, _ in sorted(coin_pnl.items(), key=lambda kv: kv[1], reverse=True)]

        sorted_by_impact = sorted(day_trades, key=lambda x: abs(x.pnl_u), reverse=True)
        featured: list[TradeRecord] = []
        seen_coins: set[str] = set()
        for x in sorted_by_impact:
            if x.coin not in seen_coins or len(featured) < 2:
                featured.append(x)
                seen_coins.add(x.coin)
            if len(featured) >= 3:
                break

        reviews.append(
            DailyReviewRecord(
                date=d,
                slug=f"{d}-real-review",
                trades=day_trades,
                trade_count=len(day_trades),
                win_count=len(wins),
                loss_count=len(losses),
                win_rate=round(win_rate, 1),
                gross_pnl_u=round(gross, 2),
                total_fee_u=round(fees, 2),
                total_funding_u=round(funding, 2),
                net_pnl_u=round(net, 2),
                coins=coins,
                featured_trades=featured,
                accounts=sorted(list(set(x.account for x in day_trades))),
            )
        )
    return reviews


def summarize_accounts(trades: list[TradeRecord]) -> list[dict[str, Any]]:
    """Generate account-level summary breakdown."""
    by_acct: dict[str, list[TradeRecord]] = {}
    for t in trades:
        by_acct.setdefault(t.account, []).append(t)

    order = ["master"] + sorted([a for a in by_acct.keys() if a != "master"])
    results = []
    for a in order:
        if a not in by_acct:
            continue
        ts = by_acct[a]
        label = "母账户 (均线密集)" if a == "master" else f"子账户 · {a}"
        wins = [x for x in ts if x.pnl_u > 0]
        liqs = [x for x in ts if x.is_liq]
        results.append({
            "account": a,
            "label": label,
            "count": len(ts),
            "net_pnl_u": round(sum(x.pnl_u for x in ts), 2),
            "win_rate": round(len(wins) / len(ts) * 100.0, 1) if ts else 0.0,
            "liq_count": len(liqs),
            "liq_pnl_u": round(sum(x.pnl_u for x in liqs), 2),
            "liq_penalty_u": round(sum(x.liq_penalty_u for x in liqs), 2),
        })
    return results


def collect_all(
    journal_root: Path | None = None,
    discipline_dir: Path | None = None,
    since_date: str = "",
) -> dict[str, Any]:
    """Collect full OKX positions-history and group into daily reviews + monthly/overall summaries."""
    root = journal_root or (Path.home() / "spike-journal")
    cache_file = root / "cache" / "okx_positions_history.json"
    raw_rows = sync_okx_positions_history(cache_file, discipline_dir=discipline_dir)
    trades = parse_okx_history_rows(raw_rows, since_date=since_date)
    daily_reviews = build_daily_reviews(trades)

    wins = [t for t in trades if t.pnl_u > 0]
    losses = [t for t in trades if t.pnl_u <= 0]
    total_net_pnl = round(sum(t.pnl_u for t in trades), 2)
    total_gross_pnl = round(sum(t.gross_pnl_u for t in trades), 2)
    total_fees = round(sum(t.fee_u + t.funding_u for t in trades), 2)
    win_rate = round((len(wins) / len(trades) * 100.0) if trades else 0.0, 1)

    # Monthly and yearly breakdown
    by_month: dict[str, list[TradeRecord]] = {}
    days_by_month: dict[str, set[str]] = {}
    by_year: dict[str, list[TradeRecord]] = {}
    days_by_year: dict[str, set[str]] = {}
    for t in trades:
        m = t.month
        y = t.date[:4]
        by_month.setdefault(m, []).append(t)
        days_by_month.setdefault(m, set()).add(t.date)
        by_year.setdefault(y, []).append(t)
        days_by_year.setdefault(y, set()).add(t.date)

    months_summary: dict[str, dict[str, Any]] = {}
    for m in sorted(by_month.keys(), reverse=True):
        m_trades = by_month[m]
        m_wins = sum(1 for x in m_trades if x.pnl_u > 0)
        m_losses = len(m_trades) - m_wins
        m_wr = round(m_wins / len(m_trades) * 100.0, 1) if m_trades else 0.0
        m_wins_pnl = [x.pnl_u for x in m_trades if x.pnl_u > 0]
        m_loss_pnl = [abs(x.pnl_u) for x in m_trades if x.pnl_u <= 0]
        m_avg_w = (sum(m_wins_pnl) / len(m_wins_pnl)) if m_wins_pnl else 0.0
        m_avg_l = (sum(m_loss_pnl) / len(m_loss_pnl)) if m_loss_pnl else 0.0
        m_pl_r = round(m_avg_w / m_avg_l, 2) if m_avg_l > 0 else 0.0
        m_liqs = [x for x in m_trades if x.is_liq]
        months_summary[m] = {
            "month": m,
            "year": m[:4],
            "total_trades": len(m_trades),
            "trading_days": len(days_by_month[m]),
            "win_count": m_wins,
            "loss_count": m_losses,
            "win_rate": m_wr,
            "pl_ratio": m_pl_r,
            "total_gross_pnl_u": round(sum(x.gross_pnl_u for x in m_trades), 2),
            "total_fee_u": round(sum(x.fee_u + x.funding_u for x in m_trades), 2),
            "total_net_pnl_u": round(sum(x.pnl_u for x in m_trades), 2),
            "total_liq_count": len(m_liqs),
            "total_liq_pnl_u": round(sum(x.pnl_u for x in m_liqs), 2),
            "total_liq_penalty_u": round(sum(x.liq_penalty_u for x in m_liqs), 2),
        }

    years_summary: dict[str, dict[str, Any]] = {}
    for y in sorted(by_year.keys(), reverse=True):
        y_trades = by_year[y]
        y_wins = sum(1 for x in y_trades if x.pnl_u > 0)
        y_losses = len(y_trades) - y_wins
        y_wr = round(y_wins / len(y_trades) * 100.0, 1) if y_trades else 0.0
        y_wins_pnl = [x.pnl_u for x in y_trades if x.pnl_u > 0]
        y_loss_pnl = [abs(x.pnl_u) for x in y_trades if x.pnl_u <= 0]
        y_avg_w = (sum(y_wins_pnl) / len(y_wins_pnl)) if y_wins_pnl else 0.0
        y_avg_l = (sum(y_loss_pnl) / len(y_loss_pnl)) if y_loss_pnl else 0.0
        y_pl_r = round(y_avg_w / y_avg_l, 2) if y_avg_l > 0 else 0.0
        y_liqs = [x for x in y_trades if x.is_liq]
        years_summary[y] = {
            "year": y,
            "total_trades": len(y_trades),
            "trading_days": len(days_by_year[y]),
            "win_count": y_wins,
            "loss_count": y_losses,
            "win_rate": y_wr,
            "pl_ratio": y_pl_r,
            "total_gross_pnl_u": round(sum(x.gross_pnl_u for x in y_trades), 2),
            "total_fee_u": round(sum(x.fee_u + x.funding_u for x in y_trades), 2),
            "total_net_pnl_u": round(sum(x.pnl_u for x in y_trades), 2),
            "total_liq_count": len(y_liqs),
            "total_liq_pnl_u": round(sum(x.pnl_u for x in y_liqs), 2),
            "total_liq_penalty_u": round(sum(x.liq_penalty_u for x in y_liqs), 2),
        }

    return {
        "trades": trades,
        "daily_reviews": daily_reviews,
        "months_summary": months_summary,
        "years_summary": years_summary,
        "accounts_summary": summarize_accounts(trades),
        "summary": {
            "since_date": daily_reviews[0].date if daily_reviews else "-",
            "total_trades": len(trades),
            "trading_days": len(daily_reviews),
            "win_count": len(wins),
            "loss_count": len(losses),
            "win_rate": win_rate,
            "pl_ratio": round((sum(t.pnl_u for t in wins) / len(wins)) / (abs(sum(t.pnl_u for t in losses)) / len(losses)), 2) if losses and wins else 0.0,
            "total_gross_pnl_u": total_gross_pnl,
            "total_fee_u": total_fees,
            "total_net_pnl_u": total_net_pnl,
            "total_liq_count": sum(1 for t in trades if t.is_liq),
            "total_liq_pnl_u": round(sum(t.pnl_u for t in trades if t.is_liq), 2),
            "total_liq_penalty_u": round(sum(t.liq_penalty_u for t in trades if t.is_liq), 2),
            "latest_date": daily_reviews[-1].date if daily_reviews else "-",
        },
    }
