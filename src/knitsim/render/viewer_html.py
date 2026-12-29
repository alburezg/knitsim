"""Self-contained interactive 3D viewer (one HTML file, opens offline in any browser).

three.js (r170, MIT, vendored in knitsim/viewer/vendor) is embedded through an import map with
data: URLs, and the shapes of every size are embedded as base64 typed arrays.
"""
from __future__ import annotations

import base64
import html
import json
from importlib import resources

import numpy as np

from ..geometry import Shape
from ..model import StitchGraph, rs_face
from ..physical import Dimensions

FACES = ["k", "p", "s", "-"]


def _b64(a: np.ndarray, dtype) -> str:
    return base64.b64encode(np.ascontiguousarray(a, dtype=dtype).tobytes()).decode("ascii")


def _vendor(name: str) -> bytes:
    return (resources.files("knitsim") / "viewer" / "vendor" / name).read_bytes()


def _data_url(js: bytes) -> str:
    return "data:text/javascript;base64," + base64.b64encode(js).decode("ascii")


def size_payload(graph: StitchGraph, dims: Dimensions, shape: Shape, errors: list, pattern_colours=None) -> dict:
    """Arrays for one size: positions, triangles and per-loop attributes."""
    N = len(graph.loops)
    kinds: dict[str, int] = {}
    kind = np.zeros(N, np.uint8)
    face = np.zeros(N, np.uint8)
    course = np.zeros(N, np.uint16)
    sec = np.zeros(N, np.uint8)
    par = np.full(N, -1, np.int32)
    prev = np.full(N, -1, np.int32)
    nxt = np.full(N, -1, np.int32)
    sec_index = {s.name: i for i, s in enumerate(graph.sections)}
    colour = np.zeros(N, np.uint8)
    ckeys = list(pattern_colours or {})
    for lp in graph.loops:
        if lp.colour and lp.colour in ckeys:
            colour[lp.id] = ckeys.index(lp.colour) + 1
        kind[lp.id] = kinds.setdefault(lp.kind, len(kinds))
        face[lp.id] = FACES.index(rs_face(lp.face, graph.courses[lp.course].rs))   # as seen on the RS
        course[lp.id] = lp.course
        sec[lp.id] = sec_index.get(lp.section, 0)
        if lp.parents:
            par[lp.id] = lp.parents[0]
    for c in graph.courses:
        ids = c.loops
        for j, lid in enumerate(ids):
            if j > 0:
                prev[lid] = ids[j - 1]
            elif c.circular and len(ids) > 2:
                prev[lid] = ids[-1]
            if j < len(ids) - 1:
                nxt[lid] = ids[j + 1]
            elif c.circular and len(ids) > 2:
                nxt[lid] = ids[0]
    secd = {s.name: s for s in dims.sections}
    gsec = {x.name: x for x in graph.sections}
    n_start = {}                                   # stitches at the start of each section (for "cast on N" advice)
    for c in graph.courses:
        n_start.setdefault(c.section, len(c.loops))
    w = float(np.median([s.stitch_w for s in dims.sections])) if dims.sections else 5.0
    h = float(np.median([s.row_h for s in dims.sections])) if dims.sections else 3.5
    return {
        "size": graph.size,
        "kinds_local": {v: k for k, v in kinds.items()},
        # no "free" pose when it would be the same picture as "lying flat" (a garment in pieces)
        "relaxed": None if shape.relaxed is shape.flat else _b64(shape.relaxed, np.float32),
        "worn": _b64(shape.worn, np.float32) if shape.worn is not None else None,
        "flat": _b64(shape.flat, np.float32) if shape.flat is not None else None,
        "tris": _b64(shape.triangles.reshape(-1), np.uint32),
        "face": _b64(face, np.uint8), "kind": _b64(kind, np.uint8), "course": _b64(course, np.uint16),
        "sec": _b64(sec, np.uint8), "par": _b64(par, np.int32),
        "prev": _b64(prev, np.int32), "next": _b64(nxt, np.int32),
        "flip": _b64(shape.flipped if shape.flipped is not None else np.zeros(N, bool), np.uint8),
        "colour": _b64(colour, np.uint8),
        "stitch_w": w, "row_h": h,
        # per-section rest sizes (graph.sections order), for the stretch map
        "sec_w": [secd[sn].stitch_w if sn in secd else w for sn in (x.name for x in graph.sections)],
        "sec_h": [secd[sn].row_h if sn in secd else h for sn in (x.name for x in graph.sections)],
        "head": shape.head, "stats": shape.stats,
        "courses": [{"section": c.section, "label": c.label, "n": len(c.loops), "line": c.src_line}
                    for c in graph.courses],
        "errors": [{"line": d.line, "message": d.message} for d in errors],
        "dims": {
            "total_length": dims.total_length, "yarn_m": dims.yarn_m, "yarn_g": dims.yarn_g,
            "sections": [{"name": s.name, "kind": s.kind, "width_start": s.width_start,
                          "width_end": s.width_end, "length": s.length, "rows": s.rows,
                          "stretch_w": s.stretch_w, "circular": gsec[s.name].circular if s.name in gsec else True,
                          "piece": gsec[s.name].piece if s.name in gsec else "",
                          "n_start": n_start.get(s.name, 0)} for s in dims.sections],
        },
        "_secnames": [s.name for s in graph.sections],
        "_secd": list(secd),
    }


def light_payload(graph: StitchGraph, dims: Dimensions, errors: list) -> dict:
    """A size without a 3D shape of its own: measurements only; the viewer shows the shape of `shape_of`."""
    gsec = {x.name: x for x in graph.sections}
    n_start: dict[str, int] = {}
    for c in graph.courses:
        n_start.setdefault(c.section, len(c.loops))
    return {
        "size": graph.size, "shape_of": None, "n_loops": len(graph.loops),
        "head": None, "stats": None, "courses": [],
        "errors": [{"line": d.line, "message": d.message} for d in errors],
        "dims": {
            "total_length": dims.total_length, "yarn_m": dims.yarn_m, "yarn_g": dims.yarn_g,
            "sections": [{"name": s.name, "kind": s.kind, "width_start": s.width_start,
                          "width_end": s.width_end, "length": s.length, "rows": s.rows,
                          "stretch_w": s.stretch_w, "circular": gsec[s.name].circular if s.name in gsec else True,
                          "piece": gsec[s.name].piece if s.name in gsec else "",
                          "n_start": n_start.get(s.name, 0)} for s in dims.sections],
        },
    }


def viewer_html(pattern, payloads: list[dict], slug: str, footer: str = "", public: bool = False) -> str:
    """`public`: leave the pattern text out (for a viewer put on the web); hover then shows only line numbers."""
    # one kind legend for all sizes; remap each size's local codes
    kinds: list[str] = []
    for p in payloads:
        if "kinds_local" not in p:
            continue
        loc = p.pop("kinds_local")
        remap = np.zeros(max(len(loc), 1), np.uint8)
        for code, name in loc.items():
            if name not in kinds:
                kinds.append(name)
            remap[code] = kinds.index(name)
        k = np.frombuffer(base64.b64decode(p["kind"]), np.uint8)
        p["kind"] = _b64(remap[k], np.uint8)
        p.pop("_secnames"); p.pop("_secd")
    g = pattern.gauge
    sub = []
    if g:
        sub.append(f"gauge {g.sts:g} sts × {g.rows:g} rows / {g.per_mm / 10:g} cm")
    if pattern.yarn:
        sub.append(pattern.yarn.name + (f" ({pattern.yarn.weight})" if pattern.yarn.weight else ""))
    if pattern.needles:
        sub.append(", ".join(f"{k} {v:g} mm" for k, v in pattern.needles.items()))
    needle_mm = None
    if pattern.needles:
        needle_mm = pattern.needles.get(g.needle) if (g and g.needle) else None
        needle_mm = needle_mm or next(iter(pattern.needles.values()))
    data = {
        "pattern": pattern.name, "slug": slug, "subtitle": " · ".join(sub),
        "gauge": {"sts": g.sts, "rows": g.rows, "per_mm": g.per_mm, "needle_mm": needle_mm} if g else None,
        "palette": [{"name": c.name, "yarn": c.yarn, "css": c.css} for c in pattern.colours.values()],
        "pieces": list(pattern.pieces),
        "kinds": kinds, "sizes": payloads,
        "source": None if public else list(pattern.source_lines),
        "footer": footer or ("Shape from a spring model of the stitch graph (knitsim). Sizes come from the "
                             "gauge, needle size and stitch-pattern factors from KnitDB; the head is a "
                             "cylinder-and-dome proxy. Hover over the piece to see which pattern line made a stitch; click to highlight all "
                             "stitches from that line. The stretch view shows where the fabric is pulled."
                             + (" This public copy does not contain the pattern text: the pattern is the designer's." if public else "")),
    }
    importmap = {"imports": {
        "three": _data_url(_vendor("three.module.min.js")),
        "three/addons/OrbitControls.js": _data_url(_vendor("OrbitControls.js")),
    }}
    tpl = (resources.files("knitsim") / "viewer" / "template.html").read_text(encoding="utf-8")
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    return (tpl.replace("__TITLE__", html.escape(f"{pattern.name} — 3D preview"))
               .replace("__IMPORTMAP__", json.dumps(importmap))
               .replace("__DATA__", payload))
