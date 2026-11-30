"""Render every filled BTC/ETH/XAU signal entry of the Monday MA6 retest.

Review-only charts: they show post-entry outcomes and are never signals or
training inputs. One single-panel chart per native entry (shared by the three
exit modes), spanning the trigger week's Monday through the last leg's exit.
Bars are aggregated from the replay's own 5m frame to the finest of
15m/30m/1h/2h/4h/1D that keeps at most 220 candles; the six MAs are the
completed-15m values sampled at each candle's close. Marked on the chart: the
Monday range, both 1.618 levels, first touch, the submission after the four
confirming closes, the limit fill, frozen stop, risk/target boxes and each
target leg's exit with its R. Prices, legs and R come from the frozen report
ledger (artifacts/.../report-data/trades.csv.gz); nothing is replayed.
"""
from __future__ import annotations
import html
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from yoyo.datasets.ma_rope_filter import SIX_MA_COLUMNS
from yoyo.evaluation.monday_ma6_charts import COLORS, mas15
from yoyo.evaluation.monday_ma6_retest import EXP, ART, source_jobs, source_frame
from yoyo.evaluation.monday_ma6_analysis import read

SYMBOLS = {'BTCUSDT': 'BTC', 'ETHUSDT': 'ETH', 'XAUUSD': '黄金'}
FOLDERS = {'BTCUSDT': 'BTC', 'ETHUSDT': 'ETH', 'XAUUSD': 'XAU'}  # ASCII so the copy opens from Windows file:// paths
OUT = ART/'主流品种全部成交K线'
RULES = [('15min', '15分钟'), ('30min', '30分钟'), ('1h', '1小时'), ('2h', '2小时'), ('4h', '4小时'), ('1D', '日线')]
REASON = {1: '止损', 4: '止盈', 0: '边界未决'}
WIN, LOSS, INK = '#059669', '#dc2626', '#111827'


def bars(f, h, start, end):
    """Finest rule with <=220 candles; MAs are the completed-15m values at each candle's close."""
    window = f[(f.index >= start) & (f.index < end)]
    for rule, name in RULES:
        k = window.resample(rule, label='left', closed='left').agg(
            {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'}).dropna()
        if len(k) <= 220:
            break
    ma = h[list(SIX_MA_COLUMNS)].resample(rule, label='left', closed='left').last()
    return k.join(ma), rule, name


def position(frame, when):
    return int(np.clip(frame.index.searchsorted(pd.Timestamp(when), side='right')-1, 0, len(frame)-1))


def entries():
    t = read(ART/'report-data/trades.csv.gz')
    t = t[t.population.eq('signal') & t.symbol.isin(list(SYMBOLS))]
    rows = []
    for parent, g in t.groupby('parent_id', sort=False):
        by = {r['exit_mode']: r for r in g.to_dict('records')}
        base = dict(by['monday_full'])
        base['legs'] = [dict(name=name, exit=pd.Timestamp(by[mode]['exit_interval_start']),
                             price=by[mode]['exit_price'], reason=int(by[mode]['reason']), r=by[mode]['return_r'])
                        for name, mode in [('周一对侧', 'monday_full'), ('另一侧1.618', 'opposite_1618_full')]]
        base['half_r'] = by['half_each']['return_r']
        rows.append(base)
    return sorted(rows, key=lambda r: (r['symbol'], pd.Timestamp(r['entry_interval_start'])))


def render(r, f, h, image, number):
    long = r['side'] == 1
    touch = pd.Timestamp(r['first_touch_at']); submit = pd.Timestamp(r['submitted_at'])
    fill = pd.Timestamp(r['entry_interval_start']); last_exit = max(leg['exit'] for leg in r['legs'])
    monday = pd.Timestamp(r['week']).tz_localize('America/New_York').tz_convert('UTC')
    span = last_exit-monday
    k, rule, rule_name = bars(f, h, monday, last_exit+max(span*.08, pd.Timedelta(hours=6)))
    x = np.arange(len(k))

    fig, ax = plt.subplots(figsize=(16, 8.4))
    # Monday range: shade the Monday candles, extend H/L across the chart.
    m0, m1 = position(k, monday), position(k, monday+pd.Timedelta(days=1)-pd.Timedelta(minutes=1))
    ax.axvspan(m0-.5, m1+.5, color='#e0e7ff', alpha=.6, zorder=0)

    # Risk / target boxes over the holding period.
    j0, j1 = position(k, fill), position(k, last_exit)
    ax.add_patch(Rectangle((j0, min(r['entry'], r['stop'])), max(j1-j0, 1), abs(r['entry']-r['stop']),
                           facecolor=LOSS, alpha=.13, lw=0, zorder=1))
    for target, alpha in [(r['target_monday'], .13), (r['target_far'], .06)]:
        lo, hi = sorted([r['entry'], target]) if target == r['target_monday'] else sorted([r['target_monday'], target])
        ax.add_patch(Rectangle((j0, lo), max(j1-j0, 1), hi-lo, facecolor=WIN, alpha=alpha, lw=0, zorder=1))

    # Candles and six MAs.
    w = .62
    for i, (o, hi, lo, c) in enumerate(k[['open', 'high', 'low', 'close']].to_numpy()):
        color = '#16a34a' if c >= o else '#e11d48'
        ax.vlines(i, lo, hi, color=color, lw=.9, zorder=3)
        ax.add_patch(Rectangle((i-w/2, min(o, c)), w, max(abs(c-o), (k.high.max()-k.low.min())*.0008),
                               facecolor=color, edgecolor=color, lw=.4, zorder=3))
    for col, color in zip(SIX_MA_COLUMNS, COLORS):
        ax.plot(x, k[col], color=color, lw=1.1, alpha=.9, zorder=2, label=col)

    # Price levels, labelled on the right edge.
    upper, lower = ('另一侧1.618（目标2）', '下方1.618（触发）') if long else ('上方1.618（触发）', '另一侧1.618（目标2）')
    hi_name, lo_name = ('周一高（目标1）', '周一低（近侧边界）') if long else ('周一高（近侧边界）', '周一低（目标1）')
    upper_px, lower_px = (r['target_far'], r['level']) if long else (r['level'], r['target_far'])
    levels = [(upper_px, upper, '#7c3aed', '--'), (r['monday_high'], hi_name, '#4338ca', '-'),
              (r['monday_low'], lo_name, '#4338ca', '-'), (lower_px, lower, '#7c3aed', '--'),
              (r['entry'], '入场', INK, '-'), (r['stop'], '止损', LOSS, '-')]
    lo_view = min(k.low.min(), r['stop'], r['entry']); hi_view = max(k.high.max(), r['stop'], r['entry'])
    pad = (hi_view-lo_view)*.06; ax.set_ylim(lo_view-pad, hi_view+pad*1.6); ax.set_xlim(-1, len(k)+.5)
    y0, y1 = ax.get_ylim(); shown, outside = [], []
    for price, name, color, ls in levels:
        if y0 <= price <= y1:
            ax.axhline(price, color=color, lw=1.1 if name in ('入场', '止损') else .9, ls=ls, alpha=.85, zorder=2)
            shown.append([price, f'{name} {price:.6g}', color])
        else:
            outside.append(f'{name} {price:.6g}')
    shown.sort(key=lambda s: s[0]); gap = (y1-y0)*.045; last = -np.inf
    for s in shown:
        s.append(max(s[0], last+gap)); last = s[3]
    for price, text, color, y in shown:
        ax.text(1.005, y, text, transform=ax.get_yaxis_transform(), fontsize=10, color=color, va='center')
    if outside:
        ax.text(.005, .99, '图外价位：'+'；'.join(outside), transform=ax.transAxes, fontsize=9.5, color='#64748b', va='top')

    # Key events: labels sit above the frame in two staggered rows, clear of in-chart labels.
    fig.subplots_adjust(left=.04, right=.86, top=.84, bottom=.07)
    jt, js = position(k, touch), position(k, submit)
    renderer = fig.canvas.get_renderer(); rows = [[], []]
    for j, text, color, line in [(m0, '周一区间', '#4338ca', False), (jt, '① 首次触价 1.618', '#2563eb', True),
                                 (js, f"② {'站上' if long else '跌破'}六线+3根确认→挂单", '#d97706', True)]:
        if line:
            ax.axvline(j, color=color, lw=1, ls=':', zorder=2)
        label = ax.text(j, 1.008, text, transform=ax.get_xaxis_transform(), fontsize=10.5, color=color, va='bottom',
                        ha='right' if j > len(k)*.7 else 'left', clip_on=False)
        for row, y in enumerate([1.008, 1.05]):
            label.set_y(y); box = label.get_window_extent(renderer)
            if not any(box.overlaps(b) for b in rows[row]):
                break
        rows[row].append(box)
    ax.scatter([jt], [r['level']], s=70, facecolor='white', edgecolor='#2563eb', lw=2, zorder=7)
    ax.scatter([j0], [r['entry']], marker='^' if long else 'v', s=170, color=INK, edgecolor='white', zorder=8)
    # Fill label toward the targets; exit labels beyond their exit price, so the two never meet.
    ax.annotate('③ 回踩成交', (j0, r['entry']), xytext=(-8, 16 if long else -16), textcoords='offset points',
                ha='right', va='bottom' if long else 'top', fontsize=10.5, color=INK, fontweight='bold',
                bbox=dict(facecolor='white', alpha=.9, edgecolor='none', pad=1.2), zorder=8)
    legs = r['legs']
    if legs[0]['exit'] == legs[1]['exit'] and legs[0]['reason'] == legs[1]['reason']:
        legs = [dict(legs[0], name='两条腿')]
    for n, leg in enumerate(legs):
        j = position(k, leg['exit']); hit = leg['reason'] == 4; color = WIN if hit else LOSS
        ax.scatter([j], [leg['price']], marker='*' if hit else 'X', s=260 if hit else 140, color=color,
                   edgecolor='white', lw=.8, zorder=8)
        above = leg['price'] > r['entry']
        ax.annotate(f"④ {leg['name']}{REASON.get(leg['reason'], '')} {leg['r']:+.2f}R", (j, leg['price']),
                    xytext=(-10, (18+22*n)*(1 if above else -1)), textcoords='offset points', ha='right',
                    va='bottom' if above else 'top', fontsize=11, color=color, fontweight='bold',
                    bbox=dict(facecolor='white', alpha=.92, edgecolor=color, lw=.8, pad=1.5), zorder=9)

    # Axes and header.
    ticks = np.unique(np.linspace(0, len(k)-1, 9, dtype=int))
    fmt = '%m-%d' if rule == '1D' else '%m-%d %H:%M'
    ax.set_xticks(ticks, k.index[ticks].tz_convert('Asia/Shanghai').strftime(fmt), fontsize=10)
    ax.tick_params(axis='y', labelsize=10); ax.grid(alpha=.12)
    for spine in ax.spines.values():
        spine.set_color('#cbd5e1')
    ax.legend(loc='lower left', ncol=6, fontsize=8.5, framealpha=.85)
    asset = SYMBOLS[r['symbol']]; basis = '毛R' if r['symbol'] == 'XAUUSD' else '净R'
    result = '  ·  '.join(f"{leg['name']} {leg['r']:+.2f}R（{REASON.get(leg['reason'], '')}）" for leg in r['legs'])
    tone = WIN if r['half_r'] > 0 else LOSS
    fig.suptitle(f"{asset} #{number:02d}  {'多头' if long else '空头'}  入场 {fill.tz_convert('Asia/Shanghai'):%Y-%m-%d %H:%M}"
                 f"  ｜  各半 {r['half_r']:+.2f}{basis}", x=.04, ha='left', fontsize=17, fontweight='bold', color=tone)
    stop_pct = abs(r['entry']-r['stop'])/r['entry']*100
    fig.text(.04, .912, f"{result}    |    止损距离 {stop_pct:.2f}%    |    {rule_name}K线，北京时间；"
             f"红框=止损风险，绿框=到目标1/目标2", fontsize=11, color='#334155')
    fig.savefig(image, dpi=125, facecolor='#fff'); plt.close(fig)


def gallery(records):
    cards = {}
    for rec in records:
        tone = 'win' if rec['half_r'] > 0 else 'loss'
        cards.setdefault(rec['asset'], []).append(
            f'<figure class="{tone}" data-tone="{tone}"><a href="{html.escape(rec["image"])}" target="_blank">'
            f'<img loading="lazy" src="{html.escape(rec["image"])}"></a></figure>')
    sections = ''.join(f'<h2>{asset}（{len(c)} 笔）</h2><div class="grid">{"".join(c)}</div>' for asset, c in cards.items())
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>主流品种成交K线</title>
<style>body{{margin:0;padding:16px 24px;background:#f8fafc;color:#0f172a;font:14px -apple-system,PingFang SC,"Microsoft YaHei",sans-serif}}
h1{{font-size:20px;margin:4px 0}} h2{{font-size:17px;margin:24px 0 8px}} p{{color:#475569;margin:4px 0 12px}}
.bar button{{margin-right:6px;padding:4px 12px;border:1px solid #cbd5e1;background:#fff;border-radius:6px;cursor:pointer}}
.bar button.on{{background:#0f172a;color:#fff}} .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(860px,1fr));gap:16px}}
figure{{margin:0;background:#fff;border:1px solid #e2e8f0;border-left:5px solid #94a3b8;border-radius:6px;overflow:hidden}}
figure.win{{border-left-color:#059669}} figure.loss{{border-left-color:#dc2626}} img{{width:100%;display:block}}
@media (max-width:900px){{.grid{{grid-template-columns:1fr}}body{{padding:12px 16px}}}}</style></head><body>
<h1>周一1.618六均线回踩：BTC / ETH / 黄金 每单一张图</h1>
<p>①首次触价 ②站上/跌破六线并连续3根确认后挂单 ③回踩成交 ④两条目标腿各自退出。加密为扣费净R，黄金为毛R。点击图片看原尺寸。</p>
<div class="bar"><button class="on" data-f="all">全部</button><button data-f="win">各半为正</button><button data-f="loss">各半为负</button></div>
{sections}
<script>document.querySelectorAll('.bar button').forEach(b=>b.onclick=()=>{{
document.querySelectorAll('.bar button').forEach(x=>x.classList.toggle('on',x===b));
document.querySelectorAll('figure').forEach(f=>f.style.display=(b.dataset.f==='all'||f.dataset.tone===b.dataset.f)?'':'none')}})</script>
</body></html>'''


def main():
    cfg = json.loads((EXP/'config.json').read_text()); jobs = dict(source_jobs(cfg)); rows = entries()
    records = []
    for symbol in SYMBOLS:
        folder = OUT/FOLDERS[symbol]; folder.mkdir(parents=True, exist_ok=True)
        f, _ = source_frame(symbol, jobs[symbol]); h = mas15(f, symbol)
        mine = [r for r in rows if r['symbol'] == symbol]
        for n, r in enumerate(mine, 1):
            fill = pd.Timestamp(r['entry_interval_start'])
            name = f"{n:02d}-{fill.tz_convert('Asia/Shanghai'):%Y%m%d-%H%M}-{'long' if r['side'] == 1 else 'short'}.png"
            render(r, f, h, folder/name, n)
            records.append(dict(asset=SYMBOLS[symbol], image=str((folder/name).relative_to(OUT)), half_r=r['half_r']))
        print(f'{symbol}: {len(mine)} charts', flush=True)
    (OUT/'index.html').write_text(gallery(records), encoding='utf-8')
    print(OUT/'index.html')


if __name__ == '__main__':
    main()
