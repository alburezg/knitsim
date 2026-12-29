"""Stitch chart as SVG: one row per course (bottom = cast on), one cell per stitch.

Chart conventions: right-side rows read right to left, so the first stitch worked is drawn at the
right; wrong-side rows are drawn as seen from the right side (k/p swapped). Rows are centred so
shaping shows as a narrowing outline.
"""
from __future__ import annotations

from html import escape

from ..model import StitchGraph

CELL = 12


def _symbol(kind: str, face: str, x: float, y: float) -> str:
    c = CELL
    cx, cy = x + c / 2, y + c / 2
    if kind == "co":
        return ""
    if kind in ("k2tog", "k3tog", "p2tog"):
        s = f'<line x1="{x + 2}" y1="{y + c - 2}" x2="{x + c - 2}" y2="{y + 2}" class="sym"/>'
        return s + (f'<circle cx="{cx - 2}" cy="{cy + 2}" r="1.2" class="dot"/>' if face == "p" else "")
    if kind in ("ssk", "sssk", "sk2p", "ssp"):
        s = f'<line x1="{x + 2}" y1="{y + 2}" x2="{x + c - 2}" y2="{y + c - 2}" class="sym"/>'
        return s + (f'<circle cx="{cx + 2}" cy="{cy + 2}" r="1.2" class="dot"/>' if face == "p" else "")
    if kind == "cdd":
        return f'<polyline points="{x + 2},{y + c - 2} {cx},{y + 2} {x + c - 2},{y + c - 2}" class="sym"/>'
    if kind == "yo":
        return f'<circle cx="{cx}" cy="{cy}" r="3.2" class="sym" fill="none"/>'
    if kind == "sl":
        return f'<polyline points="{x + 3},{y + 3} {cx},{y + c - 3} {x + c - 3},{y + 3}" class="sym"/>'
    if kind in ("m1", "m1l", "m1r", "m1p", "kfb", "pfb"):
        return f'<text x="{cx}" y="{cy + 3.5}" class="m">M</text>'
    if face == "p":
        return f'<circle cx="{cx}" cy="{cy}" r="1.8" class="dot"/>'
    return ""


def chart_svg(graph: StitchGraph, title: str | None = None) -> str:
    courses = graph.courses
    maxw = max((len(c.loops) for c in courses), default=1)
    left, right, top, bottom = 70, 200, 40, 20
    W = left + maxw * CELL + right
    H = top + len(courses) * CELL + bottom
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
             f'font-family="Segoe UI, Arial, sans-serif" font-size="9">',
             "<style>.cell{fill:#fff;stroke:#bbb;stroke-width:.5}.co{fill:#ddd;stroke:#bbb;stroke-width:.5}"
             ".sym{stroke:#222;stroke-width:1.3;fill:none}.dot{fill:#222}.m{text-anchor:middle;font-size:8px;"
             "font-weight:bold}.mk{stroke:#d33;stroke-width:1.4}.sec{stroke:#333;stroke-width:1.6}"
             ".lab{fill:#444}.cnt{fill:#888;text-anchor:end}.st{font-size:11px;font-weight:bold}</style>",
             f'<text x="{left}" y="18" class="st">{escape(title or f"{graph.pattern_name} — {graph.size}")}</text>']
    prev_sec = None
    for row, c in enumerate(courses):
        y = top + (len(courses) - 1 - row) * CELL
        n = len(c.loops)
        x0 = left + (maxw - n) * CELL / 2
        loops = [graph.loops[i] for i in c.loops]
        # cells in drawing order (left to right)
        order = list(reversed(loops)) if c.rs else loops
        for j, lp in enumerate(order):
            x = x0 + j * CELL
            face = lp.face
            if not c.rs and face in ("k", "p"):
                face = "p" if face == "k" else "k"
            parts.append(f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" class="{"co" if lp.kind == "co" else "cell"}"/>')
            parts.append(_symbol(lp.kind, face, x, y))
        for m in c.markers:                         # m = loops before the marker, in knitting order
            xm = x0 + (n - m) * CELL if c.rs else x0 + m * CELL
            parts.append(f'<line x1="{xm}" y1="{y}" x2="{xm}" y2="{y + CELL}" class="mk"/>')
        parts.append(f'<text x="{left - 6}" y="{y + 9}" class="cnt">{n}</text>')
        parts.append(f'<text x="{left + maxw * CELL + 8}" y="{y + 9}" class="lab">{row}  {escape(c.section)} {escape(c.label)}</text>')
        if c.section != prev_sec:
            yb = y + CELL
            parts.append(f'<line x1="{left - 40}" y1="{yb}" x2="{left + maxw * CELL + 4}" y2="{yb}" class="sec"/>')
            parts.append(f'<text x="4" y="{yb - 2}" class="st">{escape(c.section)}</text>')
            prev_sec = c.section
    parts.append(f'<text x="{left - 6}" y="{top - 6}" class="cnt">sts</text>')
    parts.append("</svg>")
    return "\n".join(p for p in parts if p)
