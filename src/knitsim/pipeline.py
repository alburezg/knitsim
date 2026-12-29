"""The whole pipeline for one pattern in one call: parse -> check every size -> sizes -> 3D -> viewer.

Used by the command line (`render`) and by the local web app (`serve`), so both produce the same files.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .checker import SizeResult, check_size
from .dsl.ast import Pattern
from .geometry import build_shape
from .model import Diagnostic
from .physical import Dimensions, Physics, dimensions
from .render.viewer_html import light_payload, size_payload, viewer_html


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


@dataclass
class SizeOutput:
    size: str
    result: SizeResult
    dims: Dimensions
    errors: list[Diagnostic]
    payload: dict | None = None        # viewer data (None when the size has errors or 3D was skipped)


@dataclass
class RenderOutput:
    pattern: Pattern
    sizes: list[SizeOutput] = field(default_factory=list)
    viewer: str | None = None          # the self-contained 3D viewer page (all rendered sizes)

    @property
    def any_errors(self) -> bool:
        return any(s.errors for s in self.sizes)


def head_circumference(pattern: Pattern, dims: Dimensions, override_mm: float | None = None) -> float:
    """Head size for the 'worn' pose: the given value, else the largest circumference minus the
    pattern's ease (or / 0.85 if it gives none)."""
    if override_mm:
        return override_mm
    if pattern.ease_mm is not None:
        return dims.max_width - pattern.ease_mm
    return dims.max_width / 0.85


def render_pattern(pattern: Pattern, sizes: list[str] | None = None, iters: int = 1500,
                   three_d: bool = True, heads_mm: dict[str, float] | None = None, public: bool = False,
                   shapes: str = "one") -> RenderOutput:
    """`shapes`: "one" builds the 3D shape for the middle size only and gives the other sizes their
    measurements (the sizes differ too little to see; this keeps the viewer small); "all" builds every size."""
    out = RenderOutput(pattern)
    payloads = []
    for size in sizes or pattern.sizes:
        res = check_size(pattern, size)
        dims = dimensions(pattern, res.graph, Physics(pattern))
        errs = [d for d in res.diagnostics if d.severity == "error"]
        out.sizes.append(SizeOutput(size, res, dims, errs))
    good = [so for so in out.sizes if not so.errors]
    ref = good[len(good) // 2].size if (shapes == "one" and good) else None
    ref_index = None
    for so in out.sizes:
        if three_d and not so.errors:
            if ref is None or so.size == ref:
                head = head_circumference(pattern, so.dims, (heads_mm or {}).get(so.size))
                shape = build_shape(so.result.graph, so.dims, head_circ_mm=head, iters=iters)
                so.payload = size_payload(so.result.graph, so.dims, shape, so.errors, pattern.colours)
                if so.size == ref:
                    ref_index = len(payloads)
            else:
                so.payload = light_payload(so.result.graph, so.dims, so.errors)
            payloads.append(so.payload)
    for p in payloads:
        if "shape_of" in p:
            p["shape_of"] = ref_index
    if payloads:
        out.viewer = viewer_html(pattern, payloads, slug(pattern.name), public=public)
    return out
