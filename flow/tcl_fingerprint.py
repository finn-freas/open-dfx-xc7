"""Which build_rte.tcl / full_import.tcl / mux_group.tcl a Vivado run sourced, from its log: Vivado echoes a sourced
script line by line with a "# " prefix (a script sourced from it: "## "). The echo of every git version of the three
files (all branches; stripped, comment and blank lines dropped) is matched against the log's echo.

  python3 flow/tcl_fingerprint.py LOG...            LOG -> md5[:8] of the matching version(s), or NOMATCH
  python3 flow/tcl_fingerprint.py -f LISTFILE       the same for the logs listed in LISTFILE
  python3 flow/tcl_fingerprint.py --write RESULT_DIR LOG
                                                    an inferred RESULT_DIR/tcl_md5.txt (flow/exact_mode.py reads it) for a
                                                    result made before the per-run Tcl directories (flow/tcl_stage.sh);
                                                    refused when LOG does not name RESULT_DIR, or when more than one
                                                    version of a file matches and they are not TCL_EQUIV
"""
import hashlib
import subprocess
import sys
from pathlib import Path

REPO = str(Path(__file__).resolve().parent.parent)
FILES = ("vivado/build_rte.tcl", "vivado/full_import.tcl", "vivado/mux_group.tcl")


def norm(lines):
    out = []
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        out.append(s)
    return out


def versions():
    vs = {}
    for f in FILES:
        revs = subprocess.run(["git", "-C", REPO, "log", "--all", "--format=%H", "--", f], capture_output=True,
                              text=True).stdout.split()
        for r in revs:
            for rr in (r, r + "^"):
                p = subprocess.run(["git", "-C", REPO, "show", f"{rr}:{f}"], capture_output=True)
                if p.returncode:
                    continue
                md5 = hashlib.md5(p.stdout).hexdigest()
                if md5[:8] not in vs:
                    vs[md5[:8]] = (f, md5, norm(p.stdout.decode(errors="replace").splitlines()))
    return vs


def log_echo(path, pre="# "):
    out = []
    for line in open(path, errors="replace"):
        if line.startswith(pre) or line == pre.rstrip() + "\n":
            out.append(line[len(pre):].rstrip("\n"))
    return norm(out)


def matches(vs, lg):
    e = log_echo(lg) + ["<<nested>>"] + log_echo(lg, "## ")

    def has(n):
        for i in [k for k, x in enumerate(e) if n and x == n[0]]:
            if e[i:i + len(n)] == n:
                return True
        return False
    return [m for m, (_f, _md5, n) in vs.items() if has(n)]


def main():
    args = sys.argv[1:]
    vs = versions()
    if args and args[0] == "--write":
        out, lg = Path(args[1]), args[2]
        if out.name not in Path(lg).read_text(errors="replace"):
            sys.exit(f"tcl_fingerprint: {lg} does not name the result {out.name}; nothing written")
        hits = matches(vs, lg)
        if not hits:
            sys.exit(f"tcl_fingerprint: no known Tcl version in {lg}")
        byfile = {}
        for m in hits:
            byfile.setdefault(Path(vs[m][0]).name, []).append(m)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import exact_mode
        combos = [[]]
        for fn, ms in byfile.items():
            combos = [c + [(fn, m)] for c in combos for m in ms]
        keys = set()
        for c in combos:
            k = frozenset(f"{fn}:{m}" for fn, m in c)
            keys.add(exact_mode.TCL_EQUIV.get(k, k))
        if len(keys) > 1:
            amb = {fn: ms for fn, ms in byfile.items() if len(ms) > 1}
            sys.exit(f"tcl_fingerprint: {lg} matches more than one version of {amb} (they differ only in comment or "
                     f"blank lines and are not TCL_EQUIV); nothing written")
        with open(out / "tcl_md5.txt", "w") as f:
            f.write(f"# inferred from the script echo in {Path(lg).name} by flow/tcl_fingerprint.py\n")
            for fn, m in combos[0]:
                f.write(f"{vs[m][1]}  {fn}\n")
        print(out / "tcl_md5.txt", " ".join(m for _fn, m in combos[0]))
        return
    if args and args[0] == "-f":
        args = [line.split()[-1] for line in open(args[1]) if line.strip()]
    for lg in args:
        hits = matches(vs, lg)
        if hits:
            print(lg, "->", " ".join(f"{m}({Path(vs[m][0]).name})" for m in sorted(hits, key=lambda m: vs[m][0])))
        else:
            print(lg, "-> NOMATCH")


if __name__ == "__main__":
    main()
