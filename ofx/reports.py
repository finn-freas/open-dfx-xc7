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
    "xdc_warning_re": r"\(on line \d+\)|\(line \d+\)|^XDC: |^create_(generated_)?clock|none of this design's clocks|"
                      r"has no timing constraint and will be timed at the default",
    "xdc_critical_re": r"match(es|ed)? no|no \w+ matched|matched nothing|none of this design's clocks|NOT created|"
                       r"NOT applied|gone after packing|has no timing constraint",
    "xdc_warning_max": 12,
    "no_clock_re": r"Clock net '([^']+)' has no timing constraint and will be timed at the default ([\d.]+) MHz",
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


def xdc_warnings(d):
    text = nextpnr_log(d)
    if text is None:
        return []
    out, seen = [], set()
    free = (Path(d) / "fmax_mode.json").exists()
    for line in text.splitlines():
        if not line.startswith("Warning: "):
            continue
        body = line[len("Warning: "):].strip()
        if body in seen or not re.search(CONFIG["xdc_warning_re"], body):
            continue
        seen.add(body)
        m = re.search(CONFIG["no_clock_re"], body) if free else None
        if m:
            out.append((False, f"clock '{m.group(1)}' has no constraint: as fast as possible mode, timed at the nominal "
                               f"{m.group(2)} MHz target (not a requirement)"))
            continue
        out.append((bool(re.search(CONFIG["xdc_critical_re"], body)), body))
    return out


def print_xdc_warnings(d, indent="   "):
    w = xdc_warnings(d)
    n = CONFIG["xdc_warning_max"]
    for critical, body in w[:n]:
        print(f"{indent}{'CRITICAL WARNING' if critical else 'WARNING'}: XDC: {body}")
    if len(w) > n:
        print(f"{indent}... {len(w) - n} more XDC warning(s) in {Path(d) / 'nextpnr.log'}")
    return sum(c for c, _ in w)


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
        free = (Path(d) / "fmax_mode.json").exists()
        for clk, v in t.items():
            bad += v["status"] != "PASS" and not free
            print(f"{d.name:24s} {clk:28s} Fmax {v['fmax_mhz']:8.2f} MHz  target {v['target_mhz']:7.2f} MHz  "
                  + ("no clock constraint (nominal target)" if free else v["status"]) + f"  ({d / 'nextpnr.log'})")
        print_xdc_warnings(d)
        print_crossings(d)
    return bad


def partition_utilization(d, insts):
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
    log = Path(d) / "nextpnr.log"
    if not log.exists():
        return None
    line = None
    for ln in log.read_text(errors="replace").splitlines():
        if "Hold-fix summary: " in ln:
            line = ln.split("Hold-fix summary: ", 1)[1].strip()
    return line


def fold_summary(d):
    try:
        doc = json.loads((Path(d) / "ofx_defaults.json").read_text())
    except (OSError, ValueError):
        return []
    out = []
    r = doc.get("reset_fold_result")
    if r:
        txt = f"reset_fold: {r.get('folded')} flip-flop(s) folded, {r.get('netlist')} netlist in use"
        if r.get("fold_not_applied"):
            txt += f"; fold not applied: {r['check']}: {r['fold_not_applied']}"
        out.append(txt)
    m = doc.get("reset_fold_member")
    if m:
        if m.get("applied"):
            by = m.get("kept_by")
            if m.get("kept") and not by:
                try:
                    sd = json.loads((Path(d) / "seeds.json").read_text())
                except (OSError, ValueError):
                    sd = {}
                if sd.get("kept_netlist") == "folded":
                    by = sd.get("kept_member")
            txt = (f"reset_fold member: {m.get('folded')} flip-flop(s) folded, check {m.get('check')}; "
                   + (f"the {by} placer member's run on the folded netlist was kept" if m.get("kept") and by
                      else "its run was kept" if m.get("kept") else "its run was not the fastest"))
        else:
            pm = (doc.get("decision") or {}).get("placer_member")
            txt = (f"reset_fold member: not used ({m.get('why_not')}); the second member ran "
                   + (f"the {pm.get('name')} placer member" if pm else "a plain seed"))
        if m.get("init_skipped"):
            txt += f"; {len(m['init_skipped'])} left out for their power-up value (INIT guard)"
        out.append(txt)
    return out


def print_report(dirs, insts=()):
    for d in dirs:
        u = utilization(d)
        print(f"== {d}")
        if u is None:
            print("   no utilisation in nextpnr.log (not built yet)")
            continue
        for name, v in u.items():
            print(f"   {name:22s} {v['used']:7d} / {v['total']:7d}  {v['pct']:3d}%")
        free = (Path(d) / "fmax_mode.json").exists()
        for clk, v in (timing(d) or {}).items():
            print(f"   clock {clk}: {v['fmax_mhz']:.2f} MHz " + (f"(no clock constraint; nominal target {v['target_mhz']:.2f} MHz)"
                  if free else f"({v['status']} at {v['target_mhz']:.2f} MHz)"))
        print_xdc_warnings(d)
        h = hold_fix_summary(d)
        if h:
            print(f"   hold fix: {h}")
        for x in fold_summary(d):
            print(f"   {x}")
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
