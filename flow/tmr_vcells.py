"""Timer accuracy: Vivado's cell arc values on the detailed report paths, keyed by what nextpnr knows about the arc
(physical pin, output port, how the driver leaves its slice, whether the input net is site-internal), next to ours.
For an arc whose input net is routed the comparable Vivado number is the HOP: report net + report cell - the sink's
get_net_delays value (the report moves delay between a net and the cell after it; the sum is what the path gets).

  tmr_vcells.py TAG ROOT NAME..."""
import re, statistics, sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tmr_lib as T
import tmr_cmp as C


def main():
    tag, root = sys.argv[1], sys.argv[2]
    hop = defaultdict(list)
    launch = defaultdict(list)
    setup = defaultdict(list)
    for name in sys.argv[3:]:
        d = T.Design(tag, T.exact_name(name))
        v = T.Viv(root, name, d)
        if not v.ok:
            continue
        outkind = defaultdict(set)
        for a in d.arcs.values():
            outkind[(a.dc, a.dp)].add(C.out_kind(a))
        seen = set()
        for p in v.detailed():
            st = p["steps"]
            if not st:
                continue
            o = d.pinmap.get(st[0][4])
            if st[0][0] == "cell" and o and o not in seen:
                seen.add(o)
                la = [dd for (inst, b, dd, clk) in d.launch if (inst, b) == o]
                if la:
                    launch[(st[0][1], re.sub(r"\[\d+\]", "", st[0][2]), "+".join(sorted(outkind.get(o, {"?"}))))].append((st[0][3] * 1000, max(la)))
            for i, s in enumerate(st):
                if s[0] != "cell" or i == 0 or st[i - 1][0] != "net" or st[i - 1][4] is None:
                    continue
                ipin = st[i - 1][4]
                ip, op = d.pinmap.get(ipin), d.pinmap.get(s[4])
                arc = d.arcs.get(ip) if ip else None
                if arc is None or op is None or (ipin, s[4]) in seen:
                    continue
                seen.add((ipin, s[4]))
                ours = d.iopath.get((ip[0], ip[1], op[1]))
                nd = v.net.get(ipin)
                if arc.site_only:
                    key = (s[1][:5], re.sub(r"\d", "", ip[1]) if s[1].startswith("LUT") else ip[1], op[1], "site-in", "")
                    val = s[3] * 1000 + st[i - 1][3] * 1000
                    on = arc.total
                elif st[i - 1][1] == "routed" and nd is not None and v.ours(ipin, arc):
                    key = (s[1][:5], "A" if s[1].startswith("LUT") else ip[1], op[1], "routed-in", "")
                    val = s[3] * 1000 + st[i - 1][3] * 1000 - nd
                    on = 0
                else:
                    continue
                hop[key].append((val, ours, on))
            if "setup" in p and st[-1][0] == "net" and st[-1][4]:
                e = d.pinmap.get(st[-1][4])
                arc = d.arcs.get(e) if e else None
                su = [x for (inst, port, clk), x in d.setup.items() if e and inst == e[0] and port == e[1]]
                if arc is not None and su and st[-1][4] not in seen:
                    seen.add(st[-1][4])
                    src = arc.dp if arc.site_only else ("x" if arc.entry == "x" else "routed")
                    nd = v.net.get(st[-1][4])
                    val = p["setup"][2] * 1000 + st[-1][3] * 1000 - (nd if (not arc.site_only and nd is not None) else 0)
                    if arc.site_only or (st[-1][1] == "routed" and v.ours(st[-1][4], arc)):
                        setup[(p["setup"][0], p["setup"][1], src)].append((val, max(su), arc.total if arc.site_only else 0))
    print("## launch (clock to output): cell, arc, how the output leaves | n | Vivado values | ours")
    for k in sorted(launch):
        L = launch[k]
        print(f"  {k} n {len(L)} Vivado {dict(Counter(round(x[0]) for x in L).most_common(4))} ours {round(statistics.mean(x[1] for x in L))}")
    print("## cell arcs: cell, input, output, input net | n | Vivado hop (see doc string) mean sd [common values] | ours cell (+ ours site net)")
    for k in sorted(hop):
        L = hop[k]
        if len(L) < 3:
            continue
        ours = [x[1] for x in L if x[1] is not None]
        print(f"  {k[:4]} n {len(L)} Vivado {statistics.mean(x[0] for x in L):.0f} sd {statistics.pstdev([x[0] for x in L]):.0f} "
              f"{dict(Counter(round(x[0]) for x in L).most_common(4))} ours {round(statistics.mean(ours)) if ours else None} + {round(statistics.mean(x[2] for x in L))}")
    print("## setup: cell, check, input from | n | Vivado setup (+ report net - net_delays for routed) | ours setup (+ ours site net)")
    for k in sorted(setup):
        L = setup[k]
        print(f"  {k} n {len(L)} Vivado {statistics.mean(x[0] for x in L):.0f} sd {statistics.pstdev([x[0] for x in L]):.0f} "
              f"{dict(Counter(round(x[0]) for x in L).most_common(4))} ours {round(statistics.mean(x[1] for x in L))} + {round(statistics.mean(x[2] for x in L))}")


main()
