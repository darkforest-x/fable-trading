"""Static HTML site builder for Spike Journal V4 (Full History + TradingView Lightweight Charts).

Implements:
- Full 3,000+ real OKX positions-history archive (2025-06 through present) with dynamic month filter bar
- Interactive TradingView Lightweight Charts v4 candlestick workbench on every daily review page:
  * Click ANY historical trade row to load its real OKX historical candles on the chart
  * Switch timeframes (`auto`, `1m`, `5m`, `15m`, `1H`, `4H`)
  * Real-time crosshair OHLC + change% + EMA20/EMA60 readout bar
  * Entry & Exit PriceLines + Buy/Sell arrow SeriesMarkers + Volume histogram
  * Seamless Light/Dark theme synchronization
"""
from __future__ import annotations

import html
import json
from pathlib import Path
import re
import shutil
from typing import Any

from .charts import fmt_px
from .article_design import ensure_article_stylesheet, render_article_design
from .home_design import render_home_design
from .models_page import build_models_page
from .practice_page import build_practice_page
from .collector import DailyReviewRecord, TradeRecord, ms_to_str


def _esc(val: Any) -> str:
    return html.escape(str(val or ""))


def _pnl_cls(val: float) -> str:
    if val > 1e-6:
        return "text-profit"
    if val < -1e-6:
        return "text-loss"
    return "text-muted"


def _simple_md_to_html(md_text: str) -> str:
    blocks = []
    for raw_para in re.split(r"\n\s*\n", md_text.strip()):
        p = raw_para.strip()
        if not p or p.startswith("<!--"):
            continue
        if p.startswith("### "):
            blocks.append(f'<h3 class="text-base font-semibold mt-6 mb-2">{_esc(p[4:])}</h3>')
        elif p.startswith("## "):
            blocks.append(f'<h2 class="text-lg font-semibold mt-8 mb-3">{_esc(p[3:])}</h2>')
        elif p.startswith("> "):
            quote_lines = [ln.lstrip("> ").strip() for ln in p.splitlines()]
            blocks.append(
                f'<blockquote class="pl-4 border-l-2 border-blue-500/60 text-secondary italic my-4">{"<br/>".join(_esc(x) for x in quote_lines)}</blockquote>'
            )
        elif all(ln.strip().startswith("- ") for ln in p.splitlines()):
            items = "".join(
                f'<li class="leading-relaxed">{_esc(ln.strip()[2:])}</li>' for ln in p.splitlines()
            )
            blocks.append(f'<ul class="list-disc pl-5 space-y-1.5 my-3 text-secondary">{items}</ul>')
        else:
            escaped = _esc(p).replace("\n", "<br/>")
            blocks.append(f'<p class="leading-relaxed text-secondary my-3">{escaped}</p>')
    return "\n".join(blocks)


def ensure_vendor_assets(dist_dir: Path) -> None:
    vendor_src = Path(__file__).resolve().parent / "vendor" / "lightweight-charts.standalone.production.js"
    vendor_dst = dist_dir / "vendor" / "lightweight-charts.standalone.production.js"
    vendor_dst.parent.mkdir(parents=True, exist_ok=True)
    if vendor_src.exists():
        shutil.copy2(vendor_src, vendor_dst)


def render_shell(title: str, body_html: str, extra_head: str = "", *, header_link: str = "") -> str:
    return f"""<!DOCTYPE html>
<html class="scroll-smooth" lang="zh-CN">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
  <title>{_esc(title)} · Spike Journal</title>
  <link rel="alternate" type="application/rss+xml" title="Spike Journal RSS" href="/index.xml"/>
  <script>
    (function() {{
      try {{
        var qp = new URLSearchParams(location.search).get('theme');
        var saved = qp || localStorage.getItem('spike-theme');
        if (saved === 'dark') document.documentElement.classList.add('dark');
        if (localStorage.getItem('spike-sidebar-collapsed') === '1') {{
          document.documentElement.classList.add('sidebar-init-collapsed');
        }}
      }} catch (e) {{}}
    }})();
  </script>
  <link rel="preconnect" href="https://fonts.googleapis.com"/>
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin/>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&family=Noto+Sans+SC:wght@400;500;600;700&display=swap" rel="stylesheet"/>
  <script src="https://cdn.tailwindcss.com"></script>
  {extra_head}
  <style>
    :root {{
      --bg-page: #FAFAFA;
      --bg-card: #FFFFFF;
      --bg-elevated: #F4F4F5;
      --bg-hover: rgba(0, 0, 0, 0.028);
      --bg-active-row: rgba(37, 99, 235, 0.06);
      --bg-header: rgba(250, 250, 250, 0.86);
      --text-primary: #09090B;
      --text-secondary: #52525B;
      --text-muted: #71717A;
      --border-subtle: rgba(0, 0, 0, 0.07);
      --border-strong: rgba(0, 0, 0, 0.14);
      --color-profit: #059669;
      --color-profit-bg: rgba(5, 150, 105, 0.08);
      --color-loss: #E11D48;
      --color-loss-bg: rgba(225, 29, 72, 0.08);
      --color-accent: #2563EB;
      --shadow-card: 0 1px 2px rgba(0, 0, 0, 0.03);
      --chart-bg: #FFFFFF;
      --chart-grid: rgba(0, 0, 0, 0.045);
      --chart-text: #71717A;
    }}
    html.dark {{
      --bg-page: #09090B;
      --bg-card: #121215;
      --bg-elevated: #1C1C21;
      --bg-hover: rgba(255, 255, 255, 0.038);
      --bg-active-row: rgba(59, 130, 246, 0.12);
      --bg-header: rgba(9, 9, 11, 0.86);
      --text-primary: #FAFAFA;
      --text-secondary: #A1A1AA;
      --text-muted: #71717A;
      --border-subtle: rgba(255, 255, 255, 0.07);
      --border-strong: rgba(255, 255, 255, 0.15);
      --color-profit: #10B981;
      --color-profit-bg: rgba(16, 185, 129, 0.12);
      --color-loss: #F43F5E;
      --color-loss-bg: rgba(244, 63, 94, 0.12);
      --color-accent: #3B82F6;
      --shadow-card: 0 1px 3px rgba(0, 0, 0, 0.35);
      --chart-bg: #121215;
      --chart-grid: rgba(255, 255, 255, 0.05);
      --chart-text: #8E8E98;
    }}
    body {{
      background-color: var(--bg-page);
      color: var(--text-primary);
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'PingFang SC', 'Noto Sans SC', sans-serif;
      -webkit-font-smoothing: antialiased;
      transition: background-color 0.2s ease, color 0.2s ease;
    }}
    .font-mono-num {{
      font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
      font-variant-numeric: tabular-nums;
    }}
    .surface-card {{
      background-color: var(--bg-card);
      border: 1px solid var(--border-subtle);
      border-radius: 12px;
      box-shadow: var(--shadow-card);
      transition: border-color 0.18s ease, background-color 0.18s ease;
    }}
    .text-secondary {{ color: var(--text-secondary); }}
    .text-muted {{ color: var(--text-muted); }}
    .text-profit {{ color: var(--color-profit); }}
    .text-loss {{ color: var(--color-loss); }}
    .tag-pill {{
      display: inline-flex;
      align-items: center;
      padding: 2px 8px;
      border-radius: 6px;
      font-size: 11px;
      font-weight: 500;
      background-color: var(--bg-elevated);
      color: var(--text-secondary);
      white-space: nowrap;
    }}
    .tag-pill-review {{
      background-color: rgba(37, 99, 235, 0.08);
      color: var(--color-accent);
    }}
    .filter-tab {{
      padding: 4px 10px;
      border-radius: 7px;
      font-size: 12px;
      font-weight: 500;
      color: var(--text-secondary);
      transition: all 0.15s ease;
      cursor: pointer;
      white-space: nowrap;
    }}
    .filter-tab:hover {{
      color: var(--text-primary);
      background-color: var(--bg-hover);
    }}
    .filter-tab-active {{
      background-color: var(--bg-card);
      color: var(--text-primary);
      box-shadow: 0 1px 2px rgba(0, 0, 0, 0.06);
      border: 1px solid var(--border-subtle);
    }}
    .stream-row {{
      border-bottom: 1px solid var(--border-subtle);
      transition: background-color 0.15s ease;
    }}
    .stream-row:last-child {{ border-bottom: none; }}
    .stream-row:hover {{ background-color: var(--bg-hover); }}
    .trade-row {{
      cursor: pointer;
      border-left: 3px solid transparent;
      transition: background-color 0.15s ease, border-color 0.15s ease;
    }}
    .trade-row:hover {{
      background-color: var(--bg-hover);
    }}
    .trade-row-active {{
      background-color: var(--bg-active-row) !important;
      border-left-color: var(--color-accent) !important;
    }}
    @keyframes fadeUp {{
      from {{ opacity: 0; transform: translateY(6px); }}
      to {{ opacity: 1; transform: translateY(0); }}
    }}
    .animate-in {{
      animation: fadeUp 0.25s cubic-bezier(0.16, 1, 0.3, 1) both;
    }}
    #iconSun {{ display: none; }}
    #iconMoon {{ display: block; }}
    html.dark #iconSun {{ display: block; }}
    html.dark #iconMoon {{ display: none; }}
    /* 侧边栏折叠与复盘列表居中布局 */
    #homeLayout.sidebar-collapsed #homeSidebar,
    html.sidebar-init-collapsed #homeLayout #homeSidebar {{
      display: none !important;
    }}
    #homeLayout.sidebar-collapsed #mainStreamCol,
    html.sidebar-init-collapsed #homeLayout #mainStreamCol {{
      max-width: 820px;
      margin-left: auto;
      margin-right: auto;
    }}
  </style>
</head>
<body class="min-h-screen flex flex-col overflow-x-hidden selection:bg-blue-500/20">
  <header class="sticky top-0 z-40 h-14 backdrop-blur-md border-b" style="background-color: var(--bg-header); border-color: var(--border-subtle);">
    <div class="max-w-[1140px] mx-auto h-full px-4 sm:px-6 flex items-center justify-between gap-3">
      <a href="/" class="flex items-center gap-2.5 group">
        <span class="w-2 h-2 rounded-full bg-emerald-500"></span>
        <span class="font-semibold text-[15px] tracking-tight">Spike Journal</span>
        <span class="text-xs text-muted hidden sm:inline">· 实盘交易手记</span>
      </a>
      <div class="flex items-center gap-2">
        {header_link}<button id="syncNowBtn" type="button" title="从 OKX 同步最新实盘交割单并更新" aria-label="同步最新实盘数据" class="h-8 w-8 rounded-lg border flex items-center justify-center text-muted hover:text-current transition-colors relative" style="border-color: var(--border-subtle); background-color: var(--bg-card);">
          <svg id="iconSync" class="w-3.5 h-3.5 transition-transform duration-500" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24"><path d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/></svg>
        </button>
        <button id="openSearchBtn" type="button" class="h-8 px-2.5 rounded-lg border text-xs text-muted hover:text-current flex items-center gap-1.5 transition-colors" style="border-color: var(--border-subtle); background-color: var(--bg-card);">
          <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
          <span class="hidden sm:inline">搜索</span>
          <kbd class="font-mono-num text-[10px] px-1 py-0.5 rounded" style="background-color: var(--bg-elevated);">⌘K</kbd>
        </button>
        <button id="themeToggleBtn" type="button" aria-label="切换浅色/暗色主题" class="h-8 w-8 rounded-lg border flex items-center justify-center text-muted hover:text-current transition-colors" style="border-color: var(--border-subtle); background-color: var(--bg-card);">
          <svg id="iconSun" class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32l1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32l1.41-1.41"/></svg>
          <svg id="iconMoon" class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24"><path d="M21 12.79A9 9 0 1111.21 3 7 7 0 0021 12.79z"/></svg>
        </button>
      </div>
    </div>
  </header>

  <main class="flex-1 min-w-0 max-w-[1140px] w-full mx-auto px-4 sm:px-6 py-6 sm:py-8">
    {body_html}
  </main>

  <footer class="border-t py-6 mt-12 text-xs text-muted" style="border-color: var(--border-subtle);">
    <div class="max-w-[1140px] mx-auto px-4 sm:px-6 flex flex-col sm:flex-row items-center justify-between gap-2">
      <div>Spike Journal · OKX 实盘交割复盘与交易手记</div>
      <div class="flex items-center gap-4 font-mono-num">
        <a href="/index.xml" class="hover:underline">RSS</a>
        <span>TradingView Lightweight Charts™ · 只读同步自 OKX</span>
      </div>
    </div>
  </footer>

  <!-- Search Modal -->
  <div id="searchModal" class="fixed inset-0 z-50 hidden items-start justify-center pt-20 px-4" style="background-color: rgba(0,0,0,0.45); backdrop-filter: blur(4px);">
    <div class="surface-card w-full max-w-lg overflow-hidden shadow-2xl">
      <div class="p-3 border-b flex items-center gap-2.5" style="border-color: var(--border-subtle);">
        <svg class="w-4 h-4 text-muted" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
        <input id="searchInput" type="text" placeholder="搜索历史日期（如 2026-05 / 2025-10）、币种（如 ETH / ZEC / BTC）..." class="w-full bg-transparent text-sm outline-none"/>
        <button id="closeSearchBtn" class="text-xs text-muted px-1.5 py-0.5 rounded hover:bg-zinc-500/10">ESC</button>
      </div>
      <div id="searchResults" class="max-h-96 overflow-y-auto divide-y" style="border-color: var(--border-subtle);"></div>
    </div>
  </div>

  <script>
    (function() {{
      var btn = document.getElementById('themeToggleBtn');
      if (btn) {{
        btn.addEventListener('click', function() {{
          var isDark = document.documentElement.classList.toggle('dark');
          try {{ localStorage.setItem('spike-theme', isDark ? 'dark' : 'light'); }} catch (e) {{}}
          window.dispatchEvent(new CustomEvent('spike-theme-change', {{ detail: {{ dark: isDark }} }}));
        }});
      }}
      var syncBtn = document.getElementById('syncNowBtn');
      var iconSync = document.getElementById('iconSync');
      if (syncBtn && iconSync) {{
        syncBtn.addEventListener('click', function() {{
          if (syncBtn.disabled) return;
          syncBtn.disabled = true;
          syncBtn.classList.add('opacity-70');
          iconSync.classList.add('animate-spin');
          syncBtn.setAttribute('title', '正在从 OKX 同步最新实盘交割单并重新渲染...');
          fetch('/api/sync', {{ method: 'POST' }})
            .then(function(res) {{ return res.json(); }})
            .then(function(data) {{
              if (data.status === 'ok') {{
                syncBtn.setAttribute('title', '同步完成！正在刷新页面...');
                setTimeout(function() {{
                  window.location.reload();
                }}, 600);
              }} else if (data.status === 'busy') {{
                alert('系统已有同步任务正在进行中，请稍候');
                syncBtn.disabled = false;
                syncBtn.classList.remove('opacity-70');
                iconSync.classList.remove('animate-spin');
                syncBtn.setAttribute('title', '从 OKX 同步最新实盘交割单并更新');
              }} else {{
                alert('同步失败: ' + (data.message || '未知错误'));
                syncBtn.disabled = false;
                syncBtn.classList.remove('opacity-70');
                iconSync.classList.remove('animate-spin');
                syncBtn.setAttribute('title', '从 OKX 同步最新实盘交割单并更新');
              }}
            }})
            .catch(function(err) {{
              alert('网络异常: ' + err);
              syncBtn.disabled = false;
              syncBtn.classList.remove('opacity-70');
              iconSync.classList.remove('animate-spin');
              syncBtn.setAttribute('title', '从 OKX 同步最新实盘交割单并更新');
            }});
        }});
      }}
      var modal = document.getElementById('searchModal');
      var openBtn = document.getElementById('openSearchBtn');
      var closeBtn = document.getElementById('closeSearchBtn');
      var input = document.getElementById('searchInput');
      var results = document.getElementById('searchResults');
      var searchData = null;

      function openSearch() {{
        modal.classList.remove('hidden');
        modal.classList.add('flex');
        input.focus();
        if (!searchData) {{
          fetch('/search.json').then(r => r.json()).then(d => {{ searchData = d; renderResults(''); }}).catch(() => {{}});
        }}
      }}
      function closeSearch() {{
        modal.classList.add('hidden');
        modal.classList.remove('flex');
      }}
      function renderResults(q) {{
        if (!searchData) return;
        var kw = (q || '').trim().toLowerCase();
        var items = searchData.filter(x => !kw || (x.title + ' ' + x.summary + ' ' + x.date + ' ' + x.tag).toLowerCase().includes(kw)).slice(0, 25);
        if (!items.length) {{
          results.innerHTML = '<div class="p-6 text-center text-xs text-muted">无匹配记录</div>';
          return;
        }}
        results.innerHTML = items.map(x => (
          '<a href="' + x.url + '" class="block px-4 py-3 hover:bg-zinc-500/5 transition-colors">' +
            '<div class="flex items-center justify-between gap-2">' +
              '<span class="text-xs font-mono-num text-muted">' + x.date + ' · ' + x.tag + '</span>' +
              '<span class="text-xs font-mono-num ' + (x.pnl_u >= 0 ? 'text-profit' : 'text-loss') + '">' + (x.pnl_u !== null ? ((x.pnl_u >= 0 ? '+' : '') + x.pnl_u.toFixed(2) + ' U') : '') + '</span>' +
            '</div>' +
            '<div class="text-sm font-medium mt-0.5">' + x.title + '</div>' +
            '<div class="text-xs text-muted truncate mt-0.5">' + x.summary + '</div>' +
          '</a>'
        )).join('');
      }}
      if (openBtn) openBtn.addEventListener('click', openSearch);
      if (closeBtn) closeBtn.addEventListener('click', closeSearch);
      if (modal) modal.addEventListener('click', function(e) {{ if (e.target === modal) closeSearch(); }});
      if (input) input.addEventListener('input', function(e) {{ renderResults(e.target.value); }});
      document.addEventListener('keydown', function(e) {{
        if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {{ e.preventDefault(); openSearch(); }}
        if (e.key === 'Escape') closeSearch();
      }});
    }})();
  </script>
</body>
</html>"""


def build_home_page(
    dist_dir: Path,
    all_posts: list[dict[str, Any]],
    summary: dict[str, Any],
    months_summary: dict[str, dict[str, Any]],
    years_summary: dict[str, dict[str, Any]] | None = None,
    accounts_summary: list[dict[str, Any]] | None = None,
    trades: list[TradeRecord] | None = None,
) -> None:
    years_summary = years_summary or {}
    accounts_summary = accounts_summary or []
    review_cnt = sum(1 for p in all_posts if p["tag_key"] == "review")
    deep_cnt = sum(1 for p in all_posts if p["tag_key"] == "deepdive")
    essay_cnt = sum(1 for p in all_posts if p["tag_key"] == "essay")

    account_options = [f'<option value="all">全部账户 ({summary["total_trades"]}笔)</option>']
    for astat in accounts_summary:
        acct_id = astat["account"]
        pnl = float(astat["net_pnl_u"])
        account_options.append(
            f'<option value="{_esc(acct_id)}">{_esc(astat["label"])} ({astat["count"]}笔, {pnl:+.0f}U)</option>'
        )
    account_select_html = "\n".join(account_options)

    period_options = ['<option value="all">全部时间 (2024~2026)</option>']
    for y in ["2026", "2025", "2024"]:
        if y in years_summary:
            ystat = years_summary[y]
            ypnl = float(ystat["total_net_pnl_u"])
            period_options.append(f'<optgroup label="—— {y} 年度 ——">')
            period_options.append(f'<option value="y:{y}">{y} 全年汇总 ({ystat["total_trades"]}笔, {ypnl:+.0f}U)</option>')
            for m in sorted([k for k in months_summary.keys() if k.startswith(f"{y}-")], reverse=True):
                mstat = months_summary[m]
                mpnl = float(mstat["total_net_pnl_u"])
                period_options.append(f'<option value="m:{m}">{m} ({mstat["total_trades"]}笔, {mpnl:+.0f}U)</option>')
            period_options.append('</optgroup>')
    period_select_html = "\n".join(period_options)

    rows_html = []
    for p in all_posts:
        tag_cls = "tag-pill tag-pill-review" if p["tag_key"] == "review" else "tag-pill"
        pnl_val = p.get("pnl_u")
        if pnl_val is not None:
            pnl_html = (
                f'<span class="font-mono-num text-sm font-semibold whitespace-nowrap {_pnl_cls(pnl_val)}">'
                f'{pnl_val:+.2f} U</span>'
            )
        else:
            pnl_html = '<span class="font-mono-num text-xs text-muted whitespace-nowrap">手记</span>'

        month_str = p["date"][:7]
        year_str = p["date"][:4]
        accts_list = p.get("accounts", ["master"])
        accts_json = _esc(json.dumps(accts_list))

        acct_badges = []
        if "master" in accts_list:
            acct_badges.append('<span class="text-[10px] px-1.5 py-0.2 rounded font-mono bg-zinc-500/10 text-muted">母</span>')
        for acct_item in accts_list:
            if acct_item != "master":
                acct_badges.append(f'<span class="text-[10px] px-1.5 py-0.2 rounded font-mono bg-purple-500/10 text-purple-600 dark:text-purple-400 font-medium">子·{_esc(acct_item)}</span>')
        badges_html = " ".join(acct_badges)

        rows_html.append(
            f"""<a href="{p['url']}" data-tag="{p['tag_key']}" data-month="{_esc(month_str)}" data-year="{_esc(year_str)}" data-accounts='{accts_json}' class="stream-row px-4 sm:px-5 py-3.5 flex items-start sm:items-center justify-between gap-4 block">
  <div class="min-w-0 flex-1">
    <div class="flex items-center gap-2 mb-1 flex-wrap">
      <span class="font-mono-num text-xs text-muted">{_esc(p['date'])}</span>
      <span class="{tag_cls}">{_esc(p['tag'])}</span>
      {badges_html}
    </div>
    <div class="text-[14.5px] font-medium truncate">{_esc(p['title'])}</div>
    <div class="text-xs text-secondary truncate mt-0.5">{_esc(p['summary'])}</div>
  </div>
  <div class="text-right shrink-0 self-center">
    {pnl_html}
  </div>
</a>"""
        )

    net_pnl = float(summary["total_net_pnl_u"])
    gross_pnl = float(summary["total_gross_pnl_u"])
    fee_total = float(summary["total_fee_u"])

    stats_payload = json.dumps({"all": summary, **years_summary, **months_summary}, ensure_ascii=False)

    accounts_sidebar_items = []
    for astat in accounts_summary:
        acct_id = astat["account"]
        pnl = float(astat["net_pnl_u"])
        badge_cls = (
            "bg-zinc-500/10 text-muted"
            if acct_id == "master"
            else "bg-purple-500/10 text-purple-600 dark:text-purple-400 font-medium"
        )
        badge_txt = "母" if acct_id == "master" else f"子·{acct_id}"
        accounts_sidebar_items.append(
            f'<div class="flex items-center justify-between text-xs py-1">'
            f'  <div class="flex items-center gap-1.5">'
            f'    <span class="text-[10px] px-1.5 py-0.5 rounded font-mono {badge_cls}">{badge_txt}</span>'
            f'    <span class="text-secondary truncate">{_esc(astat["label"])}</span>'
            f'  </div>'
            f'  <div class="font-mono-num text-right shrink-0">'
            f'    <span class="text-muted text-[11px] mr-1.5">{astat["count"]}笔</span>'
            f'    <span class="{_pnl_cls(pnl)} font-medium">{pnl:+.0f}U</span>'
            f'  </div>'
            f'</div>'
        )
    accounts_sidebar_html = "\n".join(accounts_sidebar_items)

    body = f"""
<div id="homeLayout" class="flex flex-col lg:flex-row gap-6 xl:gap-8 items-start justify-center transition-all duration-300">
  <!-- 左侧：主要文章流 (占满宽度，首屏第一眼直达复盘) -->
  <div id="mainStreamCol" class="flex-1 min-w-0 w-full space-y-4 transition-all duration-300">
    <!-- 移动端专属微型紧凑条 (仅在屏幕小于 lg 时展示，高度仅 ~36px，彻底不占大展位) -->
    <div class="lg:hidden surface-card px-3.5 py-2 flex items-center justify-between text-xs font-mono-num flex-wrap gap-2">
      <div>交割 <b class="text-primary">{summary['total_trades']}</b> 笔</div>
      <div>胜率 <b>{summary['win_rate']:.1f}%</b> <span class="text-[10px] text-muted">({summary.get('pl_ratio', 1.41):.2f}:1)</span></div>
      <div class="{_pnl_cls(net_pnl)}"><b>{net_pnl:+.1f}U</b></div>
      <div class="text-rose-500">爆仓 <b>{summary.get('total_liq_count', 0)}</b> 笔</div>
    </div>

    <!-- 顶部操作栏：分类 Tab + 下拉筛选 + 看板切换 -->
    <div class="flex items-center justify-between gap-3 flex-wrap">
      <!-- 分类 Tab -->
      <div class="flex items-center gap-1 p-1 rounded-xl shrink-0" style="background-color: var(--bg-elevated);">
        <button type="button" data-filter="all" class="filter-tab filter-tab-active">全部 <span class="font-mono-num text-[11px] opacity-70">{len(all_posts)}</span></button>
        <button type="button" data-filter="review" class="filter-tab">#实盘复盘 <span class="font-mono-num text-[11px] opacity-70">{review_cnt}</span></button>
        <button type="button" data-filter="deepdive" class="filter-tab">#单笔深潜 <span class="font-mono-num text-[11px] opacity-70">{deep_cnt}</span></button>
        <button type="button" data-filter="essay" class="filter-tab">#交易思考 <span class="font-mono-num text-[11px] opacity-70">{essay_cnt}</span></button>
      </div>

      <!-- 下拉筛选器 (账户 + 日期) 与 看板切换按钮 -->
      <div class="flex items-center gap-2 flex-wrap">
        <div class="relative inline-flex items-center">
          <select id="accountSelect" aria-label="筛选交易账户" class="h-8 pl-2.5 pr-7 text-xs font-mono-num rounded-lg border appearance-none cursor-pointer outline-none transition-colors" style="background-color: var(--bg-card); border-color: var(--border-subtle); color: var(--text-primary);">
            {account_select_html}
          </select>
          <svg class="w-3.5 h-3.5 absolute right-2 pointer-events-none text-muted" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path d="M19 9l-7 7-7-7" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
        </div>

        <div class="relative inline-flex items-center">
          <select id="periodSelect" aria-label="筛选时间范围" class="h-8 pl-2.5 pr-7 text-xs font-mono-num rounded-lg border appearance-none cursor-pointer outline-none transition-colors" style="background-color: var(--bg-card); border-color: var(--border-subtle); color: var(--text-primary);">
            {period_select_html}
          </select>
          <svg class="w-3.5 h-3.5 absolute right-2 pointer-events-none text-muted" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path d="M19 9l-7 7-7-7" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
        </div>

        <button id="toggleSidebarBtn" type="button" title="展开/隐藏实盘全貌看板" aria-label="切换侧边看板" class="hidden lg:inline-flex items-center gap-1.5 h-8 px-2.5 text-xs font-medium rounded-lg border transition-colors cursor-pointer" style="border-color: var(--border-subtle); background-color: var(--bg-card); color: var(--text-primary);">
          <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M15 3v18"/></svg>
          <span id="toggleSidebarText">全貌看板</span>
        </button>
      </div>
    </div>

    <!-- 文章流列表卡片 -->
    <div id="postStream" class="surface-card overflow-hidden">
      {"".join(rows_html) if rows_html else '<div class="p-8 text-center text-sm text-muted">暂无记录</div>'}
    </div>

    <!-- 分页栏 -->
    <div id="paginationBar" class="flex flex-col sm:flex-row items-center justify-between gap-3 mt-4 px-1 text-xs">
      <div id="pageInfo" class="text-muted font-mono-num order-2 sm:order-1">
        共 {len(all_posts)} 篇 · 第 1 / {max(1, (len(all_posts) + 14) // 15)} 页
      </div>
      <div class="flex items-center gap-1.5 font-mono-num order-1 sm:order-2">
        <button id="prevPageBtn" type="button" class="h-8 px-3 rounded-lg border text-xs font-medium hover:bg-zinc-500/5 disabled:opacity-30 disabled:pointer-events-none transition-colors" style="border-color: var(--border-subtle); background-color: var(--bg-card);">
          ← 上一页
        </button>
        <div id="pageNumbers" class="flex items-center gap-1"></div>
        <button id="nextPageBtn" type="button" class="h-8 px-3 rounded-lg border text-xs font-medium hover:bg-zinc-500/5 disabled:opacity-30 disabled:pointer-events-none transition-colors" style="border-color: var(--border-subtle); background-color: var(--bg-card);">
          下一页 →
        </button>
      </div>
    </div>
  </div>

  <!-- 右侧：桌面端专属吸顶侧边栏 (lg 屏常驻，支持一键隐藏并居中列表) -->
  <aside id="homeSidebar" class="hidden lg:block w-72 xl:w-80 shrink-0 sticky top-20 space-y-4 transition-all duration-300">
    <div class="surface-card p-5 space-y-4">
      <div class="flex items-center justify-between border-b pb-3" style="border-color: var(--border-subtle);">
        <div class="flex items-center gap-2">
          <span class="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
          <span class="text-xs font-semibold tracking-wider text-muted">OKX 实盘全貌</span>
        </div>
        <div class="flex items-center gap-2">
          <span class="text-[11px] font-mono-num text-muted">{summary['trading_days']} 交易日</span>
          <button id="hideSidebarBtn" type="button" title="隐藏看板，居中显示复盘列表" class="p-1 rounded-md text-muted hover:text-current hover:bg-zinc-500/10 transition-colors" aria-label="隐藏看板">
            <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M6 18L18 6M6 6l12 12"/></svg>
          </button>
        </div>
      </div>

      <div class="space-y-3.5">
        <div>
          <div id="statLabelTrades" class="text-[11px] text-muted">OKX 实盘累计交割</div>
          <div id="statValTrades" class="font-mono-num text-lg font-bold mt-0.5">{summary['total_trades']} 笔</div>
          <div id="statSubTrades" class="text-[11px] text-muted font-mono-num mt-0.5">{summary['trading_days']} 个交易日 ({summary['since_date']}起)</div>
        </div>

        <div>
          <div class="text-[11px] text-muted">实盘胜率 · 盈亏比</div>
          <div id="statValWinRate" class="font-mono-num text-lg font-bold mt-0.5">{summary['win_rate']:.1f}%</div>
          <div id="statSubWinRate" class="text-[11px] text-muted font-mono-num mt-0.5">盈亏比 {summary.get('pl_ratio', 1.41):.2f}:1 · {summary['win_count']}胜 {summary['loss_count']}负</div>
        </div>

        <div>
          <div id="statLabelNet" class="text-[11px] text-muted">累计已实现净盈亏</div>
          <div id="statValNet" class="font-mono-num text-lg font-bold mt-0.5 {_pnl_cls(net_pnl)}">{net_pnl:+.2f} U</div>
          <div id="statSubNet" class="text-[11px] text-muted font-mono-num mt-0.5">手续费与资 {fee_total:+.0f}U · 最近 {summary['latest_date']}</div>
        </div>

        <div>
          <div class="text-[11px] text-muted">强平 / 爆仓单数</div>
          <div id="statValLiq" class="font-mono-num text-lg font-bold mt-0.5 text-rose-500">{summary.get('total_liq_count', 0)} 笔</div>
          <div id="statSubLiq" class="text-[11px] text-muted font-mono-num mt-0.5">损 {summary.get('total_liq_pnl_u', 0):+.0f}U · 罚 {summary.get('total_liq_penalty_u', 0):+.0f}U</div>
        </div>
      </div>

      <!-- 账户对比分层 -->
      <div class="border-t pt-3 space-y-1.5" style="border-color: var(--border-subtle);">
        <div class="text-[11px] text-muted mb-1 font-medium">账户实盘交割分布</div>
        {accounts_sidebar_html}
      </div>
    </div>
  </aside>
</div>

<script>
  (function() {{
    var STATS = {stats_payload};
    var PAGE_SIZE = 15;
    var currentPage = 1;
    var activeTag = 'all';
    var activeAccount = 'all';
    var activePeriod = 'all';

    var tagTabs = document.querySelectorAll('[data-filter]');
    var accountSelect = document.getElementById('accountSelect');
    var periodSelect = document.getElementById('periodSelect');
    var homeLayout = document.getElementById('homeLayout');
    var toggleSidebarBtn = document.getElementById('toggleSidebarBtn');
    var hideSidebarBtn = document.getElementById('hideSidebarBtn');
    var toggleSidebarText = document.getElementById('toggleSidebarText');

    function syncSidebarState(collapsed) {{
      if (!homeLayout) return;
      if (collapsed) {{
        homeLayout.classList.add('sidebar-collapsed');
        if (toggleSidebarText) toggleSidebarText.textContent = '展开看板';
        if (toggleSidebarBtn) {{
          toggleSidebarBtn.classList.remove('text-blue-600', 'dark:text-blue-400', 'border-blue-500/30');
          toggleSidebarBtn.setAttribute('title', '展开实盘全貌看板');
        }}
      }} else {{
        homeLayout.classList.remove('sidebar-collapsed');
        if (toggleSidebarText) toggleSidebarText.textContent = '隐藏看板';
        if (toggleSidebarBtn) {{
          toggleSidebarBtn.classList.add('text-blue-600', 'dark:text-blue-400', 'border-blue-500/30');
          toggleSidebarBtn.setAttribute('title', '隐藏看板，居中显示复盘列表');
        }}
      }}
      document.documentElement.classList.remove('sidebar-init-collapsed');
      try {{
        localStorage.setItem('spike-sidebar-collapsed', collapsed ? '1' : '0');
      }} catch (e) {{}}
    }}

    var isInitiallyCollapsed = localStorage.getItem('spike-sidebar-collapsed') === '1';
    syncSidebarState(isInitiallyCollapsed);

    if (toggleSidebarBtn) {{
      toggleSidebarBtn.addEventListener('click', function() {{
        var collapsed = !homeLayout.classList.contains('sidebar-collapsed');
        syncSidebarState(collapsed);
      }});
    }}
    if (hideSidebarBtn) {{
      hideSidebarBtn.addEventListener('click', function() {{
        syncSidebarState(true);
      }});
    }}

    var allRows = Array.from(document.querySelectorAll('#postStream .stream-row'));
    var pageInfo = document.getElementById('pageInfo');
    var prevPageBtn = document.getElementById('prevPageBtn');
    var nextPageBtn = document.getElementById('nextPageBtn');
    var pageNumbers = document.getElementById('pageNumbers');
    var visibleRows = [];

    function fmtSigned(v, dec) {{
      return (v >= 0 ? '+' : '') + Number(v).toFixed(dec);
    }}

    function updateCards(key) {{
      var s = STATS[key] || STATS['all'];
      if (!s) return;
      var label = 'OKX 实盘累计交割';
      if (key !== 'all') {{
        label = key.length === 4 ? (key + ' 年度实盘交割') : (key + ' 月度实盘交割');
      }}
      document.getElementById('statLabelTrades').textContent = label;
      document.getElementById('statValTrades').textContent = s.total_trades + ' 笔';
      document.getElementById('statSubTrades').textContent = s.trading_days + ' 个交易日' + (key === 'all' ? (' (' + s.since_date + '起)') : '');
      document.getElementById('statValWinRate').textContent = Number(s.win_rate).toFixed(1) + '%';
      var plR = s.pl_ratio ? ('盈亏比 ' + Number(s.pl_ratio).toFixed(2) + ':1 · ') : '';
      document.getElementById('statSubWinRate').textContent = plR + s.win_count + '胜 ' + s.loss_count + '负';

      document.getElementById('statLabelNet').textContent = key === 'all' ? '累计已实现净盈亏' : (key + ' 已实现净盈亏');
      var nEl = document.getElementById('statValNet');
      nEl.textContent = fmtSigned(s.total_net_pnl_u, 2) + ' U';
      nEl.className = 'font-mono-num text-lg font-semibold mt-1 ' + (s.total_net_pnl_u >= 0 ? 'text-profit' : 'text-loss');
      var feeStr = '手续费与资 ' + fmtSigned(s.total_fee_u, 0) + 'U';
      document.getElementById('statSubNet').textContent = feeStr + (key === 'all' ? (' · 最近 ' + s.latest_date) : '');

      var liqEl = document.getElementById('statValLiq');
      if (liqEl) {{
        liqEl.textContent = (s.total_liq_count || 0) + ' 笔';
        var subLiq = document.getElementById('statSubLiq');
        if (subLiq) {{
          subLiq.textContent = '损 ' + fmtSigned(s.total_liq_pnl_u || 0, 0) + 'U · 罚 ' + fmtSigned(s.total_liq_penalty_u || 0, 0) + 'U';
        }}
      }}
    }}

    function renderPagination() {{
      var totalItems = visibleRows.length;
      var totalPages = Math.max(1, Math.ceil(totalItems / PAGE_SIZE));
      if (currentPage > totalPages) currentPage = totalPages;
      if (currentPage < 1) currentPage = 1;

      if (pageInfo) {{
        pageInfo.textContent = '共 ' + totalItems + ' 篇 · 第 ' + currentPage + ' / ' + totalPages + ' 页';
      }}
      if (prevPageBtn) prevPageBtn.disabled = (currentPage <= 1);
      if (nextPageBtn) nextPageBtn.disabled = (currentPage >= totalPages);

      var pages = [];
      if (totalPages <= 7) {{
        for (var i = 1; i <= totalPages; i++) pages.push(i);
      }} else {{
        pages.push(1);
        if (currentPage > 3) pages.push('...');
        var start = Math.max(2, currentPage - 1);
        var end = Math.min(totalPages - 1, currentPage + 1);
        for (var i = start; i <= end; i++) pages.push(i);
        if (currentPage < totalPages - 2) pages.push('...');
        pages.push(totalPages);
      }}

      var html = [];
      pages.forEach(function(p) {{
        if (p === '...') {{
          html.push('<span class="px-1 text-muted text-xs">...</span>');
        }} else {{
          var isActive = (p === currentPage);
          var cls = isActive ? 'filter-tab filter-tab-active !px-2.5 !py-1 text-xs' : 'px-2.5 py-1 rounded-lg border text-xs hover:bg-zinc-500/5 transition-colors';
          var style = isActive ? '' : 'style="border-color: var(--border-subtle); background-color: var(--bg-card);"';
          html.push('<button type="button" data-page="' + p + '" class="' + cls + '" ' + style + '>' + p + '</button>');
        }}
      }});

      if (pageNumbers) {{
        pageNumbers.innerHTML = html.join('');
        pageNumbers.querySelectorAll('[data-page]').forEach(function(btn) {{
          btn.addEventListener('click', function() {{
            goToPage(parseInt(btn.getAttribute('data-page'), 10));
          }});
        }});
      }}
    }}

    function showPage(page) {{
      currentPage = page;
      allRows.forEach(function(r) {{ r.style.display = 'none'; }});
      var start = (currentPage - 1) * PAGE_SIZE;
      var end = start + PAGE_SIZE;
      for (var i = start; i < end && i < visibleRows.length; i++) {{
        visibleRows[i].style.display = '';
      }}
      renderPagination();
    }}

    function goToPage(page) {{
      showPage(page);
      var streamEl = document.getElementById('postStream');
      if (streamEl) {{
        var rect = streamEl.getBoundingClientRect();
        if (rect.top < 0) {{
          streamEl.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
        }}
      }}
    }}

    function applyFilter() {{
      var aYear = 'all';
      var aMonth = 'all';
      var statKey = 'all';

      if (activePeriod.startsWith('y:')) {{
        aYear = activePeriod.substring(2);
        statKey = aYear;
      }} else if (activePeriod.startsWith('m:')) {{
        aMonth = activePeriod.substring(2);
        aYear = aMonth.substring(0, 4);
        statKey = aMonth;
      }}

      visibleRows = [];
      allRows.forEach(function(r) {{
        var tag = r.getAttribute('data-tag');
        var year = r.getAttribute('data-year');
        var month = r.getAttribute('data-month');
        var accts = [];
        try {{ accts = JSON.parse(r.getAttribute('data-accounts') || '[]'); }} catch (e) {{}}

        var matchTag = (activeTag === 'all' || tag === activeTag);
        var matchAccount = (activeAccount === 'all' || accts.indexOf(activeAccount) !== -1);
        var matchYear = (aYear === 'all' || year === aYear);
        var matchMonth = (aMonth === 'all' || month === aMonth);

        if (matchTag && matchAccount && matchYear && matchMonth) {{
          visibleRows.push(r);
        }}
      }});

      updateCards(statKey);
      showPage(1);
    }}

    if (accountSelect) {{
      accountSelect.addEventListener('change', function() {{
        activeAccount = accountSelect.value;
        applyFilter();
      }});
    }}

    if (periodSelect) {{
      periodSelect.addEventListener('change', function() {{
        activePeriod = periodSelect.value;
        applyFilter();
      }});
    }}

    tagTabs.forEach(function(tab) {{
      tab.addEventListener('click', function() {{
        activeTag = tab.getAttribute('data-filter');
        tagTabs.forEach(t => t.classList.remove('filter-tab-active'));
        tab.classList.add('filter-tab-active');
        applyFilter();
      }});
    }});

    if (prevPageBtn) {{
      prevPageBtn.addEventListener('click', function() {{
        if (currentPage > 1) goToPage(currentPage - 1);
      }});
    }}
    if (nextPageBtn) {{
      nextPageBtn.addEventListener('click', function() {{
        var totalPages = Math.max(1, Math.ceil(visibleRows.length / PAGE_SIZE));
        if (currentPage < totalPages) goToPage(currentPage + 1);
      }});
    }}

    // Initial filter & page 1
    applyFilter();
  }})();
</script>
"""
    build_practice_page(dist_dir)
    build_models_page(dist_dir, trades=trades, posts=all_posts)
    home = render_home_design(render_shell("实盘交易手记", body))
    (dist_dir / "index.html").write_text(home, encoding="utf-8")


def build_post_pages(
    dist_dir: Path,
    all_posts: list[dict[str, Any]],
    candle_cache_dir: Path | None = None,
) -> None:
    ensure_vendor_assets(dist_dir)
    ensure_article_stylesheet(dist_dir)
    posts_root = dist_dir / "posts"
    posts_root.mkdir(parents=True, exist_ok=True)

    for p in all_posts:
        out_dir = posts_root / p["slug"]
        out_dir.mkdir(parents=True, exist_ok=True)

        if p["kind"] == "review":
            rev: DailyReviewRecord = p["review"]
            owner_note = p.get("owner_note") or ""
            note_html = ""
            if owner_note:
                note_html = f"""
<section id="daily-trade-note" class="surface-card p-5 mb-6 border-l-4" style="border-left-color: var(--color-accent);">
  <div class="text-xs font-semibold uppercase tracking-wider text-muted mb-2">交易员复盘手记</div>
  <div class="text-sm leading-relaxed">{_simple_md_to_html(owner_note)}</div>
</section>"""

            # Prepare JSON array of all trades on this day for interactive TradingView switching
            default_trade_id = rev.featured_trades[0].trade_id if rev.featured_trades else (rev.trades[0].trade_id if rev.trades else "")
            day_trades_js = []
            table_rows = []

            for idx, t in enumerate(rev.trades):
                acct_badge = '<span class="text-[10px] px-1.5 py-0.5 rounded font-mono bg-zinc-500/10 text-muted">母</span>' if t.account == 'master' else f'<span class="text-[10px] px-1.5 py-0.5 rounded font-mono bg-purple-500/10 text-purple-600 dark:text-purple-400 font-medium">子·{_esc(t.account)}</span>'
                day_trades_js.append(
                    {
                        "idx": idx,
                        "trade_id": t.trade_id,
                        "symbol": t.symbol,
                        "raw_symbol": t.raw_symbol,
                        "side": t.side,
                        "side_cn": t.side_cn,
                        "side_short": t.side_short,
                        "leverage": int(t.leverage),
                        "entry_ms": t.entry_ms,
                        "exit_ms": t.exit_ms,
                        "entry_str": ms_to_str(t.entry_ms, "%m-%d %H:%M"),
                        "exit_str": ms_to_str(t.exit_ms, "%m-%d %H:%M"),
                        "duration_str": t.duration_str,
                        "entry_price": t.entry_price,
                        "exit_price": t.exit_price,
                        "entry_px_fmt": fmt_px(t.entry_price),
                        "exit_px_fmt": fmt_px(t.exit_price),
                        "pnl_u": round(t.pnl_u, 2),
                        "pnl_ratio_pct": round(t.pnl_ratio_pct, 1),
                        "fee_u": round(t.fee_u + t.funding_u, 2),
                        "account": t.account,
                        "account_label": t.account_label,
                        "is_liq": t.is_liq,
                        "liq_penalty_u": t.liq_penalty_u,
                    }
                )
                side_cls = "text-profit" if t.side > 0 else "text-loss"
                cost_u = t.fee_u + t.funding_u
                is_default = t.trade_id == default_trade_id
                row_cls = "trade-row trade-row-active" if is_default else "trade-row"
                liq_badge = '<span class="ml-1 text-[10px] px-1.5 py-0.5 rounded font-bold bg-rose-500/15 text-rose-600 dark:text-rose-400">🔥爆仓</span>' if t.is_liq else ''
                dur_sec = max(0, int((t.exit_ms - t.entry_ms) / 1000))
                table_rows.append(
                    f"""<tr data-trade-idx="{idx}" data-pnl="{t.pnl_u}" data-fee="{cost_u}" data-ratio="{t.pnl_ratio_pct}" data-time="{t.exit_ms}" data-duration="{dur_sec}" data-symbol="{_esc(t.symbol)}" class="{row_cls} border-b last:border-b-0" style="border-color: var(--border-subtle);">
  <td class="py-3 px-3 sm:px-4 whitespace-nowrap">{acct_badge}</td>
  <td class="py-3 px-3 sm:px-4 font-mono-num font-medium whitespace-nowrap">{_esc(t.symbol)}</td>
  <td class="py-3 px-3 sm:px-4 whitespace-nowrap"><span class="{side_cls} font-medium">{_esc(t.side_cn)}</span> <span class="font-mono-num text-muted">{int(t.leverage)}x</span>{liq_badge}</td>
  <td class="py-3 px-3 sm:px-4 font-mono-num text-muted whitespace-nowrap">{ms_to_str(t.entry_ms, '%H:%M')} → {ms_to_str(t.exit_ms, '%H:%M')} <span class="opacity-75">({_esc(t.duration_str)})</span></td>
  <td class="py-3 px-3 sm:px-4 font-mono-num whitespace-nowrap">{fmt_px(t.entry_price)} → {fmt_px(t.exit_price)}</td>
  <td class="py-3 px-3 sm:px-4 font-mono-num text-muted text-right whitespace-nowrap">{cost_u:+.2f} U</td>
  <td class="py-3 px-3 sm:px-4 font-mono-num font-semibold text-right whitespace-nowrap {_pnl_cls(t.pnl_u)}">{t.pnl_u:+.2f} U</td>
  <td class="py-3 px-3 sm:px-4 font-mono-num text-right whitespace-nowrap {_pnl_cls(t.pnl_ratio_pct)}">{t.pnl_ratio_pct:+.1f}%</td>
  <td class="py-3 px-3 text-right whitespace-nowrap"><a href="?trade={_esc(t.trade_id)}#tvWorkbenchSection" class="tag-pill tag-pill-review" aria-label="查看 {_esc(t.symbol)} 本笔实盘 K 线">K 线 ↗</a></td>
</tr>"""
                )

            trades_json = json.dumps(day_trades_js, ensure_ascii=False)
            default_idx = next((i for i, x in enumerate(day_trades_js) if x["trade_id"] == default_trade_id), 0)
            cost_day = rev.total_fee_u + rev.total_funding_u

            body = f"""
<article class="animate-in min-w-0">
  <div class="mb-6">
    <a href="/" class="inline-flex items-center gap-1.5 text-xs text-muted hover:text-current mb-4 transition-colors">
      <span>← 返回时间流</span>
    </a>
    <div class="flex items-center gap-2 mb-2">
      <span class="tag-pill tag-pill-review">#实盘复盘</span>
      <span class="font-mono-num text-xs text-muted">{_esc(rev.date)}</span>
    </div>
    <h1 class="text-xl sm:text-2xl font-bold tracking-tight">{_esc(p['title'])}</h1>
  </div>

  <div class="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-6">
    <div class="surface-card p-3.5">
      <div class="text-[11px] text-muted">当日实盘交割</div>
      <div class="font-mono-num text-base font-semibold mt-1">{rev.trade_count} 笔</div>
      <div class="text-[11px] text-muted mt-0.5">{rev.win_count} 胜 · {rev.loss_count} 负 ({rev.win_rate:.0f}%)</div>
    </div>
    <div class="surface-card p-3.5">
      <div class="text-[11px] text-muted">平仓毛盈亏</div>
      <div class="font-mono-num text-base font-semibold mt-1 {_pnl_cls(rev.gross_pnl_u)}">{rev.gross_pnl_u:+.2f} U</div>
      <div class="text-[11px] text-muted mt-0.5">未扣费前价差盈亏</div>
    </div>
    <div class="surface-card p-3.5">
      <div class="text-[11px] text-muted">手续费与资金费</div>
      <div class="font-mono-num text-base font-semibold mt-1 text-muted">{cost_day:+.2f} U</div>
      <div class="text-[11px] text-muted font-mono-num mt-0.5">费 {rev.total_fee_u:+.2f} / 资 {rev.total_funding_u:+.2f}</div>
    </div>
    <div class="surface-card p-3.5">
      <div class="text-[11px] text-muted">当日已实现净盈亏</div>
      <div class="font-mono-num text-base font-semibold mt-1 {_pnl_cls(rev.net_pnl_u)}">{rev.net_pnl_u:+.2f} U</div>
      <div class="text-[11px] text-muted mt-0.5">OKX 实盘交割净额</div>
    </div>
  </div>

  {note_html}

  <!-- TradingView Lightweight Charts Interactive Workbench -->
  <section id="tvWorkbenchSection" class="mb-8">
    <div class="flex items-center justify-between gap-2 mb-2.5 flex-wrap">
      <div class="flex items-center gap-2">
        <h2 class="text-sm font-semibold tracking-tight">实盘开单 · TradingView 历史 K 线复盘台</h2>
        {'<a href="#daily-trade-note" class="text-xs underline">当日手记</a>' if owner_note else ''}
      </div>
      <div class="flex items-center gap-1.5">
        <button id="prevTradeBtn" type="button" class="px-2 py-1 rounded-md border text-xs text-muted hover:text-current transition-colors" style="border-color: var(--border-subtle); background-color: var(--bg-card);">◀ 上一笔</button>
        <span id="tradeCounterLabel" class="font-mono-num text-xs text-muted px-1">1 / {len(day_trades_js)}</span>
        <button id="nextTradeBtn" type="button" class="px-2 py-1 rounded-md border text-xs text-muted hover:text-current transition-colors" style="border-color: var(--border-subtle); background-color: var(--bg-card);">下一笔 ▶</button>
      </div>
    </div>

    <div class="surface-card overflow-hidden">
      <!-- Workbench Top Bar: Trade Info + Bar Selector -->
      <div class="px-4 py-3 border-b flex flex-wrap items-center justify-between gap-3" style="border-color: var(--border-subtle);">
        <div id="activeTradeHeader" class="flex flex-wrap items-center gap-2 text-xs sm:text-sm"></div>
        <div class="flex items-center gap-1 p-0.5 rounded-lg" style="background-color: var(--bg-elevated);">
          <button type="button" data-bar="auto" class="bar-btn filter-tab filter-tab-active font-mono-num !px-2 !py-1 !text-[11px]">自动</button>
          <button type="button" data-bar="1m" class="bar-btn filter-tab font-mono-num !px-2 !py-1 !text-[11px]">1m</button>
          <button type="button" data-bar="5m" class="bar-btn filter-tab font-mono-num !px-2 !py-1 !text-[11px]">5m</button>
          <button type="button" data-bar="15m" class="bar-btn filter-tab font-mono-num !px-2 !py-1 !text-[11px]">15m</button>
          <button type="button" data-bar="1H" class="bar-btn filter-tab font-mono-num !px-2 !py-1 !text-[11px]">1H</button>
          <button type="button" data-bar="4H" class="bar-btn filter-tab font-mono-num !px-2 !py-1 !text-[11px]">4H</button>
          <button id="resetZoomBtn" type="button" class="px-2 py-1 text-[11px] text-muted hover:text-current border-l ml-0.5" style="border-color: var(--border-subtle);">复位</button>
        </div>
      </div>

      <!-- Crosshair OHLC + Monday / Monthly Levels Controls -->
      <div id="tvCrosshairBar" class="px-4 py-2 border-b font-mono-num text-[11px] flex flex-wrap items-center justify-between gap-2" style="border-color: var(--border-subtle); background-color: var(--bg-elevated);">
        <div id="tvOhlcReadout" class="flex flex-wrap items-center gap-3 text-secondary">正在载入 OKX 历史 K 线...</div>
        <div class="flex items-center gap-2">
          <button id="toggleMonBtn" type="button" class="px-2 py-0.5 rounded text-[11px] font-medium transition-colors cursor-pointer" style="background-color: rgba(245, 158, 11, 0.15); color: #F59E0B; border: 1px solid rgba(245, 158, 11, 0.35);">● 周一区间</button>
          <button id="toggleMonthBtn" type="button" class="px-2 py-0.5 rounded text-[11px] font-medium transition-colors cursor-pointer" style="background-color: rgba(168, 85, 247, 0.15); color: #A855F7; border: 1px solid rgba(168, 85, 247, 0.35);">● 月首周线</button>
        </div>
      </div>

      <!-- Levels Readout Strip (周一区间与月首周关键价位) -->
      <div id="tvLevelsBar" class="px-4 py-1.5 border-b font-mono-num text-[10.5px] flex flex-wrap items-center justify-between gap-2 text-muted" style="border-color: var(--border-subtle); background-color: var(--bg-card);">
        <div id="tvMonLevelsReadout" class="flex items-center gap-2 flex-wrap">周一区间: -</div>
        <div id="tvMonthLevelsReadout" class="flex items-center gap-2 flex-wrap">月首周线: -</div>
      </div>

      <!-- Lightweight Charts Container -->
      <div class="relative w-full" style="height: 400px;">
        <div id="tvChartCanvas" class="w-full h-full"></div>
        <div id="tvLoadingOverlay" class="absolute inset-0 flex items-center justify-center text-xs text-muted font-mono-num pointer-events-none hidden" style="background-color: var(--bg-card); opacity: 0.78;">
          正在从 OKX 同步历史 K 线...
        </div>
      </div>
    </div>
  </section>

  <!-- Full Daily Trades Table -->
  <section>
    <div class="flex items-center justify-between mb-3 flex-wrap gap-2">
      <div class="flex items-center gap-2">
        <h2 class="text-sm font-semibold tracking-tight">当日 OKX 实盘交割完整明细</h2>
        <span class="text-xs text-muted font-mono-num">点击表头可任意排序 · 共 {rev.trade_count} 笔</span>
      </div>
      <div class="flex items-center gap-1 font-mono-num text-[11px]">
        <button id="quickSortLossBtn" type="button" class="px-2 py-0.5 rounded border text-muted hover:text-current hover:bg-zinc-500/10 transition-colors" style="border-color: var(--border-subtle);">亏损优先 ↓</button>
        <button id="quickSortWinBtn" type="button" class="px-2 py-0.5 rounded border text-muted hover:text-current hover:bg-zinc-500/10 transition-colors" style="border-color: var(--border-subtle);">盈利优先 ↑</button>
        <button id="quickSortResetBtn" type="button" class="px-2 py-0.5 rounded border text-muted hover:text-current hover:bg-zinc-500/10 transition-colors" style="border-color: var(--border-subtle);">默认时间</button>
      </div>
    </div>
    <div class="surface-card overflow-x-auto">
      <table class="w-full text-xs text-left border-collapse select-none">
        <thead>
          <tr class="border-b text-muted" style="border-color: var(--border-subtle); background-color: var(--bg-elevated);">
            <th class="py-2.5 px-3 sm:px-4 font-medium">账户</th>
            <th class="py-2.5 px-3 sm:px-4 font-medium cursor-pointer hover:text-current" data-sort="symbol">合约 <span class="sort-icon opacity-40 ml-0.5">↕</span></th>
            <th class="py-2.5 px-3 sm:px-4 font-medium">方向×杠杆</th>
            <th class="py-2.5 px-3 sm:px-4 font-medium cursor-pointer hover:text-current" data-sort="time">建仓 → 平仓 (时长) <span class="sort-icon opacity-40 ml-0.5">↕</span></th>
            <th class="py-2.5 px-3 sm:px-4 font-medium">开仓均价 → 平仓均价</th>
            <th class="py-2.5 px-3 sm:px-4 font-medium text-right cursor-pointer hover:text-current" data-sort="fee">手续费/资金费 <span class="sort-icon opacity-40 ml-0.5">↕</span></th>
            <th class="py-2.5 px-3 sm:px-4 font-medium text-right cursor-pointer hover:text-current font-bold" data-sort="pnl">净盈亏 (USDT) <span class="sort-icon opacity-40 ml-0.5">↕</span></th>
            <th class="py-2.5 px-3 sm:px-4 font-medium text-right cursor-pointer hover:text-current" data-sort="ratio">收益率 <span class="sort-icon opacity-40 ml-0.5">↕</span></th>
            <th class="py-2.5 px-3 font-medium text-right">复盘</th>
          </tr>
        </thead>
        <tbody id="dailyTradesTbody">
          {"".join(table_rows)}
        </tbody>
      </table>
    </div>
  </section>
</article>

<script>
  (function() {{
    var TRADES = {trades_json};
    var requestedTrade = new URL(location.href).searchParams.getAll('trade');
    var matches = TRADES.filter(function(t) {{ return requestedTrade.length === 1 && t.trade_id === requestedTrade[0]; }});
    var currentIdx = requestedTrade.length ? (matches.length === 1 ? matches[0].idx : -1) : {default_idx};
    var requestVersion = 0;
    var currentBar = 'auto';
    var chart = null;
    var candleSeries = null;
    var tradeSeries = null;
    var volSeries = null;
    var activePriceLines = [];
    var currentCandles = [];
    var currentLevels = null;
    var showMondayLevels = true;
    var showMonthlyLevels = true;
    var lookupByTime = new Map();

    var canvasEl = document.getElementById('tvChartCanvas');
    var headerEl = document.getElementById('activeTradeHeader');
    var ohlcEl = document.getElementById('tvOhlcReadout');
    var monReadoutEl = document.getElementById('tvMonLevelsReadout');
    var monthReadoutEl = document.getElementById('tvMonthLevelsReadout');
    var toggleMonBtn = document.getElementById('toggleMonBtn');
    var toggleMonthBtn = document.getElementById('toggleMonthBtn');
    var overlayEl = document.getElementById('tvLoadingOverlay');
    var counterEl = document.getElementById('tradeCounterLabel');

    function fmtPx(px) {{
      if (px === null || px === undefined || !isFinite(px) || px === 0) return '-';
      var apx = Math.abs(px);
      if (apx >= 1000) return px.toLocaleString('en-US', {{ minimumFractionDigits: 2, maximumFractionDigits: 2 }});
      if (apx >= 10) return px.toFixed(2);
      if (apx >= 1) return px.toFixed(4).replace(/\\.?0+$/, '');
      if (apx >= 0.01) return px.toFixed(5).replace(/\\.?0+$/, '');
      var digits = Math.max(6, Math.min(10, -Math.floor(Math.log10(apx)) + 4));
      return px.toFixed(digits).replace(/\\.?0+$/, '');
    }}

    function fmtCnTime(sec) {{
      var d = new Date(sec * 1000);
      return new Intl.DateTimeFormat('zh-CN', {{
        timeZone: 'Asia/Shanghai',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false
      }}).format(d);
    }}

    function getChartPalette() {{
      var cs = getComputedStyle(document.documentElement);
      return {{
        bg: cs.getPropertyValue('--chart-bg').trim() || '#FFFFFF',
        grid: cs.getPropertyValue('--chart-grid').trim() || 'rgba(0,0,0,0.05)',
        text: cs.getPropertyValue('--chart-text').trim() || '#71717A',
      }};
    }}

    function initChart() {{
      if (chart || !window.LightweightCharts) return;
      var pal = getChartPalette();
      chart = window.LightweightCharts.createChart(canvasEl, {{
        width: canvasEl.clientWidth,
        height: canvasEl.clientHeight || 400,
        layout: {{
          background: {{ color: pal.bg }},
          textColor: pal.text,
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: 11,
        }},
        grid: {{
          vertLines: {{ color: pal.grid }},
          horzLines: {{ color: pal.grid }},
        }},
        crosshair: {{ mode: 0 }},
        rightPriceScale: {{
          borderVisible: false,
          scaleMargins: {{ top: 0.10, bottom: 0.22 }},
        }},
        timeScale: {{
          borderVisible: false,
          timeVisible: true,
          secondsVisible: false,
          rightOffset: 6,
          barSpacing: 9,
          tickMarkFormatter: function(t) {{ return fmtCnTime(t); }},
        }},
        localization: {{
          locale: 'zh-CN',
          priceFormatter: fmtPx,
          timeFormatter: function(t) {{ return fmtCnTime(t); }},
        }},
      }});

      candleSeries = chart.addCandlestickSeries({{
        upColor: '#10B981',
        downColor: '#F43F5E',
        wickUpColor: '#10B981',
        wickDownColor: '#F43F5E',
        borderVisible: false,
        priceLineVisible: false,
        lastValueVisible: true,
      }});

      tradeSeries = chart.addLineSeries({{
        lineWidth: 2,
        lineStyle: 0,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      }});

      volSeries = chart.addHistogramSeries({{
        priceFormat: {{ type: 'volume' }},
        priceScaleId: '',
        priceLineVisible: false,
        lastValueVisible: false,
      }});
      volSeries.priceScale().applyOptions({{
        scaleMargins: {{ top: 0.82, bottom: 0 }},
      }});

      chart.subscribeCrosshairMove(function(param) {{
        var row = (param && param.time && lookupByTime.get(param.time)) || currentCandles[currentCandles.length - 1];
        if (!row) return;
        var chg = row.open > 0 ? ((row.close - row.open) / row.open * 100) : 0;
        var chgCls = chg >= 0 ? 'text-profit' : 'text-loss';
        ohlcEl.innerHTML = (
          '<span>' + fmtCnTime(row.time) + '</span>' +
          '<span>开 <strong>' + fmtPx(row.open) + '</strong></span>' +
          '<span>高 <strong>' + fmtPx(row.high) + '</strong></span>' +
          '<span>低 <strong>' + fmtPx(row.low) + '</strong></span>' +
          '<span>收 <strong>' + fmtPx(row.close) + '</strong></span>' +
          '<span class="' + chgCls + '">' + (chg >= 0 ? '+' : '') + chg.toFixed(2) + '%</span>'
        );
      }});

      window.addEventListener('resize', function() {{
        if (chart && canvasEl) {{
          chart.applyOptions({{ width: canvasEl.clientWidth }});
        }}
      }});

      window.addEventListener('spike-theme-change', function() {{
        if (!chart) return;
        var p = getChartPalette();
        chart.applyOptions({{
          layout: {{ background: {{ color: p.bg }}, textColor: p.text }},
          grid: {{ vertLines: {{ color: p.grid }}, horzLines: {{ color: p.grid }} }},
        }});
      }});
    }}

    function renderTradeHeader(t, actualBar) {{
      var sideCls = t.side > 0 ? 'text-profit' : 'text-loss';
      var pnlCls = t.pnl_u >= 0 ? 'text-profit' : 'text-loss';
      var pnlSign = t.pnl_u >= 0 ? '+' : '';
      var ratioSign = t.pnl_ratio_pct >= 0 ? '+' : '';
      var acctTag = (t.account && t.account !== 'master')
        ? '<span class="tag-pill font-mono-num bg-purple-500/10 text-purple-600 dark:text-purple-400 font-medium">子·' + t.account + '</span>'
        : '<span class="tag-pill font-mono-num text-muted">母账户</span>';
      var liqTag = t.is_liq
        ? '<span class="tag-pill font-mono-num bg-rose-500/20 text-rose-600 dark:text-rose-400 font-bold">🔥 强平爆仓' + (t.liq_penalty_u ? ' (罚金 ' + t.liq_penalty_u + 'U)' : '') + '</span>'
        : '';

      headerEl.innerHTML = (
        '<div class="flex items-center gap-2 flex-wrap">' +
          '<span class="font-mono-num font-bold text-base">' + t.symbol + '</span>' +
          acctTag +
          '<span class="font-medium ' + sideCls + '">' + t.side_cn + ' ' + t.leverage + 'x</span>' +
          liqTag +
          '<span class="font-mono-num text-xs text-muted">开平 <strong>' + t.entry_px_fmt + ' (' + t.entry_str + ')</strong> ➔ <strong>' + t.exit_px_fmt + ' (' + t.exit_str + ')</strong></span>' +
          '<span class="tag-pill font-mono-num text-[11px]">持仓 ' + t.duration_str + '</span>' +
        '</div>' +
        '<div class="flex items-center gap-3 font-mono-num">' +
          '<span class="font-semibold text-sm ' + pnlCls + '">' + pnlSign + t.pnl_u.toFixed(2) + ' U (' + ratioSign + t.pnl_ratio_pct.toFixed(1) + '%)</span>' +
          '<span class="text-xs text-muted">费 ' + t.fee_u.toFixed(2) + 'U</span>' +
          (actualBar ? '<span class="tag-pill font-mono-num text-[11px]">' + actualBar + '</span>' : '') +
        '</div>'
      );
      if (counterEl) {{
        counterEl.textContent = (currentIdx + 1) + ' / ' + TRADES.length;
      }}
    }}

    function applyChartLevels(t) {{
      if (!candleSeries) return;
      // Clear old price lines
      activePriceLines.forEach(function(pl) {{
        try {{ candleSeries.removePriceLine(pl); }} catch (e) {{}}
      }});
      activePriceLines = [];

      // Monday Levels (纯实线，无虚线，低噪雅致半透明)
      var mon = currentLevels && currentLevels.monday;
      if (showMondayLevels && mon && mon.high && mon.low) {{
        activePriceLines.push(candleSeries.createPriceLine({{
          price: mon.upper,
          color: 'rgba(245, 158, 11, 0.75)',
          lineWidth: 1,
          lineStyle: 0,
          axisLabelVisible: true,
          title: '周一 1.618',
        }}));
        activePriceLines.push(candleSeries.createPriceLine({{
          price: mon.high,
          color: 'rgba(251, 191, 36, 0.45)',
          lineWidth: 1,
          lineStyle: 0,
          axisLabelVisible: true,
          title: '周一高',
        }}));
        activePriceLines.push(candleSeries.createPriceLine({{
          price: mon.mid,
          color: 'rgba(156, 163, 175, 0.35)',
          lineWidth: 1,
          lineStyle: 0,
          axisLabelVisible: true,
          title: '周一中',
        }}));
        activePriceLines.push(candleSeries.createPriceLine({{
          price: mon.low,
          color: 'rgba(251, 191, 36, 0.45)',
          lineWidth: 1,
          lineStyle: 0,
          axisLabelVisible: true,
          title: '周一低',
        }}));
        activePriceLines.push(candleSeries.createPriceLine({{
          price: mon.lower,
          color: 'rgba(56, 189, 248, 0.75)',
          lineWidth: 1,
          lineStyle: 0,
          axisLabelVisible: true,
          title: '周一下轨',
        }}));
      }}

      // Monthly First Week Levels (纯实线，无虚线)
      var mfw = currentLevels && currentLevels.monthly;
      if (showMonthlyLevels && mfw && mfw.high && mfw.low) {{
        activePriceLines.push(candleSeries.createPriceLine({{
          price: mfw.upper,
          color: 'rgba(168, 85, 247, 0.75)',
          lineWidth: 1,
          lineStyle: 0,
          axisLabelVisible: true,
          title: '月首 1.618',
        }}));
        activePriceLines.push(candleSeries.createPriceLine({{
          price: mfw.high,
          color: 'rgba(192, 132, 252, 0.45)',
          lineWidth: 1,
          lineStyle: 0,
          axisLabelVisible: true,
          title: '月首高',
        }}));
        activePriceLines.push(candleSeries.createPriceLine({{
          price: mfw.mid,
          color: 'rgba(216, 180, 254, 0.35)',
          lineWidth: 1,
          lineStyle: 0,
          axisLabelVisible: true,
          title: '月首中',
        }}));
        activePriceLines.push(candleSeries.createPriceLine({{
          price: mfw.low,
          color: 'rgba(192, 132, 252, 0.45)',
          lineWidth: 1,
          lineStyle: 0,
          axisLabelVisible: true,
          title: '月首低',
        }}));
        activePriceLines.push(candleSeries.createPriceLine({{
          price: mfw.lower,
          color: 'rgba(236, 72, 153, 0.75)',
          lineWidth: 1,
          lineStyle: 0,
          axisLabelVisible: true,
          title: '月首下轨',
        }}));
      }}

      // Readouts update
      if (mon && mon.high) {{
        monReadoutEl.innerHTML = (
          '<span style="color: #F59E0B;">● 周一区间(' + mon.week + ')</span> ' +
          '上轨 <strong>' + fmtPx(mon.upper) + '</strong> · ' +
          '高 <strong>' + fmtPx(mon.high) + '</strong> · ' +
          '中 <strong>' + fmtPx(mon.mid) + '</strong> · ' +
          '低 <strong>' + fmtPx(mon.low) + '</strong> · ' +
          '下轨 <strong>' + fmtPx(mon.lower) + '</strong>'
        );
      }} else {{
        monReadoutEl.textContent = '周一区间: 暂不可用';
      }}

      if (mfw && mfw.high) {{
        monthReadoutEl.innerHTML = (
          '<span style="color: #A855F7;">● 月首周线(' + mfw.month + ')</span> ' +
          '上轨 <strong>' + fmtPx(mfw.upper) + '</strong> · ' +
          '高 <strong>' + fmtPx(mfw.high) + '</strong> · ' +
          '中 <strong>' + fmtPx(mfw.mid) + '</strong> · ' +
          '低 <strong>' + fmtPx(mfw.low) + '</strong> · ' +
          '下轨 <strong>' + fmtPx(mfw.lower) + '</strong>'
        );
      }} else {{
        monthReadoutEl.textContent = '月首周线: 暂不可用';
      }}
    }}

    function fitTradeWindow(t, candles) {{
      if (!chart || !candles.length) return;
      var entrySec = Math.floor(t.entry_ms / 1000);
      var exitSec = Math.floor(t.exit_ms / 1000);
      var eIdx = 0, xIdx = candles.length - 1;
      var bestEDiff = Infinity, bestXDiff = Infinity;
      for (var i = 0; i < candles.length; i++) {{
        var ed = Math.abs(candles[i].time - entrySec);
        if (ed < bestEDiff) {{ bestEDiff = ed; eIdx = i; }}
        var xd = Math.abs(candles[i].time - exitSec);
        if (xd < bestXDiff) {{ bestXDiff = xd; xIdx = i; }}
      }}
      var fromIdx = Math.max(0, eIdx - 28);
      var toIdx = Math.min(candles.length - 1, Math.max(xIdx + 12, eIdx + 18));
      chart.priceScale('right').applyOptions({{ autoScale: true }});
      chart.timeScale().setVisibleLogicalRange({{ from: fromIdx, to: toIdx + 3 }});
    }}

    function loadTradeChart(idx, barChoice) {{
      if (!TRADES.length || (idx < 0 && currentIdx === -1)) return;
      var version = ++requestVersion;
      currentIdx = (idx + TRADES.length) % TRADES.length;
      var t = TRADES[currentIdx];
      if (requestedTrade.length || version > 1) {{
        var url = new URL(location.href);
        url.searchParams.set('trade', t.trade_id);
        history.replaceState(history.state, '', url);
      }}
      initChart();
      currentCandles = [];
      currentLevels = null;
      lookupByTime.clear();
      if (candleSeries) {{
        candleSeries.setData([]);
        candleSeries.setMarkers([]);
        tradeSeries.setData([]);
        volSeries.setData([]);
        applyChartLevels(t);
      }}
      ohlcEl.textContent = '';
      renderTradeHeader(t, null);

      // Highlight table row
      document.querySelectorAll('#dailyTradesTbody tr').forEach(function(tr) {{
        if (Number(tr.getAttribute('data-trade-idx')) === currentIdx) {{
          tr.classList.add('trade-row-active');
        }} else {{
          tr.classList.remove('trade-row-active');
        }}
      }});

      overlayEl.classList.remove('hidden');
      var qs = new URLSearchParams({{
        instId: t.raw_symbol,
        bar: barChoice || currentBar,
        entry_ms: String(t.entry_ms),
        exit_ms: String(t.exit_ms),
      }});

      fetch('/api/candles?' + qs.toString())
        .then(function(r) {{ return r.json(); }})
        .then(function(data) {{
          if (version !== requestVersion) return;
          overlayEl.classList.add('hidden');
          var candles = (data && data.candles) || [];
          currentLevels = (data && data.levels) || null;
          renderTradeHeader(t, data.bar || barChoice);

          if (!candles.length) {{
            ohlcEl.textContent = '该历史合约暂未获取到在线 K 线数据（仅展示真实交割明细）';
            candleSeries.setData([]);
            if (tradeSeries) tradeSeries.setData([]);
            volSeries.setData([]);
            applyChartLevels(t);
            return;
          }}
          currentCandles = candles;
          lookupByTime.clear();
          candles.forEach(function(c) {{ lookupByTime.set(c.time, c); }});

          var minClose = Math.min.apply(null, candles.map(function(c) {{ return c.close; }}));
          var precision = minClose >= 1000 ? 2 : (minClose >= 1 ? 4 : Math.min(10, Math.max(5, Math.ceil(-Math.log10(minClose)) + 4)));
          var minMove = Math.pow(10, -precision);
          candleSeries.applyOptions({{ priceFormat: {{ type: 'price', precision: precision, minMove: minMove }} }});

          candleSeries.setData(candles);
          volSeries.setData(candles.map(c => ({{
            time: c.time,
            value: c.volume,
            color: c.close >= c.open ? 'rgba(16, 185, 129, 0.22)' : 'rgba(244, 63, 94, 0.22)',
          }})));

          // Apply PriceLines (纯实线 New York Levels)
          applyChartLevels(t);

          // 核心重构：开平仓持仓实线轨迹线 (Trade Path Line)
          var entrySec = Math.floor(t.entry_ms / 1000);
          var exitSec = Math.floor(t.exit_ms / 1000);
          var entryBar = candles.reduce((a, b) => Math.abs(b.time - entrySec) < Math.abs(a.time - entrySec) ? b : a, candles[0]);
          var exitBar = candles.reduce((a, b) => Math.abs(b.time - exitSec) < Math.abs(a.time - exitSec) ? b : a, candles[candles.length - 1]);
          var pnlColor = t.is_liq ? '#EF4444' : (t.pnl_u >= 0 ? '#10B981' : '#F43F5E');

          if (tradeSeries) {{
            tradeSeries.applyOptions({{ color: pnlColor, lineWidth: 2, lineStyle: 0 }});
            var startT = Math.min(entryBar.time, exitBar.time);
            var endT = Math.max(entryBar.time, exitBar.time);
            var pathPoints = [];
            for (var ci = 0; ci < candles.length; ci++) {{
              var ct = candles[ci].time;
              if (ct >= startT && ct <= endT) {{
                var progress = (endT > startT) ? ((ct - startT) / (endT - startT)) : 1.0;
                var pv = t.entry_price + (t.exit_price - t.entry_price) * progress;
                pathPoints.push({{ time: ct, value: pv }});
              }}
            }}
            if (!pathPoints.length) {{
              pathPoints = [{{ time: entryBar.time, value: t.entry_price }}];
            }}
            tradeSeries.setData(pathPoints);
          }}

          // 极简 Marker: 无大箭头、无文字遮挡，仅小巧圆点
          var entryPos = t.side > 0 ? 'belowBar' : 'aboveBar';
          var exitPos = t.side > 0 ? 'aboveBar' : 'belowBar';
          var markers = [
            {{
              time: entryBar.time,
              position: entryPos,
              color: t.side > 0 ? '#3B82F6' : '#F59E0B',
              shape: 'circle',
              size: 0.8,
              text: '',
            }},
            {{
              time: exitBar.time,
              position: exitPos,
              color: pnlColor,
              shape: 'circle',
              size: 0.8,
              text: '',
            }}
          ];
          markers.sort((a, b) => a.time - b.time);
          candleSeries.setMarkers(markers);

          fitTradeWindow(t, candles);

          // Populate default readout with exit bar
          var last = exitBar || candles[candles.length - 1];
          var chg = last.open > 0 ? ((last.close - last.open) / last.open * 100) : 0;
          ohlcEl.innerHTML = (
            '<span>' + fmtCnTime(last.time) + '</span>' +
            '<span>开 <strong>' + fmtPx(last.open) + '</strong></span>' +
            '<span>高 <strong>' + fmtPx(last.high) + '</strong></span>' +
            '<span>低 <strong>' + fmtPx(last.low) + '</strong></span>' +
            '<span>收 <strong>' + fmtPx(last.close) + '</strong></span>' +
            '<span class="' + (chg >= 0 ? 'text-profit' : 'text-loss') + '">' + (chg >= 0 ? '+' : '') + chg.toFixed(2) + '%</span>'
          );
        }})
        .catch(function() {{
          if (version !== requestVersion) return;
          overlayEl.classList.add('hidden');
          ohlcEl.textContent = '历史 K 线加载失败，请稍后点击重试';
        }});
    }}

    // Toggle Buttons for Monday and Monthly levels
    if (toggleMonBtn) {{
      toggleMonBtn.addEventListener('click', function() {{
        showMondayLevels = !showMondayLevels;
        if (showMondayLevels) {{
          toggleMonBtn.style.backgroundColor = 'rgba(245, 158, 11, 0.15)';
          toggleMonBtn.style.borderColor = 'rgba(245, 158, 11, 0.35)';
          toggleMonBtn.style.color = '#F59E0B';
        }} else {{
          toggleMonBtn.style.backgroundColor = 'transparent';
          toggleMonBtn.style.borderColor = 'var(--border-subtle)';
          toggleMonBtn.style.color = 'var(--text-muted)';
        }}
        if (TRADES[currentIdx]) {{
          applyChartLevels(TRADES[currentIdx]);
        }}
      }});
    }}

    if (toggleMonthBtn) {{
      toggleMonthBtn.addEventListener('click', function() {{
        showMonthlyLevels = !showMonthlyLevels;
        if (showMonthlyLevels) {{
          toggleMonthBtn.style.backgroundColor = 'rgba(168, 85, 247, 0.15)';
          toggleMonthBtn.style.borderColor = 'rgba(168, 85, 247, 0.35)';
          toggleMonthBtn.style.color = '#A855F7';
        }} else {{
          toggleMonthBtn.style.backgroundColor = 'transparent';
          toggleMonthBtn.style.borderColor = 'var(--border-subtle)';
          toggleMonthBtn.style.color = 'var(--text-muted)';
        }}
        if (TRADES[currentIdx]) {{
          applyChartLevels(TRADES[currentIdx]);
        }}
      }});
    }}

    // Bind table row clicks
    function bindRowClicks() {{
      document.querySelectorAll('#dailyTradesTbody tr').forEach(function(tr) {{
        tr.onclick = function(event) {{
          if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          var idx = Number(tr.getAttribute('data-trade-idx'));
          loadTradeChart(idx, currentBar);
          document.getElementById('tvWorkbenchSection').scrollIntoView({{ behavior: 'smooth', block: 'nearest' }});
        }};
      }});
    }}
    bindRowClicks();

    // Table Interactive Sorting
    var tbody = document.getElementById('dailyTradesTbody');
    var currentSortKey = null;
    var currentSortAsc = false;
    var originalRows = tbody ? Array.from(tbody.querySelectorAll('tr')) : [];

    function doSort(key, forceAsc) {{
      if (!tbody) return;
      if (forceAsc !== undefined) {{
        currentSortAsc = forceAsc;
      }} else if (currentSortKey === key) {{
        currentSortAsc = !currentSortAsc;
      }} else {{
        currentSortAsc = false;
      }}
      currentSortKey = key;

      document.querySelectorAll('th[data-sort]').forEach(function(th) {{
        var icon = th.querySelector('.sort-icon');
        if (!icon) return;
        if (th.getAttribute('data-sort') === key) {{
          icon.textContent = currentSortAsc ? '▲' : '▼';
          icon.classList.remove('opacity-40');
        }} else {{
          icon.textContent = '↕';
          icon.classList.add('opacity-40');
        }}
      }});

      if (key === 'reset') {{
        currentSortKey = null;
        originalRows.forEach(function(r) {{ tbody.appendChild(r); }});
        bindRowClicks();
        return;
      }}

      var rows = Array.from(tbody.querySelectorAll('tr'));
      rows.sort(function(a, b) {{
        var va = a.getAttribute('data-' + key);
        var vb = b.getAttribute('data-' + key);
        var numA = parseFloat(va);
        var numB = parseFloat(vb);
        var res = 0;
        if (!isNaN(numA) && !isNaN(numB)) {{
          res = numA - numB;
        }} else {{
          res = String(va || '').localeCompare(String(vb || ''));
        }}
        return currentSortAsc ? res : -res;
      }});
      rows.forEach(function(r) {{ tbody.appendChild(r); }});
      bindRowClicks();
    }}

    document.querySelectorAll('th[data-sort]').forEach(function(th) {{
      th.addEventListener('click', function() {{
        doSort(th.getAttribute('data-sort'));
      }});
    }});

    var qLoss = document.getElementById('quickSortLossBtn');
    if (qLoss) qLoss.addEventListener('click', function() {{ doSort('pnl', true); }});
    var qWin = document.getElementById('quickSortWinBtn');
    if (qWin) qWin.addEventListener('click', function() {{ doSort('pnl', false); }});
    var qReset = document.getElementById('quickSortResetBtn');
    if (qReset) qReset.addEventListener('click', function() {{ doSort('reset'); }});

    // Bind timeframe buttons
    document.querySelectorAll('.bar-btn').forEach(function(btn) {{
      btn.addEventListener('click', function() {{
        currentBar = btn.getAttribute('data-bar');
        document.querySelectorAll('.bar-btn').forEach(b => b.classList.remove('filter-tab-active'));
        btn.classList.add('filter-tab-active');
        loadTradeChart(currentIdx, currentBar);
      }});
    }});

    document.getElementById('prevTradeBtn').addEventListener('click', function() {{
      loadTradeChart(currentIdx - 1, currentBar);
    }});
    document.getElementById('nextTradeBtn').addEventListener('click', function() {{
      loadTradeChart(currentIdx + 1, currentBar);
    }});
    document.getElementById('resetZoomBtn').addEventListener('click', function() {{
      if (TRADES[currentIdx] && currentCandles.length) {{
        fitTradeWindow(TRADES[currentIdx], currentCandles);
      }}
    }});

    if (currentIdx >= 0) {{
      loadTradeChart(currentIdx, currentBar);
    }} else {{
      headerEl.textContent = '未找到这笔成交，可在下方明细中重新选择。';
      counterEl.textContent = '— / ' + TRADES.length;
      document.querySelectorAll('.trade-row-active').forEach(function(row) {{ row.classList.remove('trade-row-active'); }});
      overlayEl.classList.add('hidden');
    }}
  }})();
</script>
"""
            extra_head = '<script src="/vendor/lightweight-charts.standalone.production.js"></script>'
            (out_dir / "index.html").write_text(
                render_article_design(render_shell(p["title"], body, extra_head=extra_head)),
                encoding="utf-8",
            )

        else:
            pnl_val = p.get("pnl_u")
            pnl_badge = ""
            if pnl_val is not None:
                pnl_badge = f'<span class="font-mono-num text-sm font-semibold {_pnl_cls(pnl_val)}">{pnl_val:+.2f} U</span>'
            body = f"""
<article class="animate-in min-w-0">
  <div class="mb-6">
    <a href="/" class="inline-flex items-center gap-1.5 text-xs text-muted hover:text-current mb-4 transition-colors">
      <span>← 返回时间流</span>
    </a>
    <div class="flex items-center justify-between gap-2 mb-2">
      <div class="flex items-center gap-2">
        <span class="tag-pill">{_esc(p['tag'])}</span>
        <span class="font-mono-num text-xs text-muted">{_esc(p['date'])}</span>
      </div>
      {pnl_badge}
    </div>
    <h1 class="text-xl sm:text-2xl font-bold tracking-tight">{_esc(p['title'])}</h1>
  </div>

  <div class="surface-card p-6 sm:p-8 text-[15px] leading-relaxed">
    {_simple_md_to_html(p.get('body_md', ''))}
  </div>
</article>
"""
            (out_dir / "index.html").write_text(
                render_article_design(render_shell(p["title"], body)), encoding="utf-8"
            )


def build_rss_and_search(dist_dir: Path, all_posts: list[dict[str, Any]]) -> None:
    search_items = []
    rss_items = []
    for p in all_posts:
        search_items.append(
            {
                "title": p["title"],
                "date": p["date"],
                "tag": p["tag"],
                "summary": p["summary"],
                "url": p["url"],
                "pnl_u": p.get("pnl_u"),
            }
        )
        rss_items.append(
            f"""    <item>
      <title>{_esc(p['title'])}</title>
      <link>https://blog.spikeok.com{p['url']}</link>
      <guid>https://blog.spikeok.com{p['url']}</guid>
      <pubDate>{_esc(p['date'])}</pubDate>
      <description>{_esc(p['summary'])}</description>
    </item>"""
        )

    (dist_dir / "search.json").write_text(
        json.dumps(search_items, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    rss_xml = f"""<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0">
  <channel>
    <title>Spike Journal · 实盘交易手记</title>
    <link>https://blog.spikeok.com/</link>
    <description>OKX 实盘交割复盘与交易思考</description>
{chr(10).join(rss_items[:50])}
  </channel>
</rss>
"""
    (dist_dir / "index.xml").write_text(rss_xml, encoding="utf-8")
