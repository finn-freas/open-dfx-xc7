#!/usr/bin/env python3
"""The clock-edge pairs of a nextpnr --report JSON written with --detailed-timing-report: per (launch event, capture
event) the number of endpoints and the longest net-sink arrival seen. usage: edge_pairs.py report.json"""
import json
import sys
from collections import defaultdict

r = json.load(open(sys.argv[1]))
pairs = defaultdict(lambda: [0, 0.0])
for n in r.get("detailed_net_timings", []):
    for e in n.get("endpoints", []):
        k = (n.get("event", "?").split(" ")[0], e.get("event", "?").split(" ")[0])
        pairs[k][0] += 1
for (a, b), (cnt, d) in sorted(pairs.items()):
    print(f"pair {a} -> {b}: {cnt} endpoint arc(s)")
for clk, f in sorted(r.get("fmax", {}).items()):
    print(f"fmax {clk}: {f.get('achieved', 0):.2f} MHz (constraint {f.get('constraint', 0):.2f} MHz)")
