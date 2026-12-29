"""Write a pattern out again with a new size column for the knitter's own measures.

The new size is derived from one of the pattern's sizes: every whole-number size-dependent value is
multiplied by a scale (the ratio of the wanted cast-on to the pattern's) and rounded, lengths given in
cm or mm are kept, and the ``gauge:`` line is replaced by the knitter's gauge. The result is then checked
and the problems (a decrease round that no longer adds up, a panel that is not a multiple of its chart)
are written at the top of the file as comments, because scaling counts can only be a starting point.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from .dsl.parser import NUM, parse
from .dsl.ast import PatternError

_SIZENUM = re.compile(rf"(?<![\d.])({NUM})\s*\(\s*({NUM}(?:\s*,\s*{NUM})*)\s*\)")
_PLAIN = re.compile(rf"^(\s*(?:cast\s+on|sts\s*:)\s*)({NUM})(?!\s*\()", re.I)
_LENGTH_UNITS = ("cm", "mm", "in", "inch", "inches", '"')


@dataclass
class ResizeResult:
    source: str
    size: str
    scale: float
    diagnostics: list[dict]


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def _split_comment(line: str) -> tuple[str, str]:
    """Code and trailing comment of a line (a # inside quotes is kept in the code)."""
    q = False
    for i, ch in enumerate(line):
        if ch == '"':
            q = not q
        elif ch == "#" and not q:
            return line[:i], line[i:]
    return line, ""


def resize(source: str, base_size: str, scale: float, gauge: tuple[float, float] | None = None,
           name: str = "custom", note: str = "") -> ResizeResult:
    pattern = parse(source)
    if base_size not in pattern.sizes:
        raise PatternError(0, f"unknown size {base_size!r}; the pattern has {', '.join(pattern.sizes)}")
    if name in pattern.sizes or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise PatternError(0, f"the new size needs a single new word as its name, not {name!r}")
    k = pattern.sizes.index(base_size)
    has_sizes_line = any(re.match(r"\s*sizes\s*:", l) for l in source.splitlines())
    out: list[str] = []
    changed = 0

    def scaled(v: float, rest: str) -> str:
        """The new value for one size-dependent number; `rest` is the text after it."""
        if not float(v).is_integer() or re.match(rf"\s*(?:{'|'.join(re.escape(u) for u in _LENGTH_UNITS)})\b", rest):
            return _fmt(v)                      # a length: keep it
        return str(max(1, round(v * scale)))

    for raw in source.splitlines():
        code, comment = _split_comment(raw)
        st = code.strip()
        if re.match(r"\s*sizes\s*:", code):
            code = code.rstrip() + f", {name}"
        elif gauge and re.match(r"\s*gauge\s*:", code) and "gauge:" not in "".join(out).lower():
            m = re.match(rf"(\s*gauge\s*:\s*)({NUM})(\s*sts?\s*(?:x|by|and)\s*)({NUM})(\s*(?:rows?|rounds?)\s*=\s*)({NUM})\s*(cm|mm|in|inch|inches|\")(.*)", code, re.I)
            if m:
                unit = {"cm": 10.0, "mm": 1.0}.get(m.group(7).lower(), 25.4)
                per_mm = float(m.group(6)) * unit / 100           # the gauge's unit, in units of 10 cm
                code = (m.group(1) + _fmt(round(gauge[0] * per_mm, 1)) + m.group(3) + _fmt(round(gauge[1] * per_mm, 1))
                        + m.group(5) + m.group(6) + " " + m.group(7) + m.group(8))
        elif st and not st.startswith(("pattern", "note:")):
            def repl(m: re.Match) -> str:
                nonlocal changed
                vals = [float(x) for x in re.findall(NUM, m.group(0))]
                v = vals[k] if len(vals) == len(pattern.sizes) else vals[0]
                changed += 1
                return f"{m.group(1)} ({m.group(2)}, {scaled(v, code[m.end():])})"
            new = _SIZENUM.sub(repl, code)
            if new == code and (pm := _PLAIN.match(code)):
                v = float(pm.group(2))
                new = f"{pm.group(1)}{pm.group(2)} ({', '.join([pm.group(2)] * (len(pattern.sizes) - 1) + [scaled(v, code[pm.end():])])})"
                changed += 1
            code = new
        out.append(code + comment)

    if not has_sizes_line:
        # a single-size pattern: give the old size its default name and add the new one
        for i, l in enumerate(out):
            if re.match(r"\s*pattern\b", l):
                out.insert(i + 1, f"sizes: {pattern.sizes[0]}, {name}")
                break

    body = "\n".join(out) + "\n"
    diags: list[dict] = []
    try:
        from .checker import check_size
        for d in check_size(parse(body), name).diagnostics:
            if d.severity in ("error", "warning"):
                diags.append({"severity": d.severity, "line": d.line, "message": d.message})
    except PatternError as e:
        diags.append({"severity": "error", "line": e.line, "message": e.msg})

    head = [f"# Resized by knitsim on {date.today().isoformat()}: size \"{name}\" is \"{base_size}\" with every stitch and row count",
            f"# multiplied by {scale:.3f} and rounded ({changed} numbers changed); lengths in cm are kept."]
    if gauge:
        head.append(f"# The gauge line now gives the knitter's gauge: {_fmt(gauge[0])} sts x {_fmt(gauge[1])} rows per 10 cm.")
    if note:
        head.append("# " + note)
    head.append("# Scaling counts is only a start: decreases, panels, charts and repeats must still work out.")
    # the comment lines above the pattern shift line numbers by len(head): report the lines as they will be in this file
    if diags:
        shown = diags[:30]
        head.append(f"# knitsim check of size {name} found {len(diags)} problem(s)"
                    + (f", the first {len(shown)} listed" if len(shown) < len(diags) else "") + ", line numbers as in this file:")
        off = len(head) + len(shown)
        for d in diags:
            ln = d["line"] + off if d["line"] else 0
            if d in shown:
                head.append(f"#   {d['severity']}" + (f" line {ln}" if ln else "") + f": {d['message']}")
            d["line"] = ln
    else:
        head.append(f"# knitsim check of size {name}: stitch counts all add up.")
    return ResizeResult("\n".join(head) + "\n" + body, name, scale, diags)
