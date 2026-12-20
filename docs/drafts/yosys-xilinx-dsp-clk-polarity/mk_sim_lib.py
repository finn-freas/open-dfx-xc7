import sys


def main():
    src, out = sys.argv[1], sys.argv[2]
    lines = open(src).read().split("\n")
    start = next(i for i, l in enumerate(lines) if l.startswith("module DSP48E1 ("))
    end = next(i for i in range(start, len(lines)) if lines[i].startswith("endmodule"))
    body = lines[start:end]
    n_param = n_fatal = n_always = 0
    new = []
    for l in body:
        if "IS_CLK_INVERTED != 1'b0" in l and "$fatal" in l:
            n_fatal += 1
            continue
        if "always @(posedge CLK)" in l:
            l = l.replace("always @(posedge CLK)", "always @(posedge CLK_i)")
            n_always += 1
        new.append(l)
        if l.strip().startswith("parameter [0:0] IS_CLK_INVERTED"):
            new.append("    reg CLK_i = IS_CLK_INVERTED;")
            new.append("    always @(CLK) CLK_i = CLK ^ IS_CLK_INVERTED;")
            n_param += 1
    assert n_param == 1 and n_fatal == 1 and n_always >= 10, (n_param, n_fatal, n_always)
    open(out, "w").write("\n".join(lines[:start] + new + lines[end:]))
    print(f"{out}: DSP48E1 clocked by CLK ^ IS_CLK_INVERTED ({n_always} always blocks)")


if __name__ == "__main__":
    main()
