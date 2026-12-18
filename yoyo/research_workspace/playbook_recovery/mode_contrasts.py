"""Read the immutable V4.2 archive and compare recovery frequencies by calendar cluster.

Run .venv/bin/python -m yoyo.research_workspace.playbook_recovery.mode_contrasts.
The two mode populations differ. A cluster is resampled once for both modes together.
"""
import gzip
import json

import numpy as np

from .mode_comparison import MODES, PREVIOUS, unique_clocks

ARCHIVE = PREVIOUS.parents[1] / "exp-playbook-v42-modes-okx26-20261218-v1/okx26-modes.json.gz"


def difference(samples):
    """Matched recovery rows, both minus single. Keep overlapping events in the same calendar draw."""
    keys = sorted({r["cluster"] for rows in samples for r in rows})
    if len(keys) < 2 or not all(samples):
        return None
    index = {key: i for i, key in enumerate(keys)}
    draws = np.random.default_rng(20261218).integers(len(keys), size=(5000, len(keys)))
    means, boot = [], []
    for rows in samples:
        idx = np.array([index[r["cluster"]] for r in rows])
        obs = np.array([r["obs"] for r in rows])
        effect = np.column_stack([obs, obs - np.array([r["random"] for r in rows])])
        sizes = np.bincount(idx, minlength=len(keys))[draws].sum(axis=1)
        means.append(effect.mean(axis=0))
        sums = [np.bincount(idx, weights=col, minlength=len(keys))[draws].sum(axis=1) for col in effect.T]
        boot.append(np.array(sums) / np.where(sizes > 0, sizes, np.nan))
    delta = boot[1] - boot[0]
    return dict(clusters=len(keys), valid_draws=int(np.isfinite(delta[0]).sum()),
                difference_pp=((means[1] - means[0])*100).tolist(),
                interval_pp=np.nanpercentile(delta*100, [2.5, 97.5], axis=1).T.tolist())


def compare(p):
    groups = p["symbols"]
    boxes = [[b for g in groups.values() for b in g[m]] for m in MODES]
    samples = [[b["recovery"] for b in seq if b.get("recovery", {}).get("n")] for seq in boxes]
    shared = {f: [] for f in ("break", "recovery")}
    for g in groups.values():
        for field, pairs in shared.items():
            x, y = (unique_clocks(g[m], field) for m in MODES)
            pairs.extend((x[t], y[t]) for t in sorted(x.keys() & y.keys()))
    same = [(x, y) for x, y in shared["break"] if x["line"] == y["line"]]
    delays = [(y["ready"] - x["ready"]) for x, y in same]
    votes = [np.sign(r["obs"][0]-r["obs"][1]) for g in groups.values() for r in g["pairs"]
             if "obs" in r and r["lines"][0] != r["lines"][1]]
    recoveries = shared["recovery"]
    return dict(break_pairs=len(shared["break"]), same_line=len(same), single_earlier=sum(d > 0 for d in delays),
                median_delay_seconds=float(np.median(delays)) if delays else None,
                closer=[votes.count(-1), votes.count(1)], paired_recoveries=len(recoveries),
                paired_hits=[np.sum([pair[i]["recovery"]["obs"] for pair in recoveries], axis=0).tolist()
                             for i in (0, 1)], matched_contrast=difference(samples))


if __name__ == "__main__":
    with gzip.open(ARCHIVE) as stream:
        archive = json.load(stream)
    for period, p in archive["periods"].items():
        print(period, json.dumps(compare(p), indent=2))
