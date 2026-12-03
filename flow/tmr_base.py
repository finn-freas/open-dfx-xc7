"""Timer accuracy baseline: nextpnr's own Fmax against Vivado's timer on the same placed and routed design
(full imports in build/exact, completed full imports in build/rrt2; docs/wip/timer-accuracy.md).
usage: tmr_base.py [--root exact|rrt2] [--all] [--replay TAG] [--only FILE]"""
import argparse, json, re, statistics, sys
from pathlib import Path
ROOT = Path.home() / "open-dfx-xc7"
W = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build")


def vfmax(d, period):
    f = d / "slack.txt"
    if not f.exists():
        return None
    kv = dict(l.split(None, 1) for l in f.read_text().splitlines() if " " in l)
    try:
        return 1000.0 / (period - float(kv["wns_noicap"]))
    except (KeyError, ValueError):
        return None


REPLAY = None


def nfmax(name):
    if REPLAY:
        import re as _re
        d = ROOT / "build/tmr/replay" / REPLAY / _re.sub(r"_(full|tmrf)_exact$", "_exact", name) / "done.json"
        if not d.exists():
            return None, None
        return max(json.loads(d.read_text())["fmax"].values()), d.parent
    e = ROOT / "build/exact/src" / name.replace("_full_exact", "_exact") / "export.json"
    if not e.exists():
        return None, None
    src = Path(json.loads(e.read_text())["from"])
    st = src / "status.json"
    if not st.exists():
        return None, src
    try:
        return json.loads(st.read_text())["result"]["fmax"], src
    except (KeyError, TypeError):
        return None, src


def ranks(v):
    o = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]:
            j += 1
        for k in range(i, j + 1):
            r[o[k]] = (i + j) / 2.0
        i = j + 1
    return r


def corr(a, b):
    if len(a) < 3:
        return float("nan")
    ma, mb = statistics.mean(a), statistics.mean(b)
    sa = sum((x - ma) ** 2 for x in a) ** 0.5
    sb = sum((x - mb) ** 2 for x in b) ** 0.5
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb) if sa and sb else float("nan")


def spearman(a, b):
    return corr(ranks(a), ranks(b))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="exact")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--replay", help="take nextpnr's Fmax from the replays of this tag (flow/tmr_replay.py) instead of "
                                     "the builds' own status files")
    ap.add_argument("--only", help="file with the names to use (one per line)")
    a = ap.parse_args()
    global REPLAY
    REPLAY = a.replay
    only = set(Path(a.only).read_text().split()) if a.only else None
    rows = []
    for d in sorted((W / a.root).iterdir()):
        if not d.name.endswith("_full_exact") or not (d / "status.txt").exists():
            continue
        if only is not None and d.name not in only:
            continue
        m = re.match(r"(.+?)_p(\d+)_(.+?)_s(\d+)_full_exact", d.name)
        if not m:
            continue
        v = vfmax(d, float(m.group(2)))
        n, src = nfmax(d.name)
        if v is None or n is None:
            continue
        rows.append((m.group(1), m.group(3), int(m.group(4)), n, v))
    by = {}
    for r in rows:
        by.setdefault(r[0], []).append(r)
    print("| design | runs | nextpnr MHz mean | Vivado MHz mean | ours/Vivado mean (min..max) | Pearson | Spearman |")
    print("|---|---|---|---|---|---|---|")
    allr = []
    for d, rr in by.items():
        n = [r[3] for r in rr]
        v = [r[4] for r in rr]
        q = [x / y for x, y in zip(n, v)]
        allr += [(x / statistics.mean(n), y / statistics.mean(v)) for x, y in zip(n, v)]
        print(f"| {d} | {len(rr)} | {statistics.mean(n):.1f} | {statistics.mean(v):.1f} | {statistics.mean(q):.3f} ({min(q):.3f}..{max(q):.3f}) | {corr(n, v):.2f} | {spearman(n, v):.2f} |")
    if allr:
        print(f"| pooled (each design normalised to its mean) | {len(allr)} | | | | {corr([x for x, _ in allr], [y for _, y in allr]):.2f} | {spearman([x for x, _ in allr], [y for _, y in allr]):.2f} |")
    if a.all:
        for r in rows:
            print(f"{r[0]} {r[1]} s{r[2]} {r[3]:.2f} {r[4]:.2f} {r[3] / r[4]:.3f}")


main()
