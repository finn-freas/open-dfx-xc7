import collections
import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import device
import device_vivado_compare as dvc



def pins(xdc, rx):
    out = {}
    for line in Path(xdc).read_text().splitlines():
        m = re.search(r"set_property\s+(?:LOC|PACKAGE_PIN)\s+(\S+)\s+\[get_ports\s+\{?\s*([\w.]+(?:\[\d+\])?)", line)
        if m and re.search(rx, m.group(2)):
            out[m.group(2)] = m.group(1)
    return out


def site_features(feats, tile, half):
    out, pips = set(), 0
    for f in feats:
        p = f.split(".")
        if p[0] != tile:
            continue
        if len(p) >= 3 and re.fullmatch(r"(IOB|ILOGIC|OLOGIC|IDELAY|ODELAY)_Y[01]", p[1]):
            if p[1].endswith(half):
                out.add(".".join(p[1:]))
        elif len(p) == 3:
            pips += 1
    return out, pips


def main():
    part, xdc, ours, viv, outdir = sys.argv[1:6]
    rx = sys.argv[6] if len(sys.argv) > 6 else r"^eth_"
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    fo, uo = dvc.fasm(Path(ours), part, out / "ours.fasm")
    fv, uv = dvc.fasm(Path(viv), part, out / "vivado.fasm")
    r = device.resolve(part)
    rows = {row["pin"]: row for row in csv.DictReader(open(device.CONFIG["root"] / device.CONFIG["db"] / r["family"] / part / "package_pins.csv"))}
    lines, tot = [], collections.Counter()
    for port, pin in sorted(pins(xdc, rx).items()):
        row = rows[pin]
        iob = row["tile"]
        ioi = re.sub(r"IOB(33|18)", r"IOI\g<1>", iob).replace("IOI33", "IOI3")
        ty, sy = int(re.search(r"Y(\d+)$", iob).group(1)), int(re.search(r"Y(\d+)$", row["site"]).group(1))
        half = "Y1" if sy == ty else "Y0"
        if not any(f.startswith(iob + ".") for f in fo | fv):
            half = "Y0"
        ioi_tiles = sorted({f.split(".")[0] for f in fo | fv if re.fullmatch(re.sub(r"IOI3", r"IOI3(_TBYTESRC|_TBYTETERM)?", ioi), f.split(".")[0])}) or [ioi]
        so, sv, po, pv = set(), set(), 0, 0
        for t in [iob] + ioi_tiles:
            a, pa = site_features(fo, t, half)
            b, pb = site_features(fv, t, half)
            so |= {f"{'IOB' if t == iob else 'IOI'}:{x}" for x in a}
            sv |= {f"{'IOB' if t == iob else 'IOI'}:{x}" for x in b}
            po, pv = po + pa, pv + pb
        tot["equal"] += len(so & sv)
        tot["only_ours"] += len(so - sv)
        tot["only_vivado"] += len(sv - so)
        lines.append(f"{port} {pin} {row['site']} half {half}: equal {len(so & sv)}, only ours {len(so - sv)}, only Vivado {len(sv - so)}"
                     f"; tile pips ours {po} Vivado {pv}")
        for x in sorted(so - sv):
            lines.append(f"    only ours    {x}")
        for x in sorted(sv - so):
            lines.append(f"    only Vivado  {x}")
    head = (f"part {part}; unknown bits ours {uo} vivado {uv}; Ethernet pin site features: equal {tot['equal']}, "
            f"only ours {tot['only_ours']}, only Vivado {tot['only_vivado']}")
    (out / "rgmii_compare.txt").write_text(head + "\n" + "\n".join(lines) + "\n")
    print(head)


if __name__ == "__main__":
    main()
