"""Pattern-style schematic: the piece laid flat, section by section, with measurements in cm.

A piece worked in the round is drawn flattened (width = circumference / 2). Widths are relaxed; for
stretchy stitch patterns the label also gives the estimated stretched width.
"""
from __future__ import annotations

from html import escape

from ..physical import Dimensions

PX_PER_CM = 6


def schematic_svg(dims: Dimensions, title: str = "") -> str:
    secs = [s for s in dims.sections if s.rows > 0]
    if not secs:
        return '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'
    flat = lambda s, w: (w / 2 if s.circular else w) / 10 * PX_PER_CM   # mm -> px, flattened tube
    maxw = max(max(flat(s, s.width_start), flat(s, s.width_end)) for s in secs)
    total_h = sum(s.length for s in secs) / 10 * PX_PER_CM
    left, top = 150, 40
    W, H = int(left + maxw + 380), int(top + total_h + 60)
    cx = left + maxw / 2
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'font-family="Segoe UI, Arial, sans-serif" font-size="12">',
           "<style>.p{fill:#e9eef7;stroke:#335;stroke-width:1.5}.d{stroke:#888;stroke-width:1;"
           "stroke-dasharray:3 3}.t{fill:#223}.s{fill:#666;font-size:11px}</style>",
           f'<text x="10" y="20" font-weight="bold">{escape(title)}</text>']
    y = top + total_h
    for s in secs:
        h = s.length / 10 * PX_PER_CM
        wb, wt = flat(s, s.width_start), flat(s, s.width_end)
        pts = f"{cx - wb / 2},{y} {cx + wb / 2},{y} {cx + wt / 2},{y - h} {cx - wt / 2},{y - h}"
        out.append(f'<polygon points="{pts}" class="p"/>')
        out.append(f'<text x="10" y="{y - h / 2 + 4}" class="t">{escape(s.name)}</text>')
        out.append(f'<text x="10" y="{y - h / 2 + 18}" class="s">{s.length / 10:.1f} cm, {s.rows} {"rnds" if s.circular else "rows"}</text>')
        circ = "circumference" if s.circular else "width"
        if abs(s.width_start - s.width_end) < 1:
            lab = f"{circ} {s.width_start / 10:.1f} cm ({s.sts_start} sts)"
        else:
            lab = f"{circ} {s.width_start / 10:.1f} → {s.width_end / 10:.1f} cm ({s.sts_start} → {s.sts_end} sts)"
        if s.stretch_w and s.kind.startswith("rib"):
            lab += f"; stretches to ~{s.width_start * s.stretch_w / 10:.0f} cm"
        out.append(f'<text x="{left + maxw + 16}" y="{y - h / 2 + 4}" class="s">{escape(lab)}</text>')
        out.append(f'<line x1="{left - 6}" y1="{y}" x2="{left + maxw + 6}" y2="{y}" class="d"/>')
        y -= h
    out.append(f'<text x="{left}" y="{top + total_h + 30}" class="t">total length {dims.total_length / 10:.1f} cm (relaxed, before shaping into 3D)</text>')
    out.append("</svg>")
    return "\n".join(out)
