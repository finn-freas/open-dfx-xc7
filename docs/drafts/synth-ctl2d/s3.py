"""syn3 helpers: recipes registered on top of flow/synth_gap.py, cache redirected into build/syn3/synth.

Hook (scratchpad marker, so that the script and the cache key say so):
  s3.unmap <file>   before map_ffs: `dffunmap -srst-only` / `-ce-only` on the flip-flops whose Q wires the file names
                    (lines "srst NAME" / "ce NAME"): the sync set/reset or enable goes back into the D cone that abc9 maps
"""
import re
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "flow"))
import synth_gap as sg
sd = sg.sd
st = sd.st
st.CONFIG["out"] = ROOT / "build" / "syn3" / "synth"
st.CONFIG["lutlib_dir"] = ROOT / "build" / "syn3" / "lutlib"
SEL = ROOT / "build" / "syn3" / "sel"

_script = st.script


def _q(name):
    return "w:" + name.replace(" ", "\\ ")


def unmap_cmds(path):
    kinds = {"srst": [], "ce": []}
    cmds = []
    for ln in Path(path).read_text().splitlines():
        p = ln.split(None, 1)
        if len(p) == 2 and p[0] in kinds:
            kinds[p[0]].append(p[1].strip())
        elif p and p[0] == "init":
            name, bits = p[1].rsplit(None, 1)
            cmds.append(f"setattr -set init {len(bits)}'b{bits} {_q(name)}")
    ffs = "t:$_SDFF* t:$_SDFFE* t:$_SDFFCE* t:$_DFFE* t:$_DFFSRE* t:$_ALDFFE* %u %u %u %u %u"
    for k, names in kinds.items():
        if not names:
            continue
        sel = " ".join(_q(n) for n in names) + " %u" * (len(names) - 1)
        cmds.append(f"select -set s3_{k} {sel} %ci1 {ffs} %i")
        cmds.append(f"dffunmap -{k}-only @s3_{k}")
    return "; ".join(cmds)


def _script_s3(top, o, period_ps, clkbuf_pass=None):
    s = _script(top, o, period_ps, clkbuf_pass)
    m = re.search(r"scratchpad -set s3\.unmap (\S+); ", s)
    if m:
        path = m.group(1)
        sx = f"synth_xilinx -flatten -abc9 -arch xc7 -top {top}"
        mm = re.search(re.escape(sx) + r" -run (\w*):map_luts", s)
        assert mm, "s3.unmap needs the split map_luts form"
        s = (s[:mm.start()] + f"{sx} -run {mm.group(1)}:map_ffs; {unmap_cmds(path)}; {sx} -run map_ffs:map_luts"
             + s[mm.end():])
        s = s.replace(m.group(0), f"scratchpad -set s3.unmap {path}; scratchpad -set s3.unmap_sha {st.sha(Path(path).read_text())}; ")
    return s


st.script = _script_s3


def register(name, base, selfile):
    """A recipe = `base` + the s3.unmap hook on selfile."""
    o = dict(sd.RECIPES[base])
    sc = o.get("scratch")
    sc = [sc] if isinstance(sc, str) else list(sc or [])
    o["scratch"] = sc + [f"s3.unmap {selfile}"]
    sd.RECIPES[name] = o
    return name


class _AbsPath(type(Path())):
    """A source path whose .name is the absolute path: st.synth then reads the RTL by absolute names (naming b)."""
    @property
    def name(self):
        return str(self)


_rtl_files = sd.qor_bench.rtl_files
_sd_synth = sd.synth


def _synth_b(design, recipe, dry):
    """Naming b (a second synthesis draw, as round 2's product naming b): recipes R@b read the RTL by absolute paths."""
    sc = sd.RECIPES.get(recipe, {}).get("scratch")
    sc = [sc] if isinstance(sc, str) else list(sc or [])
    if "s3.naming b" not in sc:
        return _sd_synth(design, recipe, dry)
    sd.qor_bench.rtl_files = lambda src: [_AbsPath(p.resolve()) for p in _rtl_files(src)]
    st.qor_bench.rtl_files = sd.qor_bench.rtl_files
    try:
        return _sd_synth(design, recipe, dry)
    finally:
        sd.qor_bench.rtl_files = _rtl_files
        st.qor_bench.rtl_files = _rtl_files


sd.synth = _synth_b
for _r in list(sd.RECIPES):
    _o = dict(sd.RECIPES[_r])
    _s = _o.get("scratch")
    _o["scratch"] = ([_s] if isinstance(_s, str) else list(_s or [])) + ["s3.naming b"]
    sd.RECIPES[_r + "@b"] = _o


def recipe_for(base, design, tag):
    """Recipe name / selection file: BASE+DESIGN_TAG (file build/syn3/sel/BASE+DESIGN_TAG.txt)."""
    name = f"{base}+{design}_{tag}"
    return name, SEL / f"{name}.txt"


for _f in sorted(SEL.glob("*+*.txt")) if SEL.exists() else []:
    _b = _f.stem.split("+", 1)[0]
    if _b in sd.RECIPES:
        register(_f.stem, _b, _f)
