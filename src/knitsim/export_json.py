"""JSON export of a stitch graph with physical sizes: the contract with the 3D viewer/relaxer."""
from __future__ import annotations

import json
from dataclasses import asdict

from .model import StitchGraph
from .physical import Dimensions

SCHEMA_VERSION = 2


def graph_to_dict(graph: StitchGraph, dims: Dimensions, pattern_meta: dict | None = None) -> dict:
    kinds: dict[str, int] = {}
    colours: dict[str, int] = {"": 0}        # 0 = the main yarn; others in order of first use
    loops = []
    colour = []
    for lp in graph.loops:
        code = kinds.setdefault(lp.kind, len(kinds))
        loops.append([lp.id, lp.course, lp.index, code, ["k", "p", "s", "-"].index(lp.face), *lp.parents])
        colour.append(colours.setdefault(lp.colour or "", len(colours)))
    secdims = {s.name: s for s in dims.sections}
    sections = []
    for s in graph.sections:
        sd = secdims.get(s.name)
        sections.append({"name": s.name, "circular": s.circular, "first_course": s.first_course,
                         "last_course": s.last_course, "kind": s.kind, "needle_mm": s.needle_mm, "folded": s.folded,
                         "stitch_w": round(sd.stitch_w, 4) if sd else None,
                         "row_h": round(sd.row_h, 4) if sd else None})
    return {
        "schema": SCHEMA_VERSION,
        "pattern": graph.pattern_name, "size": graph.size, "units": "mm",
        "meta": pattern_meta or {},
        "kinds": {v: k for k, v in kinds.items()},
        "faces": ["k", "p", "s", "-"],
        "sections": sections,
        "courses": [{"i": c.index, "section": c.section, "label": c.label, "n": len(c.loops), "rs": c.rs,
                     "circular": c.circular, "markers": c.markers, "cast_on": c.is_cast_on,
                     "text": c.expanded} for c in graph.courses],
        "loops": loops,                      # [id, course, index, kind_code, face_code, *parent_ids]
        "colours": list(colours),            # colour keys from the pattern's 'colours:' line; "" = main yarn
        "colour": colour,                    # per loop (same order as "loops"): index into "colours"
        "closed_by": graph.closed_by,
        "dimensions": {"total_length": dims.total_length, "max_width": dims.max_width,
                       "yarn_m": dims.yarn_m, "yarn_g": dims.yarn_g, "loop_length_mm": dims.loop_length_mm,
                       "sections": [asdict(s) for s in dims.sections]},
    }


def to_json(graph: StitchGraph, dims: Dimensions, pattern_meta: dict | None = None) -> str:
    return json.dumps(graph_to_dict(graph, dims, pattern_meta), separators=(",", ":"))
