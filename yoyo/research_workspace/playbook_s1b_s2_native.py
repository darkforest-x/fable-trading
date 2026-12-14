"""Check old event identity against the actual installed Swift M1 state machine.

The bridge is appended in the same source file to call private engine methods.
Compiled binaries and raw hourly buffers are temporary. No application edits.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.research_workspace.playbook_s1b_s2 import D, H, OUT

BRIDGE = r"""
extension PlaybookModelV3Engine {
    static func audit(_ f: String) throws {
        let buf = try Data(contentsOf: URL(fileURLWithPath: f + ".bin"))
        let rows = try JSONDecoder().decode([[Int]].self, from: Data(contentsOf: URL(fileURLWithPath: f + ".json")))
        let bars: [Candle] = buf.withUnsafeBytes { raw in
            let p = raw.bindMemory(to: Double.self)
            return stride(from: 0, to: p.count, by: 5).map { i in
                Candle(time:p[i], open:p[i+1], high:p[i+2], low:p[i+3], close:p[i+4])
            }
        }
        let (e20, e50) = computeEMA20_50(bars)
        let (sh, sl) = precomputeCausalSwings22(bars:bars, periodSeconds:3600)
        for row in rows {
            let start = Double(row[1]), lock = start + 86400
            let monday = bars[row[2]..<row[3]]
            let wk = V19WeekRange(weekKey:String(row[0]), startTime:start, readyTime:lock,
                expiresTime:Double(row[4]), high:monday.map(\.high).max()!, low:monday.map(\.low).min()!)
            let rg = PlaybookV3MotherRange(from:wk)
            let long = row[5] == 1, sw = row[6], pivot = row[7], cut = row[8]
            let hit = long ? bars[sw].low < rg.lower1618 : bars[sw].high > rg.upper1618
            let kind = classifyM1Kind(isLong:long, swept1618:hit, sweepIdx:sw, r0:row[3],
                bars:bars, ema20:e20, ema50:e50, range:rg)
            let state = runM1CausalTracker(range:rg, bars:bars, endIdx:cut, step:3600, isSH:sh, isSL:sl)
            let waves = long ? state.longConfirmed : state.shortConfirmed
            let same = waves.first { $0.sweepIdx == sw && $0.msbIdx == pivot }
            let stamp = same?.confirmedIdx ?? -1
            let status = stamp == cut ? "exact" : stamp >= 0 ? "earlier" :
                waves.contains(where: { $0.sweepIdx == sw }) ? "other_pivot" : "no_same_wave"
            print(row[0], kind.rawValue, status, stamp >= 0 ? Int((bars[stamp].time+3600)*1000) : -1,
                  same?.anchorBound ?? -1, separator:",")
        }
    }
}
while let name = readLine() { try PlaybookModelV3Engine.audit(name) }
"""


def request(r, ts):
    """Convert an original sweep, pivot and MSB close to native 1h indices."""
    clocks = [r.sweep_open_ms, r.msb_open_ms, r.confirm_close_ms-H]
    indices = ts.searchsorted(clocks)
    if not np.array_equal(ts[indices], clocks) or indices[1] >= indices[0] or indices[0]>=indices[2]:
        raise ValueError("Unmatched or inverted event clock")
    m, a = ts.searchsorted([r.mon_start, r.mon_start+24*H])
    return [int(r.Index), int(r.mon_start//1000), int(m), int(a), int(r.expires_ms//1000),
            int(r.side), *map(int,indices)]


def verify(p, dst):
    from yoyo.research_workspace import playbook_window
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        playbook_window.build(work)
        src = (work/"Source.swift").read_text()
        (work/"main.swift").write_text(src + "\n" + BRIDGE)
        subprocess.run(["swiftc","-O",str(work/"main.swift"),"-o",str(work/"check")],check=True)
        inputs = []
        for k, (sym, group) in enumerate(p.groupby("symbol")):
            prefix = work / str(k)
            with np.load(D/"data_1h"/(sym+".npz")) as z:
                ts = z["ts"]
                end = ts.searchsorted(group.confirm_close_ms.max()-H,side="right")
                np.column_stack([ts[:end]/1000]+[z[x][:end] for x in ("open","high","low","close")]).astype("<f8").tofile(prefix.with_suffix(".bin"))
            rows = [request(r,ts) for r in group.itertuples()]
            prefix.with_suffix(".json").write_text(json.dumps(rows))
            inputs.append(str(prefix))
        with (work/"result.csv").open("w") as out:
            subprocess.run([str(work/"check")],input="\n".join(inputs)+"\n",text=True,stdout=out,check=True)
        ans = pd.read_csv(work/"result.csv",names=["i","swift_kind","wave","native_close_ms","native_anchor"]).set_index("i")
    if len(ans)!=len(p) or not ans.index.is_unique or set(ans.index)!=set(p.index):
        raise ValueError("Missing native rows")
    saved = p[["sig_key","v3_kind","confirm_close_ms"]].join(ans)
    saved["same_kind"] = saved.v3_kind == saved.swift_kind
    saved.to_parquet(dst,index=False)
    print("Swift source",hashlib.sha256(src.encode()).hexdigest())
    print(pd.crosstab(saved.wave,saved.same_kind))
    return saved


if __name__ == "__main__":
    verify(pd.read_parquet(OUT/"labels_632.parquet"),OUT/"swift_632.parquet")
