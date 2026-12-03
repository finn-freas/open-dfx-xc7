import json
import re
import sys
from pathlib import Path

CONFIG = {
    "buffers": {"BUFG": ("I", "O"), "BUFH": ("I", "O"), "BUFHCE": ("I", "O"), "BUFGCE": ("I", "O"),
                "BUFGCTRL": ("I0", "O")},
    "outputs": (("TXOUTCLK", "TX"), ("RXOUTCLK", "RX")),
}


def num(v, default=None):
    if v is None:
        return default
    if isinstance(v, int):
        return v
    v = v.strip()
    return int(v, 2) if re.fullmatch(r"[01]+", v) else default


def const(bits):
    if bits is None or any(b not in ("0", "1") for b in bits):
        return None
    return sum(1 << i for i, b in enumerate(bits) if b == "1")


def xdc_clocks(text):
    ports, nets = {}, set()
    for line in text.splitlines():
        line = line.split("#")[0]
        if "create_clock" not in line:
            continue
        p = re.search(r"-period\s+([\d.]+)", line)
        for kind, name in re.findall(r"get_(ports|nets)\s+\{?\s*([^\s\]\}]+)", line):
            if kind == "ports" and p:
                ports[name] = float(p.group(1))
            elif kind == "nets":
                nets.add(name)
    return ports, nets


def derive(mod, port_period):
    cells, notes, out = mod["cells"], [], []
    names = {}
    for n, v in mod["netnames"].items():
        for b in v["bits"]:
            if isinstance(b, int) and (b not in names or (names[b][0], len(names[b][1])) > (v.get("hide_name", 0), len(n))):
                names[b] = (v.get("hide_name", 0), n)
    driver, loads = {}, {}
    for cn, c in cells.items():
        for pin, bits in c["connections"].items():
            d = c.get("port_directions", {}).get(pin)
            for b in bits:
                if isinstance(b, int):
                    if d == "output":
                        driver[b] = (cn, pin)
                    else:
                        loads.setdefault(b, []).append((cn, pin))
    port_bit = {b: p for p, v in mod["ports"].items() if v["direction"] == "input" for b in v["bits"]}

    def bit(cell, pin):
        b = cells[cell]["connections"].get(pin, [None])
        return b[0] if len(b) == 1 and isinstance(b[0], int) else None

    def refclk_period(common, sel_pin):
        sel = const(cells[common]["connections"].get(sel_pin))
        pin = {1: "GTREFCLK0", 2: "GTREFCLK1"}.get(sel)
        b = bit(common, pin) if pin else None
        d = driver.get(b)
        if d is None or cells[d[0]]["type"] != "IBUFDS_GTE2" or d[1] != "O":
            return None
        for ipin in ("I", "IB"):
            p = port_bit.get(bit(d[0], ipin))
            if p in port_period:
                return port_period[p]
        return None

    for cn, c in cells.items():
        if c["type"] != "GTPE2_CHANNEL":
            continue
        par = c["parameters"]
        for opin, d in CONFIG["outputs"]:
            b = bit(cn, opin)
            if b is None or b not in loads:
                continue
            pll = const(c["connections"].get(f"{d}SYSCLKSEL"))
            sel = const(c["connections"].get(f"{d}OUTCLKSEL"))
            if pll is None or sel is None:
                notes.append(f"{cn}.{opin}: {d}SYSCLKSEL / {d}OUTCLKSEL is not constant, no clock derived")
                continue
            k = pll & 1
            src = driver.get(bit(cn, f"PLL{k}CLK"))
            if src is None or cells[src[0]]["type"] != "GTPE2_COMMON":
                notes.append(f"{cn}.{opin}: PLL{k}CLK is not driven by a GTPE2_COMMON, no clock derived")
                continue
            cpar = cells[src[0]]["parameters"]
            ref = refclk_period(src[0], f"PLL{k}REFCLKSEL")
            if ref is None:
                notes.append(f"{cn}.{opin}: no create_clock found on the reference clock of PLL{k}, no clock derived")
                continue
            n1, n2, m = (num(cpar.get(f"PLL{k}_{x}"), dflt) for x, dflt in (("FBDIV_45", 5), ("FBDIV", 4), ("REFCLK_DIV", 1)))
            div, width = num(par.get(f"{d}OUT_DIV"), 2), num(par.get(f"{d}_DATA_WIDTH"), 20)
            internal = 16 if width in (16, 32) else 20
            if sel in (1, 2):
                period = ref * m / (n1 * n2) * div / 2 * internal
            elif sel in (3, 4):
                period = ref * (sel - 2)
            else:
                continue
            seen = set()
            while b not in seen:
                seen.add(b)
                nxt = [(lc, lp) for lc, lp in loads.get(b, []) if CONFIG["buffers"].get(cells[lc]["type"], ("",))[0] == lp]
                if len(nxt) != 1:
                    break
                ob = bit(nxt[0][0], CONFIG["buffers"][cells[nxt[0][0]]["type"]][1])
                if ob is None:
                    break
                b = ob
            out.append((names[b][1], round(period, 3), f"{cn}.{opin}"))
    return out, notes


def pin_clocks(text, clocks):
    by_pin = {}
    for net, _, src in clocks:
        cell, pin = src.rsplit(".", 1)
        by_pin[f"{cell}/{pin}"] = by_pin[cell.replace(".", "/") + "/" + pin] = net
    lines, moved = [], []
    for line in text.splitlines():
        m = re.search(r"\[\s*get_pins\s+\{?\s*([^\s\]\}]+)\s*\}?\s*\]", line) if "create_clock" in line.split("#")[0] else None
        p = re.search(r"-period\s+([\d.]+)", line)
        net = by_pin.get(m.group(1)) if m else None
        if net and p:
            lines.append(f"create_clock -period {p.group(1)} [get_nets {{{net}}}]")
            moved.append((m.group(1), net, p.group(1)))
        else:
            lines.append(line)
    return "\n".join(lines) + "\n", moved


def main():
    js, top, xin, xout = sys.argv[1:5]
    mod = json.loads(Path(js).read_text())["modules"].get(top)
    if mod is None:
        return
    if not any(c["type"] == "GTPE2_CHANNEL" for c in mod["cells"].values()):
        return
    text = Path(xin).read_text()
    ports, _ = xdc_clocks(text)
    clocks, notes = derive(mod, ports)
    text, moved = pin_clocks(text, clocks)
    for pin, net, period in moved:
        print(f"gt_clocks: create_clock on pin {pin} moved to net {net} ({period} ns)")
    _, nets = xdc_clocks(text)
    add, done = [], set(nets)
    for net, period, src in clocks:
        if net in done:
            continue
        done.add(net)
        add.append(f"create_clock -period {period:.3f} [get_nets {{{net}}}]")
        print(f"gt_clocks: {src} -> net {net}: {period:.3f} ns ({1000 / period:.2f} MHz)")
    for n in notes:
        print(f"gt_clocks: {n}")
    if add:
        text = text.rstrip("\n") + "\n# derived GT output clocks (flow/gt_clocks.py)\n" + "\n".join(add) + "\n"
    if add or moved:
        Path(xout).write_text(text)


if __name__ == "__main__":
    main()
