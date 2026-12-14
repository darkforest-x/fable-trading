"""Follow closed-bar Playbook setups after native alerts (no order simulation).

Inputs are growing prefixes of confirmed exchange candles. A chart annotation,
a possible execution and a recorded decision are separate events. Source:
docs/playbook/data.js, NY Monday protocol and the owner's M1-D clarification.
"""

from __future__ import annotations

from dataclasses import dataclass

HOUR = 3_600_000


def pivot(rows, side, since=None):
    """Last confirmed internal swing, including the V3 near 1/1 pivot."""
    field = "h" if side > 0 else "l"
    for i in range(len(rows) - 2, 0, -1):
        if since is not None and rows[i]["t"] < since:
            break
        v = rows[i][field]
        if side * (v - rows[i - 1][field]) >= 0 and side * (v - rows[i + 1][field]) > 0:
            return v
    return None


def expands(rows, side):
    """Direction, 20 EMA slope and widening 20/50 cloud from closed bars."""
    if len(rows) < 4:
        return False
    last, prior = rows[-1], rows[-4]
    gap = side * (last[20] - last[50])
    return (
        gap > 0
        and side * (last[20] - prior[20]) > 0
        and gap > side * (prior[20] - prior[50])
    )


def relative(first, second, hours, btc):
    """Use V3's 24h pre-flush lookback, identical timestamps, no future lows."""
    b = {u["t"]: u for u in btc}
    group = [u for u in hours if first - 24 * HOUR <= u["t"] <= first]
    start = max(group, key=lambda u: b[u["t"]]["h"])["t"]
    leg = [u for u in group if u["t"] >= start]
    ref = [b[u["t"]] for u in leg]

    def drop(rows):
        return 100 * (min(u["l"] for u in rows) / rows[0]["o"] - 1)

    def low(t):
        return min(u["l"] for u in btc if abs(u["t"] - t) <= 2 * HOUR)

    return {
        "start": start,
        "first": first,
        "second": second,
        "coin": drop(leg),
        "btc": drop(ref),
        "b1": low(first),
        "b2": low(second),
    }


@dataclass
class Setup:
    key: str
    model: str
    side: int
    start: int
    level: float
    stop: float
    target: float
    stage: str = "watch"
    touches: int = 0
    active_touch: bool = False
    extreme: float = 0.0
    volume: float = 0.0
    pivot: float = 0.0
    touched_at: int = 0
    msb_at: int = 0
    last_review: int = 0
    detail: str = ""
    until: int = 0
    deep: bool = False
    prior_low: float = 0.0

    def event(self, stage, reason):
        if stage in ("cancel", "done"):
            self.stage = stage
        return {
            "key": self.key,
            "model": self.model,
            "side": self.side,
            "stage": stage,
            "reason": reason,
            "level": self.level,
            "stop": self.stop,
            "target": self.target,
            "msb": self.pivot,
            "touches": self.touches,
            "detail": self.detail,
        }

    def follow(self, h4, h, q):
        u = q[-1]
        t, c, s = u["end"], u["c"], self.side
        low, high = (u["l"], u["h"]) if s == 1 else (u["h"], u["l"])
        if t <= self.start or self.stage in ("cancel", "done"):
            return []
        if self.until and t > self.until:
            return [self.event("cancel", "expired")]
        if self.stop and self.stage != "pullback" and s * (low - self.stop) <= 0:
            return [self.event("cancel", "structure lost")]
        if self.target and s * (high - self.target) >= 0:
            return [self.event("cancel", "target before entry")]
        if self.model.startswith("M1"):
            if self.stage == "outside":
                if (
                    t % HOUR == 0
                    and s * (c - self.level) > 0
                    and s * (c - self.pivot) > 0
                ):
                    self.stage = "watch"
                    self.msb_at = t
                    self.detail += f" reclaimed={t // 60000}"
                    return [
                        self.event(
                            "reclaim", "confirmed 1H return; require later retest"
                        )
                    ]
                return []
            return self.m1(u, low)
        if self.model.startswith("M3"):
            return self.m3(u, q, h, h4, low, high)
        if self.model == "M4-A":
            if low <= self.level:
                self.stage = "retest"
            if self.stage == "retest" and c > self.level and c > u["o"]:
                self.stage = "done"
                return [self.event("review", "post-MSB Demand retest and reclaim")]
            return []
        # M4-B must first hold the reclaimed hourly cloud, then clear the rebound.
        if self.stage == "watch":
            self.pivot = max(self.pivot, u["h"])
        bottom, top = sorted((h[-1][20], h[-1][50]))
        if c < bottom:
            return [self.event("cancel", "cloud lost")]
        if self.stage == "watch" and low <= top:
            self.stage, self.stop = "retest", bottom
            self.touched_at = t
            self.detail += f" pullbackRV={u['rv']:.2f}"
            return [self.event("retest", "verify drying volume and cloud hold")]
        if self.stage == "retest" and c > self.pivot:
            self.stage = "done"
            return [self.event("review", "leader held cloud then broke rebound")]
        return []

    def m1(self, u, low):
        s = self.side
        inside = s * (low - self.level) <= 0
        if inside and not self.active_touch:
            self.touches += 1
            self.touched_at = u["end"]
            self.stage = "retest"
        self.active_touch = inside
        alerts = []
        if self.touched_at == u["end"]:
            alerts.append(self.event("retest", "distinct edge visit"))
        if (
            self.stage == "retest"
            and s * (u["c"] - self.level) > 0
            and s * (u["c"] - u["o"]) > 0
        ):
            self.stage = "waiting"
            if self.model == "M1-A" and self.touches < 3:
                return alerts
            if self.last_review == 0 or self.touches == 3:
                self.last_review = u["end"]
                alerts.append(self.event("review", "edge rejection close"))
        return alerts

    def m3(self, u, q, h, h4, low, high):
        s, c, t = self.side, u["c"], u["end"]
        near, far = sorted((h[-1][20], h[-1][50]), reverse=s > 0)
        if s * (c - far) < 0 or s * (h[-1]["c"] - self.level) < 0:
            return [self.event("cancel", "cloud or flipped neckline lost")]
        if self.stage == "msb":
            if s * (low - self.pivot) <= 0:
                self.stage = "retest"
            else:
                return []
        if self.stage == "retest":
            if s * (c - self.pivot) > 0 and s * (c - u["o"]) > 0:
                self.stage = "done"
                return [self.event("review", "separate retest after internal MSB")]
            return []
        if s * (high - self.extreme) > 0:
            self.extreme = high
        in_cloud = s * (low - near) <= 0
        if in_cloud and not self.active_touch:
            self.touches += 1
            if self.touches > 2:
                return [self.event("cancel", "late cloud pullback")]
        self.active_touch = in_cloud
        if s > 0 and in_cloud and self.prior_low and low < self.prior_low:
            self.model = "M3-C"
        if self.stage == "watch":
            if not (
                in_cloud and s * (low - self.level) <= 0 <= s * (high - self.level)
            ):
                return []
            self.stage, self.touched_at = "pullback", t
            self.stop = low
            self.prior_low = pivot(q[:-1], -1, self.start) or 0.0
            if s > 0 and self.prior_low and low < self.prior_low:
                self.model = "M3-C"
            self.detail += f" pullRV={u['rv']:.2f} breakRV={self.volume:.2f}"
            return [self.event("retest", "cloud and neckline tested")]
        if s * (low - self.stop) < 0:
            self.stop = low
        gate = pivot(q[:-1], s, self.touched_at - 900000)
        if gate is not None and s * (c - gate) > 0 and s * (q[-2]["c"] - gate) <= 0:
            if not (expands(h, s) and expands(h4, s)):
                return [self.event("cancel", "cloud no longer expanding at MSB")]
            self.pivot, self.msb_at, self.stage = gate, t, "msb"
            self.target = (
                max(
                    (v["h"] for v in q if self.start <= v["end"] <= self.touched_at),
                    default=self.extreme,
                )
                if s == 1
                else min(
                    (v["l"] for v in q if self.start <= v["end"] <= self.touched_at),
                    default=self.extreme,
                )
            )
            if s * (self.target - self.extreme) < 0 or s * (self.target - high) <= 0:
                return [self.event("cancel", "impulse target already hit")]
            return [
                self.event("msb", "internal swing broken; wait for separate retest")
            ]
        return []


class Monitor:
    """Per-symbol state. Native keys persist after cancellation and after fills."""

    def __init__(self, levels):
        self.levels = levels
        self.live = {}
        self.closed = set()
        self.necks = set()

    def accepted(self, key):
        self.closed.add(key)
        self.live.pop(key, None)

    def step(self, h4, h, q, btc, events):
        t = q[-1]["end"]
        out = []
        deep = set()
        # Expiry and invalidation have priority over simultaneous chart labels.
        for e in events:
            k = e["key"]
            if e["type"] == "cancel":
                self.accepted(k)
            if e["type"] == "deep":
                deep.add(k)
        for k, setup in list(self.live.items()):
            alerts = setup.follow(h4, h, q)
            if (
                k in deep
                and setup.stage not in ("cancel", "outside")
                and setup.msb_at != t
                and setup.touches > 0
                and setup.side * (q[-1]["c"] - setup.level) > 0
            ):
                alerts = [v for v in alerts if v["stage"] != "review"]
                setup.deep = True
                if setup.model == "M1-A" and setup.touches < 3:
                    alerts.append(
                        setup.event("deep", "native deep; wait for tight three tests")
                    )
                else:
                    alerts.append(setup.event("review", "native deep rejection close"))
                    setup.stage = "done"
            out.extend(alerts)
            if setup.stage in ("cancel", "done"):
                self.accepted(k)
        for e in events:
            k, model = e["key"], e["model"]
            if k in self.closed or k in self.live or e["type"] in ("cancel", "deep"):
                continue
            s = 1 if e["dir"] == "long" else -1
            if model.startswith("M1"):
                setup = self.m1_open(e, s, h, q)
                if setup is None:
                    self.closed.add(k)
                    out.append(
                        {
                            "key": k,
                            "stage": "cancel",
                            "model": model,
                            "side": s,
                            "reason": "stale or unconfirmed native structure",
                        }
                    )
                    continue
                self.live[k] = setup
                out.append(setup.event(setup.stage, "frozen Monday range and origin"))
                if setup.start < t:
                    for u in q:
                        if setup.start < u["end"] <= t:
                            a = setup.follow(h4, h, [u])
                            out.extend(
                                v for v in a if u["end"] == t or v["stage"] == "cancel"
                            )
                            if setup.stage == "cancel":
                                self.accepted(k)
                                break
            if model.startswith("M4"):
                setup = self.m4_open(e, h, btc, t)
                if setup.stage != "cancel":
                    self.live[k] = setup
                else:
                    self.closed.add(k)
                out.append(setup.event(setup.stage, "relative-strength check"))
        if h[-1]["end"] == t:
            out.extend(self.cloud(h4, h, t))
        return out

    def m1_open(self, e, s, h, q):
        m = self.levels
        a = int(e["key"].split("-")[-1]) * 60000
        edge = m["low" if s > 0 else "high"]
        fib = m["l1618" if s > 0 else "u1618"]
        tip = e["origin"]
        full = s * (tip - fib) <= 0
        before = [v for v in h if 24 * HOUR <= v["t"] < a]
        outside = 0
        for v in reversed(before):
            if s * (v["c"] - edge) >= 0:
                break
            outside += 1
        conf = q[-1]["end"] if e["type"] == "watch" else e.get("confirmed", -1) * 60000
        if conf <= a or conf > q[-1]["end"]:
            return None
        u = next((v for v in h if v["end"] == conf), None)
        if u is None or s * (u["c"] - e["msb"]) <= 0:
            return None
        setup = Setup(
            e["key"],
            e["model"],
            s,
            conf,
            edge,
            tip,
            m["mid"],
            pivot=e["msb"],
            stage="outside" if s * (u["c"] - edge) <= 0 else "watch",
            until=e.get("until", 0) * 60000,
        )
        field = "l" if s > 0 else "h"
        used = sum(s * (v[field] - edge) < 0 for v in before)
        if e["model"] == "M1-B" and any(
            v["l"] < m["low"] for v in h if v["t"] >= 24 * HOUR
        ):
            return None
        setup.detail = f"pre={outside}h pierced={used} fib={full} conf={conf // 60000} sweep={a // 60000}"
        return setup

    def m4_open(self, e, h, btc, t):
        a = int(e["key"].split("-")[-1]) * 60000
        peak = max(v["h"] for v in h if a - 24 * HOUR <= v["t"] <= a)
        setup = Setup(
            e["key"], e["model"], 1, t, e["zone"][1], e["ext"], peak, pivot=e["msb"]
        )
        if e["model"] == "M4-A":
            info = relative(a, e["bar"] * 60000, h, btc)
            setup.detail = (
                "coin={coin:.2f}% btc={btc:.2f}% lows={b1:.3f}/{b2:.3f} from={start}"
            ).format(**info)
            if info["b2"] >= info["b1"] or e["ext"] <= e["origin"]:
                setup.stage = "cancel"
        else:
            setup.stop = 0
            setup.pivot = h[-1]["h"]
            setup.detail = f"origin={a // 60000} recoverRV={h[-1]['rv']:.2f}"
        return setup

    def cloud(self, h4, h, t):
        u = h[-1]
        s = 1 if u[20] > u[50] else -1
        if not expands(h, s) or not expands(h4, s):
            return []
        levels = [self.levels["high" if s > 0 else "low"]]
        # Include the prior confirmed 1H swing, even away from Monday extrema.
        field = "h" if s > 0 else "l"
        for i in range(len(h) - 4, 1, -1):
            v = h[i][field]
            if all(s * (v - r[field]) > 0 for r in h[i - 2 : i] + h[i + 1 : i + 3]):
                levels.append(v)
                break
        out = []
        for level in levels:
            if (
                s * (u["c"] - level) <= 0
                or s * (h[-2]["c"] - level) > 0
                or (s, level) in self.necks
            ):
                continue
            self.necks.add((s, level))
            model = "M3-A" if s > 0 else "M3-B"
            k = f"{model}/{t}/{level:.8f}"
            z = Setup(k, model, s, t, level, 0, 0, extreme=u[field], volume=u["rv"])
            self.live[k] = z
            out.append(z.event("watch", "aligned breakout; verify impulse and volume"))
        return out
