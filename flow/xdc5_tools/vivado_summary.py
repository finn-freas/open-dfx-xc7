#!/usr/bin/env python3
"""Summarise the Vivado references of flow/xdc5_tools/vivado_ref.sh (build/xdc5ref/<design>/paths.txt): per design
the clocks, and per (kind, launch clock@edge, capture clock@edge, exception) the requirement(s), path count, worst
slack and one start / end pin. usage: vivado_summary.py [design...]"""
import re
import sys
from collections import defaultdict
from pathlib import Path

W = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/xdc5ref")
PAT = re.compile(r"^(\S+) start (\S+) end (\S+) sclk \{(.*?)\} sedge (\S*) eclk \{(.*?)\} eedge (\S*) req (\S+) slack (\S+) "
                 r"datapath (\S+) skew (\S*) exception \{(.*?)\}")
names = sys.argv[1:] or sorted(p.name for p in W.iterdir() if p.is_dir())
for d in names:
    o = W / d
    st = (o / "status.txt").read_text().split("\n") if (o / "status.txt").exists() else ["(no status)"]
    print(f"== {d}: {' | '.join(x for x in st if x)[:300]}")
    ck = o / "clocks.rpt"
    if ck.exists():
        for ln in ck.read_text(errors="replace").splitlines():
            if re.match(r"^\S+\s+[\d.]+\s+\{[\d. ]+\}\s+\S+\s+\{", ln):
                print("   clock", " ".join(ln.split()))
    meth = o / "methodology.rpt"
    if meth.exists():
        for ln in meth.read_text(errors="replace").splitlines():
            m = re.match(r"^\| (TIMING-\d+|XDC\S+)\s+\| (\S+(?: \S+)?)\s+\| (.*?)\s+\| (\d+)", ln)
            if m and m.group(1) not in ("TIMING-18",):
                print(f"   methodology {m.group(1)} {m.group(3)} x{m.group(4)}")
    pf = o / "paths.txt"
    if not pf.exists():
        continue
    groups = defaultdict(list)
    seen = set()
    for ln in pf.read_text().splitlines():
        m = PAT.match(ln)
        if not m:
            continue
        kind, sp, ep, sclk, sedge, eclk, eedge, req, slack, dp, skew, exc = m.groups()
        base = kind.split("_")[0]
        key = (base, sp, ep, sclk, sedge, eclk, eedge)
        if key in seen:
            continue
        seen.add(key)
        is_in = sp.count("/") == 0
        is_out = ep.count("/") == 0
        cls = "in " if is_in else ("out" if is_out else "reg")
        groups[(base, cls, sclk, sedge, eclk, eedge, exc, req)].append((float(slack), sp, ep))
    for k in sorted(groups):
        v = sorted(groups[k])
        base, cls, sclk, sedge, eclk, eedge, exc, req = k
        print(f"   {base:5s} {cls} {sclk or '-'}@{sedge} -> {eclk or '-'}@{eedge} req {req} exc '{exc}' n={len(v)} "
              f"worst slack {v[0][0]:.3f} ({v[0][1]} -> {v[0][2]})")
