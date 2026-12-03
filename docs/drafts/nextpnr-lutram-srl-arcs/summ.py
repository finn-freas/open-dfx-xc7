import re, subprocess, sys
from pathlib import Path
R = Path.home() / "open-dfx-xc7"
J = R / "docs/drafts/nextpnr-lutram-srl-arcs/lutram-timing-xc7a50t.json"
def fmax(log):
    m = re.findall(r"Max frequency for clock '[^']*': ([0-9.]+) MHz", log.read_text()) if log.exists() else []
    return m[-1] if m else "-"
def crit_src(log):
    if not log.exists(): return "-"
    t = log.read_text().split("Critical path report for clock")
    if len(t) < 2: return "-"
    m = re.search(r"clk-to-q\s+([0-9.]+)\s+[0-9.]+ Source (\S+)", t[-1])
    return f"{m.group(2).split('.')[-1]} {m.group(1)}" if m else "-"
def cmp(dump, js=False):
    if not dump.exists(): return "", ""
    args = ["python3", str(R / "flow/lram_compare.py"), str(dump)] + (["--json", str(J)] if js else [])
    out = subprocess.run(args, capture_output=True, text=True).stdout
    a = re.search(r"without a setup check: (\d+); with one: (\d+); outputs without clock-to-out: (\d+)", out)
    e = re.search(r"Vivado values\): (\d+); different: (\d+)", out)
    return (f"{a.group(1)}/{a.group(2)}/{a.group(3)}" if a else "?"), (f"{e.group(1)} eq, {e.group(2)} diff" if e else "")
print("| specimen | Fmax before | Fmax after | untimed data inputs / with setup / outputs w/o clk-to-out: before | after | arcs vs generator input | critical path source after |")
print("|---|---|---|---|---|---|---|")
for d in sorted((R / "build/lram/run/after").iterdir()):
    n = d.name
    b = R / "build/lram/run/before" / n
    sb, _ = cmp(b / "lutram_dump.txt")
    sa, eq = cmp(d / "lutram_dump.txt", True)
    print(f"| {n} | {fmax(b / 'nextpnr.log')} | {fmax(d / 'nextpnr.log')} | {sb} | {sa} | {eq} | {crit_src(d / 'nextpnr.log')} |")
