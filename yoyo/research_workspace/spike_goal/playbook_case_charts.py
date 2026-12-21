"""Export static chart examples and read-only aggregates from the two sealed path studies.

Run with .venv/bin/python -m yoyo.research_workspace.spike_goal.playbook_case_charts DIR.
M3 cases illustrate specific paths. For other codes use one positive and one
negative completed structure example near the median return of its sign.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import gzip
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.ticker import MaxNLocator
import numpy as np

from . import capital as c, observe as o

DATA = o.ROOT / "experiments/active"
FIRST = DATA / "exp-spike-mac-v6-m3-excursions-okx26-20261221-v1/okx26-m3-excursions.json.gz"
SECOND = DATA / "exp-spike-playbook-paths-okx26-20261221-v1/okx26-playbook-paths.json.gz"
CASES = {("BNB", 1773363900000), ("SOL", 1781759100000), ("ETH", 1778073600000),
         ("SOL", 1794192600000), ("ADA", 1782882300000), ("XRP", 1780718700000),
         ("ETH", 1777845000000), ("ENA", 1794187200000)}
TZ = timezone(timedelta(hours=8))
FONT = FontProperties(fname="/System/Library/Fonts/Hiragino Sans GB.ttc")
BG, TEXT, MUTED = "#0c1723", "#e4eff7", "#9cb0c3"
UP, DOWN, CYAN, GOLD = "#42d3ae", "#ff7c88", "#8acfff", "#f0be71"


def coin(r):
    return r["symbol"].split("-")[0]


def picks(rows):
    pools = defaultdict(list)
    for r in rows:
        a = r["labels"][0]
        if r["arm"] == "structure" and (coin(r), r["time"]) in CASES:
            yield r
        if r["arm"] == "V4.2" and a.get("mfe") is not None and a["net"] != 0:
            if max(t for t, _ in r["exits"]) <= r["time"] + 86400000:
                pools[r["code"], a["net"] > 0].append(r)
    assert len(pools) == 12
    for k, pool in sorted(pools.items()):
        med = np.median([r["labels"][0]["net"] for r in pool])
        yield min(pool, key=lambda r: abs(r["labels"][0]["net"]-med))


def price(v):
    return f"{v:,.{max(2, 4-int(np.floor(np.log10(v))))}f}".rstrip("0").rstrip(".")


def draw(root, r, frame):
    a, side, t, entry = r["labels"][0], r["side"], r["time"], r["price"]
    start = datetime.fromtimestamp(t/1000, TZ)
    i = frame.index.get_loc(start)
    q = frame.iloc[i-47:i+289]
    assert len(q) == 336 and np.isclose(q.close.iloc[47], entry, rtol=1e-13, atol=0)
    o1, h, l, close = q.to_numpy().T
    hi, lo = h[48:].max(), l[48:].min()
    fav, adv = (hi, lo) if side == 1 else (lo, hi)
    assert abs(max(0., side*(fav/entry-1))-a["mfe"]) < 1e-12
    assert abs(max(0., side*(1-adv/entry))-a["mae"]) < 1e-12
    x = np.arange(-47, 289)
    fig = plt.figure(figsize=(14, 6.25), dpi=120, facecolor=BG)
    ax = fig.add_axes([.09,.154,.815,.61], facecolor=BG)
    def note(x, y, text, color, size, **kw):
        fig.text(x, y, text, color=color, fontproperties=FONT, fontsize=size, **kw)
    stage = {"break": "直接突破", "pullback": "首次回踩", "plan": "原生计划"}[r["stage"]]
    name = f'{r["code"]}   {coin(r)} / USDT     {stage} {"做多" if side == 1 else "做空"}'
    note(.03,.915,name,TEXT,19)
    note(.967,.922, f'OKX   /   5 min     ·     {start:%Y-%m-%d %H:%M}  UTC+8', MUTED,12,ha="right")
    note(.03,.819, "入场  " + price(entry), CYAN,14)
    note(.28,.819, f'最大浮盈  +{a["mfe"]:.2%}', UP,14)
    note(.52,.819, f'最大浮亏  -{a["mae"]:.2%}', DOWN,14)
    note(.967,.819, ("24h 净收益" if r["stage"]!="plan" else "原计划净收益")+f'  {a["net"]:+.2%}',
         UP if a["net"]>0 else DOWN,14,ha="right")
    low, high = min(l),max(h)
    pad = (high-low)*.23
    ax.set(xlim=(-49,293),ylim=(low-pad, high+pad))
    ax.axvspan(-49,0,color="#24364b",alpha=.44,zorder=0)
    for idx in ax.spines.values():
        idx.set_visible(False)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=6))
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:,.6g}")
    ax.set_xticks([-48,0,72,144,216,288],["−4 h","0","+6 h","+12 h","+18 h","+24 h"])
    ax.tick_params(length=0, pad=9, labelsize=11, colors=MUTED)
    ax.grid(color="#243446",lw=.65,zorder=0)
    colors = np.where(close>=o1,"#88c5e9","#517598")
    ax.vlines(x,l,h,color=colors,lw=.92)
    ax.vlines(x,o1,close,color=colors,lw=1.8)
    ax.axvline(0,color=CYAN,ls="--",lw=1)
    ax.hlines(entry,0,293,color=CYAN,lw=1.15,linestyle="--")
    ax.scatter([0],[entry],s=64,color=CYAN,edgecolor=BG,zorder=6)
    if r["stage"] != "plan":
        neck = entry*(1-side*r["geom"][0])
        ax.axhline(neck,color=GOLD,lw=1.1,ls=(0,(4,4)))
        caption = "原颈线  " + price(neck)
        if r.get("wick"):
            caption += "     ·     回踩极值  " + price(r["wick"])
            ax.hlines(r["wick"], 0, 288, color=DOWN, lw=1, linestyle=":")
        else:
            ext = entry*(1+side*r["geom"][1])
            if low < ext < high:
                ax.hlines(ext, 0, 288, color=UP, lw=1, linestyle=":")
                caption += "     ·     1.618  " + price(ext)
        ax.scatter([288],[close[-1]],s=49,color=TEXT,marker="D",edgecolor=BG,zorder=5)
        leg = "◆  24h 收盘"
    else:
        caption = "原止损  " + price(r["stop"])
        if low-pad <= r["stop"] <= high+pad:
            ax.hlines(r["stop"],0,288,color=GOLD,lw=1.1,linestyle="--")
        else:
            caption += "（图外）"
        for end,v in r["exits"]:
            ax.scatter([(end-t)/o.FIVE],[v],s=52,color=TEXT,marker="D",edgecolor=BG,zorder=6)
        leg = "◆  原计划出场"
    for bar, v, color, k, sign in [(a["fm"],fav,UP,"MFE",side),(a["am"],adv,DOWN,"MAE",-side)]:
        at = v if bar else entry
        ax.scatter([bar],[at],s=58,color=color,edgecolor=BG,zorder=5)
        target = min(270,max(13,bar))
        ax.annotate(f"{k}   {price(at)}", (bar,at), (target,(high+pad*.6 if sign==1 else low-pad*.6)),
                    fontsize=11.5, color=color,ha="center",va="center",weight="semibold",
                    arrowprops=dict(arrowstyle="-",color=color,lw=1,shrinkA=5,shrinkB=5))
    note(.03,.034,caption,GOLD,11.5)
    note(.967,.034,leg+"     ·     极值取入场后 24h 的高低价，未扣费",MUTED,11.5,ha="right")
    file = f'{r["code"]}-{coin(r)}-{t}.png'
    fig.savefig(root/file,facecolor=BG)
    plt.close(fig)
    return dict(file=file, symbol=coin(r), stage=r["stage"], code=r["code"],
                date=start.strftime("%Y-%m-%d %H:%M"), net=a["net"], mfe=a["mfe"], mae=a["mae"])


def main(root):
    assert o.sha(FIRST) == "76bf073dd611fa07d67429b943f6dfb3acb0b424d23ebbf56e0fad1e4368099e"
    assert o.sha(SECOND) == "e7c77e7dba0bd8ff380e0c8a6f4ac1078f93babb86d4d5ea9a9be6f339c51d67"
    meta, data = [json.loads(gzip.decompress(p.read_bytes())) for p in (FIRST, SECOND)]
    selected = list(picks(data["rows"]))
    assert len(selected) == 20
    root.mkdir(exist_ok=True, parents=True)
    charts = []
    for s in sorted({r["symbol"] for r in selected}):
        info = meta["instruments"][s]
        frame, digest = c.bars(s, info["start"], meta["windows"]["recent"][1])
        assert digest == info["ohlc"]
        charts.extend(draw(root,r,frame) for r in selected if r["symbol"] == s)
    # Browser payload: aggregate numbers and case identifiers only.
    summary = {}
    for k,g in data["summary"].items():
        group = {}
        for key in ("all","paired","random","path_paired","path_random"):
            group[key] = {f:round(v,8) if isinstance(v,float) else v for f,v in g[key].items()
                          if f in ("n","paths","win","pf","payoff","net","mfe","mae","up","first","red")}
        summary[k] = dict(group, account=g["account"])
    (root/"study.json").write_text(json.dumps(dict(summary=summary,charts=charts),
                                   allow_nan=False, separators=(",",":"))+"\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
