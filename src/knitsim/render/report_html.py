"""One self-contained HTML report per size: diagnostics, dimensions, schematic, chart, expanded text."""
from __future__ import annotations

from html import escape

from ..dsl.ast import Pattern
from ..model import Diagnostic, StitchGraph
from ..physical import Dimensions
from .chart_svg import chart_svg
from .schematic_svg import schematic_svg

CSS = """
body{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#222;max-width:1400px}
h1{margin-bottom:0}h2{margin-top:32px;border-bottom:1px solid #ccc}
table{border-collapse:collapse;font-size:14px}td,th{border:1px solid #ddd;padding:4px 8px;text-align:left}
th{background:#f3f3f3}.error{color:#b00;font-weight:bold}.warning{color:#b60}.info{color:#557}
.src{font-family:Consolas,monospace;color:#555}.muted{color:#777;font-size:13px}
.exp td{font-family:Consolas,monospace;font-size:12.5px}.scroll{overflow-x:auto}
"""


def _rows_text(graph: StitchGraph) -> list[tuple[str, str, int, str]]:
    """Expanded courses, consecutive identical courses collapsed."""
    out = []
    i = 0
    cs = graph.courses
    while i < len(cs):
        j = i
        while j + 1 < len(cs) and cs[j + 1].expanded == cs[i].expanded and cs[j + 1].section == cs[i].section \
                and len(cs[j + 1].loops) == len(cs[i].loops) and not cs[i].is_cast_on:
            j += 1
        lab = cs[i].label if i == j else f"{cs[i].label} … {cs[j].label}  ({j - i + 1} courses)"
        out.append((cs[i].section, lab, len(cs[i].loops), cs[i].expanded))
        i = j + 1
    return out


def report_html(pattern: Pattern, graph: StitchGraph, dims: Dimensions, diags: list[Diagnostic],
                filename: str = "") -> str:
    g = pattern.gauge
    needles = ", ".join(f"{k} {v:g} mm" for k, v in pattern.needles.items()) or "—"
    yarn = pattern.yarn
    yarn_s = (f"{escape(yarn.name)}" + (f", {escape(yarn.weight)}" if yarn.weight else "")
              + (f", {yarn.m_per_100g:.0f} m / 100 g" if yarn.m_per_100g else "")) if yarn else "—"
    h = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{escape(pattern.name)} — {escape(graph.size)}</title>"
         f"<style>{CSS}</style></head><body>",
         f"<h1>{escape(pattern.name)}</h1><p class='muted'>size <b>{escape(graph.size)}</b> · "
         f"gauge {g.sts:g} sts × {g.rows:g} rows = {g.per_mm / 10:g} cm"
         f"{' in ' + escape(g.kind) if g.kind else ''}{' on ' + escape(g.needle) if g.needle else ''} · "
         f"needles {escape(needles)} · yarn {yarn_s}</p>"]

    errs = [d for d in diags if d.severity == "error"]
    h.append(f"<h2>Checks</h2><p>{'<span class=error>' + str(len(errs)) + ' error(s)</span>' if errs else '✔ no errors: every row works exactly the stitches available, and every stitch count stated in the pattern matches.'}</p>")
    h.append("<table><tr><th>severity</th><th>line</th><th>message</th><th>pattern text</th></tr>")
    for d in diags:
        src = pattern.source_lines[d.line - 1].strip() if d.line and d.line <= len(pattern.source_lines) else ""
        h.append(f"<tr><td class='{d.severity}'>{d.severity}</td><td>{d.line or ''}</td><td>{escape(d.message)}</td>"
                 f"<td class='src'>{escape(src)}</td></tr>")
    h.append("</table>")
    if graph.assertions:
        h.append("<p class='muted'>Stitch counts stated in the pattern: " + "; ".join(
            f"line {a.line}: {a.expected} {'✔' if a.expected == a.actual else '✘ got ' + str(a.actual)}"
            for a in graph.assertions) + "</p>")

    h.append("<h2>Measurements (estimated)</h2><table><tr><th>section</th><th>stitch pattern</th><th>needle</th>"
             "<th>stitch × row (mm)</th><th>rows</th><th>stitches</th><th>width / circumference (cm, relaxed)</th>"
             "<th>length (cm)</th><th>yarn (m)</th></tr>")
    for s in dims.sections:
        wid = (f"{s.width_start / 10:.1f}" if abs(s.width_start - s.width_end) < 1
               else f"{s.width_start / 10:.1f} → {s.width_end / 10:.1f}")
        if s.stretch_w and s.kind.startswith("rib"):
            wid += f" <span class=muted>(stretches to ~{s.width_start * s.stretch_w / 10:.0f})</span>"
        sts = f"{s.sts_start}" if s.sts_start == s.sts_end else f"{s.sts_start} → {s.sts_end}"
        h.append(f"<tr><td>{escape(s.name)}</td><td>{escape(s.kind)}{' (recognised)' if s.classified else ''}</td>"
                 f"<td>{s.needle_mm or ''}</td><td>{s.stitch_w:.2f} × {s.row_h:.2f}</td><td>{s.rows}</td><td>{sts}</td>"
                 f"<td>{wid}</td><td>{s.length / 10:.1f}</td><td>{s.yarn_m:.0f}</td></tr>")
    grams = f" ≈ {dims.yarn_g:.0f} g" if dims.yarn_g else ""
    h.append(f"<tr><th colspan=7>total</th><th>{dims.total_length / 10:.1f}</th><th>{dims.yarn_m:.0f}{grams}</th></tr></table>")
    h.append(f"<p class='muted'>Yarn per stitch ≈ {dims.loop_length_mm:.1f} mm at the gauge needle, from Munden (1959) "
             "wet-relaxed constants. Stitch-pattern size factors from KnitDB (CMU Textiles Lab). "
             "Lengths are knitted lengths before the piece takes its 3D shape. Estimates, not guarantees.</p>")
    for n in dims.notes:
        h.append(f"<p class='muted'>{escape(n)}</p>")
    for ln, t in graph.notes:
        h.append(f"<p class='muted'>Note (line {ln}): {escape(t)}</p>")

    h.append("<h2>Schematic</h2><div class=scroll>" + schematic_svg(dims, f"{pattern.name} — {graph.size}") + "</div>")
    h.append("<h2>Chart</h2><p class='muted'>Read from the bottom; right-side rows right to left. "
             "Blank = knit, dot = purl, / = k2tog, \\ = ssk, red line = marker.</p>"
             "<div class=scroll>" + chart_svg(graph) + "</div>")
    h.append("<h2>Expanded instructions</h2><table class=exp><tr><th>section</th><th>course</th><th>sts</th><th>stitches</th></tr>")
    for sec, lab, n, txt in _rows_text(graph):
        h.append(f"<tr><td>{escape(sec)}</td><td>{escape(lab)}</td><td>{n}</td><td>{escape(txt)}</td></tr>")
    h.append("</table>")
    h.append(f"<p class='muted'>Generated by knitsim from {escape(filename)}.</p></body></html>")
    return "\n".join(h)
