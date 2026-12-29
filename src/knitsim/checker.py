"""Collect diagnostics for a pattern: parse, interpret every size, add post-hoc checks."""
from __future__ import annotations

from dataclasses import dataclass

from .dsl.ast import Pattern
from .interpreter import interpret
from .model import Diagnostic, StitchGraph
from .physical import Physics, dimensions


@dataclass
class SizeResult:
    size: str
    graph: StitchGraph
    diagnostics: list[Diagnostic]


def post_checks(graph: StitchGraph) -> list[Diagnostic]:
    out: list[Diagnostic] = []
    # a live stitch is worked into exactly once (a kfb's two loops share one parent, in one course)
    used_in: dict[int, int] = {}
    for c in graph.courses:
        for i in c.loops:
            for p in graph.loops[i].parents:
                if p in used_in and used_in[p] != c.index:
                    out.append(Diagnostic("error", c.src_line,
                                          f"{c.section} {c.label}: internal consistency (stitch {p} worked twice)", c.index))
                used_in[p] = c.index
    # every stitch is either worked, cast off, or still live at the end
    cast_off = {p for c in graph.courses for p in c.bound_off}
    unfinished = [lp.id for lp in graph.loops if lp.id not in used_in and lp.id not in cast_off]
    if unfinished and graph.closed_by:
        out.append(Diagnostic("warning", None, f"{len(unfinished)} stitches were never worked or cast off "
                              "(left on holders or dropped)"))
    for s in graph.sections:
        cs = graph.section_courses(s.name)
        if len(cs) >= 2:
            before = len(graph.courses[s.first_course].markers)
            after = len(cs[-1].markers)
            if after < before and not any("rm" in c.expanded for c in cs):
                out.append(Diagnostic("warning", cs[-1].src_line,
                                      f"section {s.name!r}: markers dropped without 'rm'"))
    # many decreases side by side in one course leave holes or puckers (Narayanan et al. 2019 p. 11)
    for c in graph.courses:
        n_prev = len(graph.courses[c.index - 1].loops) if c.index else 0
        if n_prev < 24:
            continue
        run, best = 0, 0
        for lid in c.loops:
            if len(graph.loops[lid].parents) >= 2:
                run += 1; best = max(best, run)
            else:
                run = 0
        if best >= 4:
            out.append(Diagnostic("warning", c.src_line,
                                  f"{c.label}: {best} decreases worked side by side; a real fabric puckers "
                                  f"there (consider spreading them along the round)", c.index))
    return out


def check_size(pattern: Pattern, size: str) -> SizeResult:
    phys = Physics(pattern)
    g = interpret(pattern, size, phys)
    dims = dimensions(pattern, g, phys)
    diags = list(g.diagnostics) + post_checks(g)
    for s in g.sections:
        if s.classified:
            diags.append(Diagnostic("info", None, f"section {s.name!r}: stitch pattern recognised as {s.kind!r}"))
        own = phys.gauge_for(s.kind)
        if own is not None and s.kind != phys.g.kind:
            diags.append(Diagnostic("info", own.line, f"section {s.name!r}: sizes from the {s.kind} gauge on line "
                                    f"{own.line} (not from the KnitDB stitch-pattern factors)"))
    diags.append(Diagnostic("info", None, f"{len(g.loops)} stitches in {len(g.courses)} courses; "
                            f"estimated yarn {dims.yarn_m:.0f} m"))
    return SizeResult(size, g, diags)


def check(pattern: Pattern, sizes: list[str] | None = None) -> list[SizeResult]:
    return [check_size(pattern, s) for s in (sizes or pattern.sizes)]
