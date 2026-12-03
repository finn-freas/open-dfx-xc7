import re
import sys
from pathlib import Path



def lib_blocks(text):
    start = text.find("(external LIB")
    if start < 0:
        return []
    depth, i, blocks = 0, start, []
    cell_start = None
    while i < len(text):
        ch = text[i]
        if ch == '"':
            i = text.index('"', i + 1) + 1
            continue
        if ch == "(":
            depth += 1
            if depth == 2 and text.startswith("(cell ", i):
                cell_start = i
        elif ch == ")":
            if depth == 2 and cell_start is not None:
                blocks.append((cell_start, i + 1))
                cell_start = None
            depth -= 1
            if depth == 0:
                break
        i += 1
    return blocks


def cell_name(block):
    m = re.match(r"\(cell\s+(?:\(rename\s+)?(\S+)", block)
    return m.group(1) if m else None


def fix_text(text):
    design = text.find("(library DESIGN")
    if design < 0:
        return text, []
    defined = {m.group(1) for m in re.finditer(r"\n    \(cell\s+(?:\(rename\s+)?(\S+)", text[design:])}
    from_lib = {m.group(1) for m in re.finditer(r"\(cellRef\s+(\S+)\s+\(libraryRef LIB\)", text)}
    blocks = [(a, b, cell_name(text[a:b])) for a, b in lib_blocks(text)]
    lower = {}
    for _, _, name in blocks:
        if name is not None:
            lower.setdefault(name.lower(), set()).add(name)
    removed, out, pos = [], [], 0
    for a, b, name in blocks:
        if name is None or name not in defined or name in from_lib:
            continue
        if len(lower[name.lower()]) < 2:
            continue
        line_start = text.rfind("\n", 0, a) + 1
        line_end = text.find("\n", b)
        line_end = len(text) if line_end < 0 else line_end + 1
        out.append(text[pos:line_start])
        pos = line_end
        removed.append(name)
    out.append(text[pos:])
    return "".join(out), removed


def fix(path):
    path = Path(path)
    text, removed = fix_text(path.read_text())
    if removed:
        path.write_text(text)
    return removed


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(f"{p}: removed from LIB {fix(p) or 'nothing'}")
