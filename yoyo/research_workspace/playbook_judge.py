"""Route Spike V3 output to time-locked chart review, independent of filters.

The owner's Playbook defines eligibility. An annotation is evidence at its
first visible close, never a fill at the earlier anchor. The old Python
trendline finder cannot add, suppress or relabel a native M2-A.
"""

from __future__ import annotations

from collections import Counter

from .playbook_follow import Monitor, Setup, HOUR
from .playbook_lines import LineTracker, _Setup, _pivots

DIRECT = frozenset(("entry", "deep", "chartDeep", "context"))


def tickets(native, observations):
    """One review per native event. Coalesce only the same setup at this close."""
    pending = {a["key"]: a for a in observations if a["stage"] == "review"}
    evidence = {a["key"]: a for a in observations}
    output = []
    for e in native:
        if e["type"] not in DIRECT:
            continue
        k = e["key"]
        follow = pending.pop(k, None)
        row = dict(follow or evidence.get(k, {}))
        row.update(
            x=e["x"],
            model=e["model"],
            side=1 if e["dir"] == "long" else -1,
            key=k,
            stage="review",
            native=e,
            follow=bool(follow),
            prior=row.get("stage", "untracked"),
        )
        row.setdefault("msb", e["msb"])
        row.setdefault("stop", e["ext"] if e["model"].startswith("M2") else e["origin"])
        row.setdefault("reason", "first visible native annotation")
        output.append(row)
    output.extend(dict(a, follow=True) for a in pending.values())
    return output


def coverage(native, reviews):
    def ids(rows):
        return Counter((a["x"], a["key"], a["type"]) for a in rows)

    required = ids(e for e in native if e["type"] in DIRECT)
    actual = ids(a["native"] for a in reviews if "native" in a)
    if required != actual:
        raise ValueError("Missing or duplicate native evidence")
    return len(required)


class NativeMonitor(Monitor):
    """Follow the exact native M3 neckline and confirmed V3 4H breaks."""

    def __init__(self, levels):
        super().__init__(levels)
        self.lines = LineTracker()
        self.pending_lines = {}
        self.origins = {}
        self.blocked = set()

    def cloud(self, h4, h, t):
        # The original M3 contexts carry the exact V3 neckline.
        return []

    def step(self, h4, h, q, btc, events):
        now = q[-1]["end"]
        for e in events:
            self.origins.setdefault(e["key"], e)
        obs = super().step(h4, h, q, btc, events)
        for e in events:
            k = e["key"]
            if e["type"] == "cancel":
                self.blocked.add(k)
            if e["type"] == "context" and e["model"].startswith("M3"):
                side = 1 if e["dir"] == "long" else -1
                b = h[-1]
                s = Setup(
                    k,
                    e["model"],
                    side,
                    now,
                    e["msb"],
                    0,
                    0,
                    extreme=b["h" if side > 0 else "l"],
                    volume=b["rv"],
                )
                self.live[k] = s
                obs.append(
                    s.event("watch", "V3 neckline; wait for pullback, MSB and retest")
                )
            if e["type"] == "lineBreak":
                t0, p0, t1, p1 = e["line"]
                if t1 <= t0 or e["model"] not in ("M2-B", "M2-C"):
                    raise ValueError("Bad native line")
                side = 1 if e["dir"] == "long" else -1
                line = dict(
                    a_t=int(t0 * 60000), a_p=p0, slope=(p1 - p0) / ((t1 - t0) * 60000)
                )
                ok = abs(e["ref"] / e["origin"] - 1) <= 0.08
                obs.append(
                    dict(
                        key=k,
                        model=e["model"],
                        side=side,
                        stage="watch" if ok else "cancel",
                        reason="V3 4H break; verify variant visually",
                    )
                )
                if ok:
                    self.pending_lines[k] = _Setup(
                        e["model"], side, k, line, now, e["ref"], None
                    )
        for k, s in list(self.pending_lines.items()):
            if now <= s.breakout_end:
                continue
            row = self.lines._advance(s, q[-1])
            if row:
                obs.append(row)
            if s.stage in ("review", "cancel"):
                del self.pending_lines[k]
        self.blocked.update(a["key"] for a in obs if a["stage"] == "cancel")
        return obs


def evidence(alert, watcher, feed):
    """Chart annotations and volume measured strictly within the prefix."""
    origin = watcher.origins[alert["key"]]
    h4, h, q = feed.series
    event = alert.get("native", origin)
    r = {"origin": origin, "blocked": alert["key"] in watcher.blocked}
    if alert["key"] in watcher.live:
        s = watcher.live[alert["key"]]
        r["state"] = s.event(s.stage, "current")
    if alert["model"].startswith("M2"):
        a = event["bar"] * 60000
        t0 = int(event["key"].split("-")[-1]) * 60000
        r["swings"] = {
            tag: [round(v, 6) for _, v, _ in _pivots(h4, s)[-10:]]
            for tag, s in [("high", 1), ("low", -1)]
        }
        r["hours"] = [
            [
                int(u["t"] // 60000),
                *[round(u[k], 6) for k in ("o", "h", "l", "c", "rv")],
            ]
            for u in h
            if u["t"] >= min(a, t0)
        ]
        if event["type"] == "entry":
            r["volume"] = [
                next((round(u["rv"], 3) for u in h if u["t"] == i), None)
                for i in [t0, a, event["confirmed"] * 60000 - HOUR]
            ]
    return r


def validate(alert, reply, price):
    if "plan" not in reply:
        return
    e = alert.get("native", {})
    model = alert["model"]
    if alert["evidence"]["blocked"] or model in ("M2-D", "M3-D"):
        raise ValueError("Invalidated or avoidance setup")
    if model.startswith(("M3", "M4")) and not alert.get("follow"):
        raise ValueError("Initial context without a separate retest")
    if (
        model.startswith("M1")
        and not alert.get("follow")
        and e.get("type") not in ("deep", "chartDeep")
    ):
        raise ValueError("Waiting for an independent rejection")
    if model.startswith("M2"):
        if model == "M2-A" and e.get("type") != "entry":
            raise ValueError("No V3 M2-A")
        stop, tp1, _ = reply["plan"]
        side = alert["side"]
        risk = side * (price - stop)
        if risk <= 0 or side * (stop - alert["stop"]) >= 0:
            raise ValueError("Stop must be outside the retest")
        if (
            abs(side * (tp1 - price) - 2 * risk) > 1e-5
            or side * (reply["obstacle"] - price) < 2 * risk - 1e-6
        ):
            raise ValueError("First obstacle before 2R or invalid TP1")
        if not reply.get("structure"):
            raise ValueError("Missing chart evidence")
