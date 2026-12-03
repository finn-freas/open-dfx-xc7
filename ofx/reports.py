import json
import re
from pathlib import Path

CONFIG = {
    "fmax_re": r"Max frequency for clock\s+'([^']+)': ([\d.]+) MHz \((PASS|FAIL) at ([\d.]+) MHz\)",
    "util_re": r"Info:\s+([A-Za-z0-9_]+):\s+(\d+)/\s*(\d+)\s+(\d+)%",
    "keep_zero": ("SLICE_LUTX", "SLICE_FFX", "CARRY4", "RAMB36E1", "RAMB18E1", "DSP48E1", "BUFGCTRL"),
    "crossing_warnings": ("clock crossings through an MMCM / PLL", "clock crossings between clock buffers",
            "hold is not checked across clock buffers",
                          "hold-model: not modelled:"),
    "unsigned_re": r"Info: (Max delay|Max frequency|Min delay \(hold\)) for (.+?) -> (.+?)(?: \(worst at [^)]*\))?: "
                   r".*\(NOT SIGNED OFF at ([^,)]*)(?:, slack ([^)]*))?\)",
}


def nextpnr_log(d):
    f = Path(d) / "nextpnr.log"
    return f.read_text(errors="replace") if f.exists() else None


def timing(d):
    text = nextpnr_log(d)
    if text is None:
        return None
    clocks = {}
    for clk, f, st, tgt in re.findall(CONFIG["fmax_re"], text):
        clocks[clk] = {"fmax_mhz": float(f), "status": st, "target_mhz": float(tgt)}
    return clocks


def crossings(d):
    """nextpnr's clock-crossing lines of a build: the warnings (MMCM / PLL crossings not signed off; with the hold model,
    crossings it cannot bound), the crossings the design declares asynchronous with their reason (by constraint / by
    attribute, ASYNC_REG), and the per-pair slack lines that say NOT SIGNED OFF (the last report's value per pair).
    Returns (warnings, declared, unsigned) as lists of strings."""
    text = nextpnr_log(d)
    if text is None:
        return [], [], []
    warnings, declared, unsigned = [], [], {}
    for line in text.splitlines():
        if line.startswith("Warning: ") and any(k in line for k in CONFIG["crossing_warnings"]):
            body = line[len("Warning: "):]
            if body not in warnings:
                warnings.append(body)
        m = re.match(r"Info:\s+(declared asynchronous \(.*?\): .*?: \d+ endpoint\(s\))", line)
        if m and m.group(1) not in declared:
            declared.append(m.group(1))
        m = re.match(CONFIG["unsigned_re"], line)
        if m:
            kind = "hold" if m.group(1).startswith("Min") else "setup"
            slack = f"slack {m.group(5)}, " if m.group(5) else ""
            unsigned[(kind, m.group(2).strip(), m.group(3).strip())] = f"{slack}at {m.group(4)}"
    return warnings, declared, [f"{k[0]} {k[1]} -> {k[2]}: NOT SIGNED OFF ({v})" for k, v in unsigned.items()]


def print_crossings(d, indent="   "):
    warnings, declared, unsigned = crossings(d)
    for w in warnings:
        print(f"{indent}WARNING: {w}")
    for u in unsigned:
        print(f"{indent}clock pair {u}")
    for x in declared:
        print(f"{indent}{x}")
    return len(unsigned)


def utilization(d):
    text = nextpnr_log(d)
    if text is None or "Device utilisation:" not in text:
        return None
    block = text.rsplit("Device utilisation:", 1)[1]
    out = {}
    for line in block.splitlines()[1:]:
        m = re.search(CONFIG["util_re"], line)
        if not m:
            if out:
                break
            continue
        name, used, total, pct = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4))
        if used or name in CONFIG["keep_zero"]:
            out[name] = {"used": used, "total": total, "pct": pct}
    return out


def build_dirs(root):
    root = Path(root)
    if (root / "nextpnr.log").exists():
        return [root]
    return sorted(p.parent for p in root.glob("*/nextpnr.log"))


def print_timing(dirs):
    bad = 0
    for d in dirs:
        t = timing(d)
        if t is None:
            print(f"{d}: no nextpnr.log (not built yet)")
            continue
        if not t:
            print(f"{d}: no clock constraints reported")
        for clk, v in t.items():
            bad += v["status"] != "PASS"
            print(f"{d.name:24s} {clk:28s} Fmax {v['fmax_mhz']:8.2f} MHz  target {v['target_mhz']:7.2f} MHz  "
                  f"{v['status']}  ({d / 'nextpnr.log'})")
        print_crossings(d)
    return bad


def partition_utilization(d, insts):
    """Cells of each reconfigurable partition instance in a build's routed json, by cell type (the counterpart of
    Vivado's report_utilization -pblocks)."""
    f = next(iter(sorted(Path(d).glob("*_routed.json"))), None)
    if f is None or not insts:
        return None
    m = json.loads(f.read_text())
    top = next(v for v in m["modules"].values() if v.get("attributes", {}).get("top"))
    out = {i: {} for i in insts}
    for name, c in top["cells"].items():
        for i in insts:
            if name.startswith(i + "."):
                out[i][c["type"]] = out[i].get(c["type"], 0) + 1
    return out


def hold_fix_summary(d):
    """The hold fix's closing summary line of <d>/nextpnr.log (seconds, detours, buffers, flags left, unbounded), or
    None when the build ran without the fix."""
    log = Path(d) / "nextpnr.log"
    if not log.exists():
        return None
    line = None
    for ln in log.read_text(errors="replace").splitlines():
        if "Hold-fix summary: " in ln:
            line = ln.split("Hold-fix summary: ", 1)[1].strip()
    return line


def print_report(dirs, insts=()):
    for d in dirs:
        u = utilization(d)
        print(f"== {d}")
        if u is None:
            print("   no utilisation in nextpnr.log (not built yet)")
            continue
        for name, v in u.items():
            print(f"   {name:22s} {v['used']:7d} / {v['total']:7d}  {v['pct']:3d}%")
        for clk, v in (timing(d) or {}).items():
            print(f"   clock {clk}: {v['fmax_mhz']:.2f} MHz ({v['status']} at {v['target_mhz']:.2f} MHz)")
        h = hold_fix_summary(d)
        if h:
            print(f"   hold fix: {h}")
        print_crossings(d)
        for inst, cells in (partition_utilization(d, insts) or {}).items():
            print(f"   partition {inst}: " + (", ".join(f"{t} {k}" for t, k in sorted(cells.items())) or "no cells"))
        bit = next(iter(sorted(d.glob("*.bit"))), None)
        if bit:
            print(f"   bitstream {bit} ({bit.stat().st_size} bytes)")


def pr_check_summary(checks):
    out = []
    for f in sorted(Path(checks).glob("pr_check_*.json")):
        if f.name == "pr_check_multi.json":
            continue
        r = json.loads(f.read_text())
        ok = not r.get("outside") and not r.get("foreign_words")
        out.append((f, ok, r.get("differing"), len(r.get("inside", [])), len(r.get("outside", []))))
    return out
