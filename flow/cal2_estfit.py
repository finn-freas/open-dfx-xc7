"""The placer's pre-route arc delay estimates against the routed delays the cal2 timer reads (docs/wip/cal2-qor.md,
step 3). Routed delays: `-o arc-dump` of a replay of a finished build on its own placement and routing
(flow/tmr_replay.py, here with the output under build/cal2q/replay so build/tmr stays untouched).

Two estimates, both as in the tmr worktree's source:
  global placer  -o static-delay=C,Y1,Y2,X1,X2: C + Y1*min(dy,6) + Y2*max(dy-6,0) + X1*min(dx,12) + X2*max(dx-12,0)
  sa-refine      same slice: 0 dedicated (LUT -> D / S / DI / F7 inputs, not from an FF), `site` to a LUT input,
                 `siteother` else; other slice of the tile `tile`; between tiles alpha + beta * delay matrix
                 (the chipdb's measured matrix, -o delay-matrix=FILE dump, with the out-of-window rates of the log)
Left out: clock nets (sink pin CK / CLK* or driver BUFG), constant nets, CO3 -> CIN, dedicated in-slice arcs.

  cal2_estfit.py replay TAG BUILD_DIR...        replays (build/cal2q/replay/TAG/<design>_<period>_<variant>_s<seed>)
  cal2_estfit.py fit TAG --matrix build/cal2q/dm_cal2.txt --train SUBSTR... --test SUBSTR...
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build/cal2q/replay"
CHIPDB = ROOT / "build/tmr/chipdb-cal2/chipdb-xc7a50t.bin"
OLD = {"static": (816, 40, 40, 18, 18), "sa": {"site": 750, "siteother": 866, "tile": 850, "alpha": 313, "beta": 1.235}}
CLOCK_SINKS = re.compile(r"^(CK|CLK|C|CLKARDCLK|CLKBWRCLK|CLKARDCLKL|CLKARDCLKU|CLKBWRCLKL|CLKBWRCLKU|CLKIN\d?|RDCLK|WRCLK)$")
DEDICATED = {"D", "S0", "S1", "S2", "S3", "DI0", "DI1", "DI2", "DI3", "I0", "I1"}
LUT_IN = {"A1", "A2", "A3", "A4", "A5", "A6"}


def replay(tag, dirs):
    import os
    import subprocess
    src = (ROOT / "flow/tmr_replay.py").read_text()
    src = src.replace('ROOT / "build/tmr/replay"', 'ROOT / "build/cal2q/replay"').replace(
        "ROOT = Path(__file__).resolve().parent.parent", f'ROOT = Path("{ROOT}")')
    assert "build/cal2q/replay" in src and f'ROOT = Path("{ROOT}")' in src
    wrap = ROOT / "build/cal2q/tmr_replay_cal2q.py"
    wrap.write_text(src)
    for d in dirs:
        st = json.loads((Path(d) / "status.json").read_text())
        link = ROOT / "build/cal2q/bdirs" / f"{st['design']}_p{st['period_ns']:g}_{st['variant']}_s{st['seed']}"
        link.parent.mkdir(parents=True, exist_ok=True)
        if not link.exists():
            link.symlink_to(Path(d).resolve())
        subprocess.run([sys.executable, str(wrap), tag, str(CHIPDB), str(link), "--run"], check=False)


def load_matrix(p):
    v = Path(p).read_text().split()
    w = int(v[0])
    vals = list(map(int, v[1:]))
    n = 2 * w + 1
    log = Path(str(p).replace(".txt", ".log"))
    rx, ry = 8.0, 8.0
    if log.exists():
        m = re.search(r"out-of-window rates ([0-9.]+) ps/tile \(x\), ([0-9.]+) ps/tile \(y\)", log.read_text())
        if m:
            rx, ry = float(m.group(1)), float(m.group(2))

    def look(dx, dy):
        ex, ey = max(-w, min(w, dx)), max(-w, min(w, dy))
        base = vals[(ey + w) * n + (ex + w)]
        return base + int((abs(dx) - abs(ex)) * rx + (abs(dy) - abs(ey)) * ry)
    return look


def parse_bel(b):
    m = re.match(r"X(\d+)Y(\d+)/([A-Z0-9_]+?)(?:_X(\d+)Y\d+)?\.(\S+)", b)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), m.group(3) + (m.group(4) or ""), m.group(5)


def arcs_of(d):
    bel = {}
    for ln in (d / "ref.preplaced").read_text().splitlines():
        f = ln.split("\t")
        if len(f) == 2:
            bel[f[0]] = parse_bel(f[1])
    out = []
    for ln in (d / "arcs.txt").read_text().splitlines():
        if not ln.startswith("A\t"):
            continue
        _, net, dc, dp, uc, up, dly, _ovr, fo = ln.split("\t")
        if CLOCK_SINKS.match(up) or (dp == "CO3" and up == "CIN"):
            continue
        a, b = bel.get(dc), bel.get(uc)
        if not a or not b or "BUFG" in a[3] or "BUFG" in a[2]:
            continue
        dly = int(dly)
        same_tile = (a[0], a[1]) == (b[0], b[1])
        same_slice = same_tile and a[2] == b[2]
        ff_src = a[3].endswith("FF") or a[3].endswith("FF2")
        if same_slice and not ff_src and up in DEDICATED:
            continue
        if same_slice:
            cls = "site" if up in LUT_IN else "siteother"
        elif same_tile:
            cls = "tile"
        else:
            cls = "inter"
        out.append({"cls": cls, "dx": b[0] - a[0], "dy": b[1] - a[1], "d": dly, "up": up})
    return out


def static_est(p, dx, dy):
    ax, ay = abs(dx), abs(dy)
    return p[0] + p[1] * min(ay, 6) + p[2] * max(ay - 6, 0) + p[3] * min(ax, 12) + p[4] * max(ax - 12, 0)


def sa_est(p, m, a):
    if a["cls"] != "inter":
        return p[a["cls"]]
    return p["alpha"] + p["beta"] * m(a["dx"], a["dy"])


def lstsq(rows, ys):
    k = len(rows[0])
    ata = [[sum(r[i] * r[j] for r in rows) for j in range(k)] for i in range(k)]
    aty = [sum(r[i] * y for r, y in zip(rows, ys)) for i in range(k)]
    for c in range(k):
        piv = max(range(c, k), key=lambda r: abs(ata[r][c]))
        ata[c], ata[piv] = ata[piv], ata[c]
        aty[c], aty[piv] = aty[piv], aty[c]
        for r in range(k):
            if r != c and ata[c][c]:
                f = ata[r][c] / ata[c][c]
                ata[r] = [x - f * y for x, y in zip(ata[r], ata[c])]
                aty[r] -= f * aty[c]
    return [aty[i] / ata[i][i] for i in range(k)]


def err(pairs):
    e = [p - y for p, y in pairs]
    n = len(e)
    m = sum(e) / n
    return f"n {n} mean {m:+.0f} MAE {sum(abs(x) for x in e) / n:.0f} sd {math.sqrt(sum((x - m) ** 2 for x in e) / n):.0f}"


def fit(tag, matrix, train, test, root=OUT):
    m = load_matrix(matrix)
    dirs = sorted((root / tag).iterdir())
    pick = lambda keys: [a for d in dirs if any(k in d.name for k in keys) and (d / "done.json").exists() for a in arcs_of(d)]
    tr, te = pick(train), pick(test)
    print(f"train {len(tr)} arcs ({', '.join(train)}), test {len(te)} arcs ({', '.join(test)}); matrix {matrix}")
    rows = lambda S: [[1, min(abs(a['dy']), 6), max(abs(a['dy']) - 6, 0), min(abs(a['dx']), 12), max(abs(a['dx']) - 12, 0)] for a in S]
    st_tr = [a for a in tr if a["cls"] in ("tile", "inter")]
    st_te = [a for a in te if a["cls"] in ("tile", "inter")]
    p_st = [round(x) for x in lstsq(rows(st_tr), [a["d"] for a in st_tr])]
    print("\n| global placer static-delay | params | test arcs (estimate - routed, ps) | train arcs |")
    print("|---|---|---|---|")
    for lab, p in (("cb_all2", OLD["static"]), ("re-fit", p_st)):
        print(f"| {lab} | {','.join(map(str, p))} | {err([(static_est(p, a['dx'], a['dy']), a['d']) for a in st_te])} | "
              f"{err([(static_est(p, a['dx'], a['dy']), a['d']) for a in st_tr])} |")
    new = dict(OLD["sa"])
    for c in ("site", "siteother", "tile"):
        xs = [a["d"] for a in tr if a["cls"] == c]
        if xs:
            new[c] = round(sum(xs) / len(xs))
    it = [a for a in tr if a["cls"] == "inter"]
    al, be = lstsq([[1, m(a["dx"], a["dy"])] for a in it], [a["d"] for a in it])
    new["alpha"], new["beta"] = round(al), round(be, 3)
    print("\n| sa-refine | params | test: all | site | siteother | tile | between tiles |")
    print("|---|---|---|---|---|---|---|")
    for lab, p in (("cb_all2", OLD["sa"]), ("re-fit", new)):
        cells = [err([(sa_est(p, m, a), a["d"]) for a in te])]
        for c in ("site", "siteother", "tile", "inter"):
            s = [a for a in te if a["cls"] == c]
            cells.append(err([(sa_est(p, m, a), a["d"]) for a in s]) if s else "-")
        print(f"| {lab} | " + ":".join(f"{k}={v}" for k, v in p.items()) + " | " + " | ".join(cells) + " |")
    print("\nby distance (test, between tiles; routed mean / cb_all2 static / re-fit static / cb_all2 sa / re-fit sa):")
    for lo, hi in ((1, 1), (2, 3), (4, 6), (7, 12), (13, 24), (25, 999)):
        s = [a for a in st_te if lo <= abs(a["dx"]) + abs(a["dy"]) <= hi]
        if s:
            mean = lambda f: sum(f(a) for a in s) / len(s)
            print(f"  |dx|+|dy| {lo}-{hi}: n {len(s)} routed {mean(lambda a: a['d']):.0f} static {mean(lambda a: static_est(OLD['static'], a['dx'], a['dy'])):.0f} "
                  f"-> {mean(lambda a: static_est(p_st, a['dx'], a['dy'])):.0f}, sa {mean(lambda a: sa_est(OLD['sa'], m, a)):.0f} -> {mean(lambda a: sa_est(new, m, a)):.0f}")
    print(f"\nstatic-delay={','.join(map(str, p_st))}")
    print("sa-refine keys: " + ":".join(f"{k}={new[k]}" for k in ("site", "siteother", "tile", "alpha", "beta")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["replay", "fit"])
    ap.add_argument("tag")
    ap.add_argument("dirs", nargs="*")
    ap.add_argument("--root", default=str(OUT), help="replay root (read only)")
    ap.add_argument("--matrix", default=str(ROOT / "build/cal2q/dm_cal2.txt"))
    ap.add_argument("--train", nargs="+", default=["_s1"])
    ap.add_argument("--test", nargs="+", default=["_s2"])
    a = ap.parse_args()
    if a.mode == "replay":
        replay(a.tag, a.dirs)
    else:
        fit(a.tag, a.matrix, a.train, a.test, Path(a.root))


main()
