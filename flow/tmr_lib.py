"""Timer accuracy (docs/wip/timer-accuracy.md): loaders for a replayed nextpnr build (flow/tmr_replay.py: SDF, arc dump)
and the Vivado outputs of the same placed and routed design (full import), and a small setup STA over nextpnr's own
arcs so that a changed delay model can be evaluated on identical routes without regenerating a chipdb."""
import json, os, re, statistics, sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
W = Path("/mnt/c/Users/finnf/open-dfx-xc7-vivado")
REPLAY = ROOT / "build/tmr/replay"

WIRE_CLASSES = [
    ("single", r"^[NSEW][NSEWLR]1BEG"),
    ("double", r"^[NSEW]{2}2BEG"),
    ("quad", r"^[NSEW]{2}4BEG"),
    ("hex", r"^[NSEW]{2}6BEG"),
    ("long", r"^(LH|LV|LVB)(_L)?\d+$"),
    ("bounce", r"^(BYP_ALT|FAN_ALT|BYP_BOUNCE|FAN_BOUNCE|GFAN)"),
    ("imux", r"^IMUX(_L)?\d+$"),
    ("byp", r"^BYP(_L)?\d+$"),
    ("ctrl", r"^(FAN|CTRL)(_L)?\d+$"),
    ("clkin", r"^(CLK|GCLK)"),
    ("logic_outs", r"^LOGIC_OUTS"),
]
WIRE_RE = [(n, re.compile(p)) for n, p in WIRE_CLASSES]
OUTPIN = re.compile(r"^CLB[LM]{2}_(?:L|LL|M)_([A-D])(Q|MUX)?$")
COUT = re.compile(r"^CLB[LM]{2}_(?:L|LL|M)_COUT(_N)?$")
LUTPIN = re.compile(r"^CLB[LM]{2}_(?:L|LL|M)_[A-D]([1-6])$")
SITEPIN = re.compile(r"^CLB[LM]{2}_(?:L|LL|M)_([A-D]X|CE|SR|CIN|CLK|WE)$")
LONGIDX = re.compile(r"(?<=^LV|^LH)(_L)?[0-9]+$|(?<=^LVB)(_L)?[0-9]+$")
ESC = re.compile(r"[\\](.)")


def exact_name(name):
    """Export name (build/exact/src) of a full-import name (<n>_full_exact, or this agent's <n>_tmrf_exact)."""
    return re.sub(r"_(full|tmrf)_exact$", "_exact", name)


def unesc(s):
    return ESC.sub(lambda m: m.group(1), s)


def tmax(t):
    return float(t.strip("()").split(":")[-1])


def parse_sdf(path):
    iopath, setup = {}, {}
    inst = None
    io = re.compile(r"^\(IOPATH (\S+) (\S+) (\([^)]*\)) (\([^)]*\))\)$")
    sh = re.compile(r"^\(SETUPHOLD \((pos|neg)edge (\S+)\) \((pos|neg)edge (\S+)\) (\([^)]*\)) (\([^)]*\))\)$")
    for line in Path(path).read_text().splitlines():
        s = line.strip()
        if s.startswith("(INSTANCE "):
            inst = unesc(s[10:-1])
            continue
        m = io.match(s)
        if m:
            iopath[(inst, m.group(1), m.group(2))] = max(tmax(m.group(3)), tmax(m.group(4)))
            continue
        m = sh.match(s)
        if m:
            k = (inst, m.group(2), m.group(4))
            setup[k] = max(setup.get(k, -1e9), tmax(m.group(5)))
    return iopath, setup


def wire_class(w):
    for n, r in WIRE_RE:
        if r.match(w):
            return n
    return None


class Arc:
    __slots__ = ("net", "dc", "dp", "sc", "sp", "phys", "total", "ovr", "fo", "pips", "cls", "out", "entry",
                 "site_only", "port", "branch", "sub")


def parse_arcs(path):
    """Arc dump of the tmr binary (-o arc-dump), written before fixup_routing: LUT sinks carry the pre-permutation
    port; the physical pin is read from the permutation pip. Returns {(sink cell, port after fixup): Arc}."""
    arcs, cur, nsink = {}, None, 0

    def fin(a):
        if a is None:
            return
        cls = Counter()
        a.out = a.entry = None
        a.phys = None
        a.site_only = True
        for name, intr, tot in a.pips:
            dst, _, src = name.split("/", 1)[1].partition("/")
            if "." in dst:
                m = LUTPIN.match(src)
                if m:
                    a.phys = "A" + m.group(1)
                continue
            m = OUTPIN.match(dst)
            if m:
                a.out = {"": "direct", "Q": "q", "MUX": "mux"}[m.group(2) or ""]
                continue
            if COUT.match(dst):
                a.out = "cout"
                continue
            m = SITEPIN.match(dst)
            if m:
                a.entry = "x" if m.group(1)[-1] == "X" else m.group(1).lower()
                continue
            c = wire_class(dst)
            if c:
                cls[c] += 1
                a.site_only = False
            elif dst.startswith(("BRAM_", "DSP_")) or "INT_INTERFACE" in dst:
                cls["hard"] += 1
                a.site_only = False
            elif not LUTPIN.match(dst) and not dst.startswith("CLB"):
                cls["other"] += 1
                a.site_only = False
        a.cls = cls
        a.port = a.phys if (a.phys and re.fullmatch(r"A[1-6]", a.sp)) else a.sp
        arcs[(a.sc, a.port)] = a

    for ln in Path(path).read_text().splitlines():
        f = ln.split("\t")
        if f[0] == "A":
            fin(cur)
            cur = Arc()
            cur.net, cur.dc, cur.dp, cur.sc, cur.sp = f[1:6]
            cur.total, cur.ovr, cur.fo = int(f[6]), f[7] == "1", int(f[8])
            cur.pips, nsink = [], 0
        elif f[0] == "S":
            nsink += 1
        elif f[0] == "P" and nsink == 1:
            cur.pips.append((f[1], int(f[2]), int(f[3])))
    fin(cur)
    kids = defaultdict(set)
    for a in arcs.values():
        prev = None
        for name, _, _ in reversed(a.pips):
            kids[(a.net, prev)].add(name)
            prev = name
    for a in arcs.values():
        prev, b = None, []
        for name, _, _ in reversed(a.pips):
            b.append(len(kids[(a.net, prev)]) - 1)
            prev = name
        a.branch = b[::-1]
    nsink, npip = Counter(), {}
    for a in arcs.values():
        for name, _, _ in a.pips:
            nsink[(a.net, name)] += 1

    def size(net, name):
        k = (net, name)
        if k not in npip:
            npip[k] = 1 + sum(size(net, c) for c in kids.get(k, ()))
        return npip[k]

    sys.setrecursionlimit(100000)
    for a in arcs.values():
        a.sub = [(nsink[(a.net, name)], size(a.net, name)) for name, _, _ in a.pips]
    return arcs


class Design:
    """nextpnr side of one replayed build."""

    def __init__(self, tag, name):
        self.name = name
        self.dir = REPLAY / tag / name
        self.src = ROOT / "build/exact/src" / name
        self.arcs = parse_arcs(self.dir / "arcs.txt")
        self.iopath, self.setup = parse_sdf(self.dir / "npr.sdf")
        self.pinmap = {k: tuple(v) for k, v in json.loads((self.src / "pinmap.json").read_text()).items()}
        m = re.search(r"_p(\d+)_", name)
        self.period = float(m.group(1)) * 1000.0
        self.clkports = defaultdict(set)
        for (inst, port, clk) in self.setup:
            self.clkports[inst].add(clk)
        for (inst, a, b) in self.iopath:
            if re.match(r"^(CK|CLK)", a):
                self.clkports[inst].add(a)
        self.cellarcs = defaultdict(list)
        self.launch = []
        for (inst, a, b), d in self.iopath.items():
            if a in self.clkports[inst]:
                self.launch.append((inst, b, d, a))
            else:
                self.cellarcs[(inst, a)].append((b, d))

    def sta(self, net_delay=None, cell_delay=None, launch_delay=None, setup_delay=None, skip=None):
        """Setup analysis as nextpnr does it (one clock, no skew). Returns {(inst, port): arrival + setup} for every
        endpoint; the delay callbacks default to nextpnr's own values. self._arr / self._pred hold the arrivals."""
        nd = net_delay or (lambda k, a: a.total)
        cd = cell_delay or (lambda inst, a, b, d: d)
        ld = launch_delay or (lambda inst, b, d, clk: d)
        sd = setup_delay or (lambda inst, port, d: d)
        skip = skip or (lambda inst: False)
        arr, pred = {}, {}
        indeg = Counter()
        edges = defaultdict(list)
        for k, a in self.arcs.items():
            if a.sc in self.clkports and k[1] in self.clkports[a.sc]:
                continue
            edges[(a.dc, a.dp)].append((k, nd(k, a)))
        for (inst, a), lst in self.cellarcs.items():
            for b, d in lst:
                edges[(inst, a)].append(((inst, b), cd(inst, a, b, d)))
        for u, lst in edges.items():
            for v, _ in lst:
                indeg[v] += 1
        for inst, b, d, clk in self.launch:
            if skip(inst):
                continue
            arr[(inst, b)] = max(arr.get((inst, b), -1e18), ld(inst, b, d, clk))
        nodes = set(edges) | {v for l in edges.values() for v, _ in l}
        q = [n for n in nodes if indeg[n] == 0]
        while q:
            u = q.pop()
            au = arr.get(u)
            for v, d in edges.get(u, ()):
                if au is not None and au + d > arr.get(v, -1e18):
                    arr[v] = au + d
                    pred[v] = u
                indeg[v] -= 1
                if indeg[v] == 0:
                    q.append(v)
        ends = {}
        for (inst, port, clk), s in self.setup.items():
            if skip(inst) or (inst, port) not in arr:
                continue
            ends[(inst, port)] = arr[(inst, port)] + sd(inst, port, s)
        self._pred = pred
        self._arr = arr
        return ends

    def trace(self, end):
        p = [end]
        while p[-1] in self._pred:
            p.append(self._pred[p[-1]])
        return p[::-1]


class Viv:
    """Vivado's outputs for the same design (root = exact | rrt2 | tmr under the Windows build directory)."""

    def __init__(self, root, name, design):
        self.dir = W / "build" / root / name
        self.ok = (self.dir / "paths_noicap.txt").exists() and (self.dir / "slack.txt").exists()
        if not self.ok:
            return
        pm = design.pinmap
        self.net = {}
        f = self.dir / "net_delays.txt"
        if f.exists():
            for ln in f.read_text(errors="replace").splitlines():
                p, _, v = ln.partition("\t")
                try:
                    self.net[p] = float(v)
                except ValueError:
                    pass
        self.paths = []
        for ln in (self.dir / "paths_noicap.txt").read_text(errors="replace").splitlines():
            f = ln.rstrip().split("\t")
            if len(f) < 4:
                continue
            self.paths.append({"slack": float(f[0]) * 1000, "net": float(f[1]) * 1000, "logic": float(f[2]) * 1000,
                               "pins": f[3].split(" ")})
        kv = dict(l.split(None, 1) for l in (self.dir / "slack.txt").read_text().splitlines() if " " in l)
        self.wns = float(kv["wns_noicap"]) * 1000
        bad = set()
        lg = (self.dir / "route_log.txt").read_text(errors="replace").splitlines()
        completed = any(l.startswith("final fixed") for l in lg)
        for l in lg:
            f = l.split(" ", 2)
            if f[0] in ("partial", "pass1", "vivado", "unfixed") and len(f) > 1:
                bad.add(f[1])
        self.completed = completed
        self.bad_vnets = bad
        self.bad_nets = set()
        nn = 0
        rt = W / "designs/exact" / name / "routes.txt"
        if not rt.exists():
            rt = design.src / "routes.txt"
        rl = re.compile(r"^\{(.*?)\} \{(.*?)\}")
        bydrv = {(a.dc, a.dp): a.net for a in design.arcs.values()}
        ours = set(bydrv.values())
        seen = set()
        for ln in rt.read_text(errors="replace").splitlines():
            m = rl.match(ln)
            if not m or m.group(2) not in bad:
                continue
            k = pm.get(m.group(1))
            a = design.arcs.get(k) if k else None
            net = a.net if a is not None else bydrv.get(k)
            if net is not None:
                self.bad_nets.add(net)
                seen.add(m.group(2))
        for b in bad - seen:
            if b in ours:
                self.bad_nets.add(b)
                seen.add(b)
        self.bad_mapped = len(seen)
        self.changed = set()
        self.unverified = set()
        self.check = "log"
        dump = self.dir / "routes_dump.txt"
        old = W / "build/exact" / re.sub(r"_tmrf_exact$", "_full_exact", name) / "net_delays.txt"
        if dump.exists() and os.environ.get("TMR_NODUMP") != "1":
            self.check = "route dump"
            up, sink = {}, {}
            for ln in dump.read_text(errors="replace").splitlines():
                f = ln.split("	")
                if f[0] == "N":
                    up = {}
                elif f[0] == "P" and len(f) > 2:
                    up[f[2]] = f[1]
                elif f[0] == "S" and len(f) > 2:
                    for n in f[2].split(" "):
                        seq = []
                        while n and len(seq) < 200:
                            seq.append(LONGIDX.sub("", n.split("/")[-1]))
                            n = up.get(n)
                        if len(seq) > 1 or f[1] not in sink:
                            sink.setdefault(f[1], []).append(seq)
            for pin in self.net:
                k = pm.get(pin)
                a = design.arcs.get(k) if k else None
                if a is None or a.site_only:
                    continue
                mine = [nm.split("/", 1)[1].partition("/")[0] for nm, _, _ in a.pips]
                mine = [LONGIDX.sub("", w) for w in mine if "." not in w]
                if pin not in sink:
                    self.unverified.add(pin)
                elif mine not in sink[pin] and not any(len(s) > 1 and s == mine[-len(s):] for s in sink[pin]):
                    self.changed.add(pin)
        elif completed and self.dir.parent.name != "exact" and old.exists():
            self.check = "old import"
            for ln in old.read_text(errors="replace").splitlines():
                p, _, x = ln.partition("	")
                try:
                    if p in self.net and abs(self.net[p] - float(x)) > 2:
                        self.changed.add(p)
                except ValueError:
                    pass

    def ours(self, pin, arc):
        """Vivado timed this sink on our pips."""
        return arc.net not in self.bad_nets and pin not in self.changed and pin not in self.unverified

    def detailed(self):
        """Per-step cell and net values of the report_timing paths (paths_noicap.rpt)."""
        f = self.dir / "paths_noicap.rpt"
        out, cur, sec, pend = [], None, 0, None
        num = r"(-?\d+\.\d+)"
        r_slack = re.compile(r"^Slack(?: \((MET|VIOLATED)\))?\s*:\s*" + num + "ns")
        r_hdr = [("skew", re.compile(r"^\s+Clock Path Skew:\s+" + num)),
                 ("unc", re.compile(r"^\s+Clock Uncertainty:\s+" + num)),
                 ("cpr", re.compile(r"^\s+Clock Pessimism Removal \(CPR\):\s+" + num))]
        r_pend = re.compile(r"(\w+) \(((?:Prop|Setup|Hold)_\S+)\)\s*$")
        r_cell = re.compile(r"(\w+) \(((?:Prop|Setup|Hold)_\S+)\)\s+" + num + r"\s+" + num + r"\s*[rf]?\s*(\S*)$")
        r_net = re.compile(r"net \(fo=(\d+), (\w+)\)\s+" + num + r"\s+" + num)
        r_pin = re.compile(r"\s[rf]\s+(\S+/\S+)$")
        for raw in f.read_text(errors="replace").splitlines():
            line = raw.rstrip()
            m = r_slack.match(line)
            if m:
                cur = {"slack": float(m.group(2)), "steps": []}
                out.append(cur)
                sec, pend = 0, None
                continue
            if cur is None:
                continue
            for key, pat in r_hdr:
                m = pat.match(line)
                if m:
                    cur[key] = float(m.group(1))
            if re.match(r"^\s+-{20,}", line):
                sec += 1
                continue
            if sec == 0:
                continue
            if pend is not None:
                line = pend + " " + line.strip()
                pend = None
            if r_pend.search(line):
                pend = line
                continue
            m = r_cell.search(line)
            if m:
                if m.group(2).startswith("Prop") and sec == 2:
                    st = cur["steps"]
                    if st and st[-1][0] == "net" and st[-1][4] is None and "/" in m.group(5):
                        cell, opin = m.group(5).rsplit("/", 1)
                        mid = m.group(2).split("_", 2)[2]
                        if mid.lower().endswith("_" + opin.lower()):
                            st[-1][4] = cell + "/" + mid[:-len(opin) - 1]
                    st.append(["cell", m.group(1), m.group(2), float(m.group(3)), m.group(5)])
                elif sec == 3 and m.group(2).startswith("Setup"):
                    cur["setup"] = (m.group(1), m.group(2), -float(m.group(3)))
                continue
            m = r_net.search(line)
            if m and sec == 2:
                cur["steps"].append(["net", m.group(2), int(m.group(1)), float(m.group(3)), None])
                continue
            m = r_pin.search(line)
            if m and sec == 2 and cur["steps"] and cur["steps"][-1][0] == "net" and cur["steps"][-1][4] is None:
                cur["steps"][-1][4] = m.group(1)
        return out


def stat(v):
    if not v:
        return "n 0"
    a = sorted(v)
    return (f"n {len(v)} mean {statistics.mean(v):+.0f} sd {statistics.pstdev(v):.0f} "
            f"p10 {a[int(0.1 * (len(a) - 1))]:+.0f} med {statistics.median(v):+.0f} p90 {a[int(0.9 * (len(a) - 1))]:+.0f}")


def lstsq(X, y, ridge=1e-6):
    """Least squares by the normal equations (no numpy on this machine): X = list of rows, y = list."""
    n = len(X[0])
    A = [[0.0] * (n + 1) for _ in range(n)]
    for row, yy in zip(X, y):
        nz = [(i, v) for i, v in enumerate(row) if v]
        for i, vi in nz:
            Ai = A[i]
            for j, vj in nz:
                Ai[j] += vi * vj
            Ai[n] += vi * yy
    for i in range(n):
        A[i][i] += ridge
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(A[r][c]))
        A[c], A[piv] = A[piv], A[c]
        d = A[c][c]
        if abs(d) < 1e-12:
            continue
        for r in range(n):
            if r != c and A[r][c]:
                f = A[r][c] / d
                Ar, Ac = A[r], A[c]
                for k in range(c, n + 1):
                    Ar[k] -= f * Ac[k]
    return [A[i][n] / A[i][i] if abs(A[i][i]) > 1e-12 else 0.0 for i in range(n)]
