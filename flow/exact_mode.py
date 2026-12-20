import os
import re
import sys
import time
from pathlib import Path

SKIP = re.compile(r"_(full|tmrf)_exact$")
PLACED = re.compile(r"^\s*placed (\d+) failed (\d+) lockpins (\d+)(.*)$", re.M)
BADLINE = re.compile(r"^\s*(macro_fail|macro_bel|missing|lr_fail|lr_missing) ", re.M)
STALE_S = 4 * 3600
_seen = {}
_seen_tcl = {}
TCL_EQUIV = {
    frozenset({"build_rte.tcl:63bedc0d"}): frozenset({"build_rte.tcl:e7419b1c", "mux_group.tcl:0496b981"}),
    frozenset({"build_rte.tcl:3db2bf90", "mux_group.tcl:0496b981"}):
        frozenset({"build_rte.tcl:e7419b1c", "mux_group.tcl:0496b981"}),
    frozenset({"full_import.tcl:8cc58ea2", "mux_group.tcl:0496b981"}):
        frozenset({"full_import.tcl:a90ab8b6", "mux_group.tcl:0496b981"}),
    frozenset({"build_rte.tcl:6d7e7dfa", "mux_group.tcl:94ace6ae"}):
        frozenset({"build_rte.tcl:e7419b1c", "mux_group.tcl:0496b981"}),
    frozenset({"full_import.tcl:8cc58ea2", "mux_group.tcl:94ace6ae"}):
        frozenset({"full_import.tcl:a90ab8b6", "mux_group.tcl:0496b981"}),
    frozenset({"full_import.tcl:d8de6479", "mux_group.tcl:94ace6ae"}):
        frozenset({"full_import.tcl:af91f048", "mux_group.tcl:94ace6ae"}),
}
TCL_CLASSES = {
    frozenset({"full_import.tcl:1913546b", "mux_group.tcl:94ace6ae"}):
        "full import, O6-exit description by FIMP_O6EXIT: default fimp-v2, site = fimp-v1",
    frozenset({"full_import.tcl:953df86d", "mux_group.tcl:94ace6ae"}):
        "full import, branch impm, opt-in FIMP_O6EXIT=tile",
    frozenset({"full_import.tcl:0a1a6a24", "mux_group.tcl:94ace6ae"}):
        "full import, branch impm, opt-in FIMP_O6EXIT=tile",
    frozenset({"full_import.tcl:af91f048", "mux_group.tcl:94ace6ae"}):
        "full import, multi-root nets chained (fimp-v1 default before the fimp-v2 merge)",
    frozenset({"full_import.tcl:a90ab8b6", "mux_group.tcl:0496b981"}): "full import, old class (one root per split net)",
}
DESC_LABEL = {"v2": "fimp-v2", "v1": "fimp-v1 (site-pip O6 exit)", "X-free": "X free pins",
              "X-pins": "X our pins (site-pip O6 exit)", "X": "X (form not recorded)", "?": "description unknown"}


def _text(f):
    b = f.read_bytes()
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16", errors="replace")
    return b.decode("utf-8-sig", errors="replace")


def _vref(d):
    im = d / "import_mode.txt"
    if im.exists():
        return _text(im).split()[1:2] in (["vref"], ["vref_po"])
    src = d.parent.parent.parent / "designs" / "exact" / d.name / "mode.txt"
    return src.exists() and src.read_text().strip().startswith("vref")


def mode(d):
    d = Path(d)
    if SKIP.search(d.name):
        return "full", 0, "full import (name)"
    sl, st = d / "slack.txt", d / "status.txt"
    if not sl.exists():
        return None, 0, "no slack.txt"
    if not st.exists():
        if time.time() - sl.stat().st_mtime > STALE_S:
            return "incomplete", 0, "slack.txt without status.txt for more than 4 hours"
    elif not _text(st).startswith("rc 0"):
        return "incomplete", 0, "status " + _text(st).split("\n", 1)[0].strip()
    if _vref(d):
        return None, 0, "vref"
    if (d / "route_error.txt").exists():
        return "incomplete", 0, "route_error.txt"
    f = d / "place_log.txt"
    if not f.exists():
        return "incomplete", 0, "slack.txt without place_log.txt"
    txt = _text(f)
    pl = PLACED.findall(txt)
    if "unplaced_before_place_design" in txt or re.search(r"^\s*placed_after_sitepips ", txt, re.M):
        return "full", 0, "full import (place_log)"
    if not pl:
        return "incomplete", 0, "place_log.txt without its final placed line"
    if len(pl) > 1:
        return "incomplete", 0, f"{len(pl)} placed lines"
    failed = int(pl[-1][1])
    xf = re.search(r"^\s*xf_round ", txt, re.M) is not None
    lr = re.findall(r"^\s*lr_placed (\d+) lr_failed (\d+)", txt, re.M)
    if not xf and not lr:
        return "old", 0, ""
    bad = BADLINE.findall(txt)
    n = int(lr[0][0]) if lr else 0
    if failed or bad:
        return "incomplete", n, f"{failed} refused cells, {len(bad)} macro_fail / missing lines"
    vp = d / "verify_place.txt"
    m = re.search(r"SUMMARY moved (\d+)", _text(vp)) if vp.exists() else None
    if not xf or not m or int(m.group(1)):
        return "incomplete", n, "lr without xf" if not xf else f"verify_place {'moved ' + m.group(1) if m else 'missing'}"
    if not lr:
        return "xf", 0, ""
    if len(lr) > 1:
        return "incomplete", 0, f"{len(lr)} lr_placed lines"
    if int(lr[0][1]):
        return "incomplete", n, f"xr with {lr[0][1]} failed LUT-RAM macros"
    va = d / "verify_all.txt"
    m = re.search(r"SUMMARY checked (\d+) moved (\d+) unlisted (\d+) missing (\d+)", _text(va)) if va.exists() else None
    if not m:
        return "incomplete", n, "xr without verify_all.txt SUMMARY"
    if int(m.group(2)) or (int(m.group(3)) or int(m.group(4))) and not _escape_artefact(d, _text(va)):
        return "incomplete", n, f"xr verify_all moved {m.group(2)} unlisted {m.group(3)} missing {m.group(4)}"
    return "xr", n, ""


def _src_place(d):
    want = {}
    src = d.parent.parent.parent / "designs" / "exact" / d.name
    for f in ("place.txt", "macros.txt", "macros_lr.txt", "io_lr.txt"):
        p = src / f
        if not p.exists():
            continue
        for ln in _text(p).splitlines():
            mm = re.match(r"^\{(.*?)\}\s+(.*)$", ln.strip())
            if not mm:
                continue
            if f in ("place.txt", "io_lr.txt"):
                want[mm.group(1)] = mm.group(2).split()[0]
            else:
                rest = re.findall(r"\{(.*?)\}\s+(\S+)", mm.group(2))
                for sub, loc in rest:
                    want[f"{mm.group(1)}/{sub}"] = loc
    return want


def _escape_artefact(d, va):
    unl = [ln.split(None, 1)[1].rsplit(None, 2) for ln in va.splitlines() if ln.startswith("UNLISTED ")]
    mis = [ln.split(None, 1)[1].strip() for ln in va.splitlines() if ln.startswith("MISSING ")]
    m = re.search(r"unlisted (\d+) missing (\d+)", va)
    if not unl or len(unl) != len(mis) or int(m.group(1)) != len(unl) or int(m.group(2)) != len(mis):
        return False
    want = _src_place(d)
    if not want:
        return False
    for name, _ref, loc in unl:
        n1 = name.replace("\\\\", "\\")
        if n1 not in mis or n1 not in want:
            return False
        w = want[n1]
        if (loc if "/" in w else loc.split("/")[0]) != w:
            return False
        mis.remove(n1)
    return not mis


def tcl_key(d):
    f = Path(d) / "tcl_md5.txt"
    if not f.exists():
        return None
    key = set()
    for ln in _text(f).splitlines():
        p = ln.split()
        if len(p) >= 2 and not ln.startswith("#"):
            key.add(f"{p[1].lstrip('*')}:{p[0][:8]}")
    key = frozenset(key)
    key = TCL_EQUIV.get(key, key)
    if any(k.startswith("full_import.tcl:") for k in key):
        key = key | {f"desc:{fimp_desc(d)[0]}"}
    return key


def fimp_desc(d):
    d = Path(d)
    f = d / "fimp_desc.txt"
    if f.exists():
        lab = (_text(f).strip().splitlines() or [""])[0].strip()
        code = {v: k for k, v in DESC_LABEL.items()}.get(lab)
        return (code, lab) if code else ("?", f"description unknown ({lab})")
    v = d / "verdict.txt"
    if not v.exists():
        return "?", DESC_LABEL["?"]
    lines = _text(v).splitlines() + ["", ""]
    if (lines[0].startswith("FAITHFUL_PLACEMENT") or re.search(r"\bo6exit_tile_ignored\b", lines[1])
            or re.search(r"_fimp[fx]\d*$", d.name)):
        code = "X-free" if re.search(r"_fimpf\d*$", d.name) else "X-pins" if re.search(r"_fimpx\d*$", d.name) else "X"
        return code, DESC_LABEL[code]
    if re.search(r"\bo6exit_tile_nets\b", lines[1]):
        return "v2", DESC_LABEL["v2"]
    return "v1", DESC_LABEL["v1"]


def is_full(d):
    return (Path(d) / "fimp_desc.txt").exists() or (Path(d) / "verdict.txt").exists()


def tcl_pair_check(a, b):
    if is_full(a) and is_full(b) and fimp_desc(a)[0] != fimp_desc(b)[0]:
        return False, (f"different O6-exit descriptions (fimp-v1, fimp-v2 and the X forms are never compared with "
                       f"each other; re-import both sides in one description):\n"
                       f"  {a}: {fimp_desc(a)[1]}\n  {b}: {fimp_desc(b)[1]}")
    ka, kb = tcl_key(a), tcl_key(b)
    if ka == kb:
        return True, ""
    if None in (ka, kb) and os.environ.get("EXACT_TCL_UNRECORDED") == "1":
        return True, (f"NOTE EXACT_TCL_UNRECORDED=1: {a} ({tcl_label(ka)}) paired with {b} ({tcl_label(kb)})")
    return False, (f"different Tcl versions:\n  {a}: {tcl_label(ka)}\n  {b}: {tcl_label(kb)}\n"
                   f"(not in TCL_EQUIV; an unrecorded side: flow/tcl_fingerprint.py --write, or EXACT_TCL_UNRECORDED=1)")


def tcl_label(k):
    if k is None:
        return "unrecorded"
    files = frozenset(x for x in k if not x.startswith("desc:"))
    desc = [DESC_LABEL.get(x[5:], x[5:]) for x in k if x.startswith("desc:")]
    return (" + ".join(sorted(files)) + (f" ({TCL_CLASSES[files]})" if files in TCL_CLASSES else "")
            + "".join(f" [{x}]" for x in desc))


def compatible(a, b):
    if "incomplete" in (a[0], b[0]):
        return False
    if a[0] == b[0]:
        return True
    if {a[0], b[0]} == {"xf", "xr"}:
        return (a if a[0] == "xr" else b)[1] == 0
    return False


def label(m):
    if m[0] is None:
        return f"- ({m[2]})"
    s = m[0] + (f" ({m[1]} LUT-RAM cells placed by the import)" if m[0] == "xr" and m[1] else "")
    return s + (f": {m[2]}" if m[2] else "")


def _stop(msg):
    sys.stderr.write(f"\nERROR exact_mode: {msg}\nRe-import in one mode (flow/exact_lr.py --run NAME -> xr_NAME, "
                     f"flow/exact_xf.sh --run NAME -> xf_NAME) and read those names; never mix modes.\n")
    sys.exit(3)


def seen(d):
    d = Path(d)
    m = mode(d)
    if m[0] in (None, "full"):
        return None
    if m[0] == "incomplete":
        _stop(f"this table reads an import that is not a complete result:\n  {d}: {label(m)}")
    for o, om in _seen.items():
        if not compatible(m, om):
            _stop(f"this table pairs exact imports of different modes:\n  {o}: {label(om)}\n  {d}: {label(m)}")
    k = tcl_key(d)
    for o, ok in _seen_tcl.items():
        if k != ok and not (os.environ.get("EXACT_TCL_UNRECORDED") == "1" and None in (k, ok)):
            _stop(f"this table pairs imports that sourced different Tcl versions:\n  {o}: {tcl_label(ok)}\n"
                  f"  {d}: {tcl_label(k)}\n(an unrecorded side: flow/tcl_fingerprint.py, or EXACT_TCL_UNRECORDED=1)")
    _seen[str(d)] = m
    _seen_tcl[str(d)] = k
    return m[0]


def main():
    if sys.argv[1:2] == ["--tcl"]:
        for a in sys.argv[2:]:
            print(f"{a}\t{tcl_label(tcl_key(a))}")
        return
    if sys.argv[1:2] == ["--desc"]:
        for a in sys.argv[2:]:
            print(f"{a}\t{fimp_desc(a)[1]}")
        return
    for a in sys.argv[1:]:
        print(f"{a}\t{label(mode(a))}")


if __name__ == "__main__":
    main()
