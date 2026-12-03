import json, re, statistics
from pathlib import Path
R = Path.home() / "open-dfx-xc7/build/lram/full"
def info(d):
    j = json.loads((d / "done.json").read_text())
    f = list(j.get("fmax", {}).values())[0] if j.get("fmax") else None
    log = (d / "nextpnr.log").read_text().split("Critical path report for clock")[-1]
    src = re.search(r"clk-to-q\s+[0-9.]+\s+[0-9.]+ Source (\S+)", log)
    snk = re.findall(r"Sink (\S+)", log)
    s = src.group(1).split(".")[-1] if src else "?"
    e = snk[-1].split(".")[-1] if snk else "?"
    lram = "LUT-RAM" if ("ram" in (snk[-1] if snk else "") and e in ("WE", "DI1", "DI2") or "WA" in e) else ""
    return f, f"{s} -> {e}{' (' + lram + ')' if lram else ''}"
print("| design | seed | release chipdb: Fmax, critical path | new chipdb: Fmax, critical path |")
print("|---|---|---|---|")
means = {}
for design in ("hft_tick_p4", "rv_soc_p5", "bram_p5"):
    for s in (1, 2, 3):
        a, b = R / "relb" / f"{design}_s{s}", R / "final" / f"{design}_s{s}"
        if not (a / "done.json").exists() or not (b / "done.json").exists():
            continue
        fa, pa = info(a); fb, pb = info(b)
        means.setdefault(design, ([], []))
        means[design][0].append(fa); means[design][1].append(fb)
        print(f"| {design} | {s} | {fa:.2f} MHz, {pa} | {fb:.2f} MHz, {pb} |")
for d, (a, b) in means.items():
    print(f"| {d} | mean | {statistics.mean(a):.2f} | {statistics.mean(b):.2f} ({100 * (statistics.mean(b) / statistics.mean(a) - 1):+.1f} %) |")
