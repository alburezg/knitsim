"""Physical layer: gauge, needle size and stitch pattern -> millimetres, yardage.

Sources (see docs/SOURCES.md):
- Stitch-pattern width/height/stretch factors: KnitDB swatch measurements (CMU Textiles Lab; Hofmann
  et al. 2019), derived by scripts/knitdb_factors.py into knitdb_factors.json.
- Yarn per stitch: Munden (1959), J. Textile Inst. Trans. 50(7): T448-T471. For plain-knit wool,
  courses/inch = Kc / l and wales/inch = Kw / l, l = stitch length; wet-relaxed Kc = 5.3, Kw = 4.1
  (dry relaxed 5.0, 3.8). Hand knits are blocked (wetted), so the wet-relaxed values are used.
- Needle scaling (loop size proportional to needle diameter) is our own simplifying assumption.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from importlib import resources

from .dsl.ast import Pattern
from .model import SectionResult, StitchGraph

MUNDEN_KC_WET = 5.3
MUNDEN_KW_WET = 4.1
TAIL_ALLOWANCE_M = 1.0             # cast-on tail + weaving in, rough


def load_factors() -> dict:
    data = json.loads(resources.files("knitsim").joinpath("knitdb_factors.json").read_text(encoding="utf-8"))
    return data["kinds"]


FACTORS = load_factors()
NEUTRAL = {"width": 1.0, "height": 1.0, "stretch_w": None, "stretch_h": None}


def factors_for(kind: str | None) -> dict:
    return FACTORS.get(kind or "", NEUTRAL)


# ---- stitch-kind classification -----------------------------------------------------------------
def _faces_rs(graph: StitchGraph, course) -> str:
    """k/p string of a course as seen from the right side, in RS left-to-right order."""
    s = "".join(graph.loops[i].face for i in course.loops)
    s = s.replace("-", "k").replace("s", "k")
    if not course.rs:                     # worked from the wrong side: the RS shows the other bump
        s = s.translate(str.maketrans("kp", "pk"))[::-1]
    return s


def _periodic(s: str, unit: str) -> bool:
    if not s:
        return False
    for r in range(len(unit)):
        rot = unit[r:] + unit[:r]
        if all(c == rot[i % len(rot)] for i, c in enumerate(s)):
            return True
    return False


def classify(graph: StitchGraph, sec: SectionResult) -> str:
    courses = [c for c in graph.section_courses(sec.name) if not c.picked_from]   # the stitch pattern, not the pick-up row
    if not courses:
        return "stockinette"
    rows = [_faces_rs(graph, c) for c in courses]
    uniform = [set(r) for r in rows]
    if all(u == {"k"} for u in uniform):
        return "stockinette"
    if all(u == {"p"} for u in uniform):
        return "reverse_stockinette"
    if all(len(u) == 1 for u in uniform):
        return "garter"
    if all(_periodic(r, "kp") for r in rows):
        same = all(rows[i] == rows[i + 1] for i in range(len(rows) - 1) if len(rows[i]) == len(rows[i + 1]))
        alt = all(rows[i] != rows[i + 1] for i in range(len(rows) - 1) if len(rows[i]) == len(rows[i + 1]))
        if same:
            return "rib1x1"
        if alt:
            return "seed"
        return "moss"
    if all(_periodic(r, "kkpp") for r in rows):
        return "rib2x2"
    return "texture"


def section_kind(graph: StitchGraph, sec: SectionResult) -> tuple[str, bool]:
    if sec.declared_kind:
        return sec.declared_kind, False
    return classify(graph, sec), True


# ---- geometry per section -----------------------------------------------------------------------
@dataclass
class Gauge:
    stitch_w: float               # mm, in the gauge's own stitch and needle
    row_h: float
    kind: str
    needle_mm: float | None


MUNDEN_KC_DRY, MUNDEN_KW_DRY = 5.0, 3.8      # dry-relaxed constants (Munden 1959, p. 18 and Table I)


def wash_factors(p: Pattern) -> tuple[float, float]:
    """(width, height) factors from an unblocked gauge to the washed fabric.

    Munden (1959, p. 18): for hydrophilic yarns (wool, cotton) the K values after wet relaxation are about
    15 % above the dry-relaxed ones, i.e. the washed fabric is denser; synthetics do not change. We apply
    his per-direction constants: stitches x Kw_dry/Kw_wet, rows x Kc_dry/Kc_wet."""
    if not p.gauge.unblocked:
        return 1.0, 1.0
    y = (p.yarn.name + " " + (p.yarn.weight or "")).lower() if p.yarn else ""
    if any(k in y for k in ("acrylic", "nylon", "polyester", "polyamide", "orlon")) and not any(
            k in y for k in ("wool", "cotton", "alpaca", "merino", "cashmere", "linen")):
        return 1.0, 1.0
    return MUNDEN_KW_DRY / MUNDEN_KW_WET, MUNDEN_KC_DRY / MUNDEN_KC_WET


def base_gauge(p: Pattern) -> Gauge:
    g = p.gauge
    needle = g.needle or (next(iter(p.needles)) if p.needles else None)
    fw, fh = wash_factors(p)
    return Gauge(g.per_mm / g.sts * fw, g.per_mm / g.rows * fh, g.kind or "stockinette",
                 p.needles.get(needle) if needle else None)


class Physics:
    """Row/stitch sizes per section. Also usable as the interpreter's RowEstimator."""

    def __init__(self, pattern: Pattern, overrides: dict | None = None):
        self.p = pattern
        self.g = base_gauge(pattern)
        self.overrides = overrides or {}

    def needle_scale(self, sec: SectionResult) -> float:
        if sec.needle_mm and self.g.needle_mm:
            return sec.needle_mm / self.g.needle_mm
        return 1.0

    def gauge_for(self, kind: str):
        """A gauge the pattern states for this stitch pattern (beats the KnitDB factors)."""
        for gg in getattr(self.p, "extra_gauges", []):
            if gg.kind == kind:
                return gg
        return None

    def sizes(self, graph: StitchGraph, sec: SectionResult) -> tuple[float, float, str, bool]:
        kind, classified = section_kind(graph, sec)
        own = self.gauge_for(kind)
        if own is not None:
            gmm = self.p.needles.get(own.needle) if own.needle else self.g.needle_mm
            ns = sec.needle_mm / gmm if (sec.needle_mm and gmm) else 1.0
            return own.per_mm / own.sts * ns, own.per_mm / own.rows * ns, kind, classified
        f, f0 = factors_for(kind), factors_for(self.g.kind)
        ns = self.needle_scale(sec)
        w = self.g.stitch_w * ns * f["width"] / f0["width"]
        h = self.g.row_h * ns * f["height"] / f0["height"]
        return w, h, kind, classified

    def __call__(self, graph: StitchGraph, sec: SectionResult) -> float:
        return self.sizes(graph, sec)[1]

    def loop_length(self, sec: SectionResult) -> float:
        """Yarn per stitch (mm) from Munden's relations applied to the base gauge, scaled by needle."""
        lw = MUNDEN_KW_WET * self.g.stitch_w
        lc = MUNDEN_KC_WET * self.g.row_h
        return 0.5 * (lw + lc) * self.needle_scale(sec)


@dataclass
class SectionDims:
    name: str
    kind: str
    classified: bool
    circular: bool
    needle_mm: float | None
    stitch_w: float
    row_h: float
    rows: int
    sts_min: int
    sts_max: int
    sts_start: int
    sts_end: int
    width_min: float              # circumference if circular, width if flat (mm, relaxed)
    width_max: float
    width_start: float
    width_end: float
    length: float
    stretch_w: float | None       # stretched/relaxed width ratio for this stitch kind
    loops: int
    yarn_m: float


@dataclass
class Dimensions:
    sections: list[SectionDims] = field(default_factory=list)
    total_length: float = 0.0
    max_width: float = 0.0
    yarn_m: float = 0.0
    yarn_g: float | None = None
    loop_length_mm: float = 0.0
    notes: list[str] = field(default_factory=list)


def dimensions(pattern: Pattern, graph: StitchGraph, phys: Physics | None = None) -> Dimensions:
    phys = phys or Physics(pattern)
    dims = Dimensions(loop_length_mm=phys.loop_length(SectionResult("", 0, 0, False, None, phys.g.needle_mm, None)))
    for sec in graph.sections:
        w, h, kind, classified = phys.sizes(graph, sec)
        sec.kind, sec.classified = kind, classified
        all_cs = graph.section_courses(sec.name, include_cast_on=True)
        if not all_cs:
            continue
        worked = [c for c in all_cs if not c.is_cast_on or c.picked_from]     # a pick-up row counts as worked
        counts = [len(c.loops) for c in all_cs]
        n_loops = sum(len(c.loops) for c in worked)
        ll = phys.loop_length(sec)
        yarn = n_loops * ll / 1000.0
        f = factors_for(kind)
        sd = SectionDims(sec.name, kind, classified, sec.circular, sec.needle_mm, w, h, len(worked),
                         min(counts), max(counts), counts[0], counts[-1],
                         min(counts) * w, max(counts) * w, counts[0] * w, counts[-1] * w,
                         len(worked) * h, f.get("stretch_w"), n_loops, yarn)
        dims.sections.append(sd)
    dims.total_length = sum(s.length for s in dims.sections)
    dims.max_width = max((s.width_max for s in dims.sections), default=0.0)
    dims.yarn_m = sum(s.yarn_m for s in dims.sections) + TAIL_ALLOWANCE_M
    if pattern.yarn and pattern.yarn.m_per_100g:
        dims.yarn_g = dims.yarn_m / pattern.yarn.m_per_100g * 100
    if pattern.gauge.unblocked:
        fw, fh = wash_factors(pattern)
        if (fw, fh) != (1.0, 1.0):
            dims.notes.append(f"Gauge was measured unblocked; sizes are predicted after washing "
                              f"(stitches x{fw:.2f}, rows x{fh:.2f}, Munden 1959).")
        else:
            dims.notes.append("Gauge was measured unblocked; the yarn looks synthetic, so no change on washing (Munden 1959).")
    if phys.g.kind not in FACTORS:
        dims.notes.append(f"Gauge was measured in '{phys.g.kind}', which has no KnitDB factor; "
                          f"it is treated like stockinette when scaling other stitch patterns.")
    return dims
