"""Stitch-graph model produced by the interpreter.

Shaped like Megan Hofmann's knit_graphs (loops as nodes, each pulled through parent loops, grouped in
courses) so the two could be bridged later, but self-contained.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Loop:
    id: int
    course: int                    # index into StitchGraph.courses
    index: int                     # position within the course, in knitting order
    kind: str                      # "co", "k", "p", "sl", "yo", "m1", "k2tog", "ssk", ...
    face: str                      # "k" | "p" | "s" | "-" : bump as worked, i.e. seen from the side facing the
                                   # knitter; on wrong-side rows the right side shows the opposite (see rs_face)
    parents: list[int]             # loop ids this loop is pulled through
    section: str
    src_line: int
    mods: tuple[str, ...] = ()     # ("tbl",), ("wrapped",) ...
    lean: str = ""
    colour: str = ""               # yarn colour key ("" = the main yarn)


def rs_face(face: str, rs: bool) -> str:
    """The bump a stitch shows on the right side of the fabric."""
    if rs or face not in ("k", "p"):
        return face
    return "p" if face == "k" else "k"


@dataclass
class Course:
    index: int
    section: str
    label: str
    rs: bool                       # worked with the right side facing
    circular: bool
    loops: list[int]               # loop ids in knitting order
    markers: list[int]             # marker positions after this course (count of loops before marker)
    src_line: int
    expanded: str                  # e.g. "ssk, k13, k2tog, sm, ..." for reports
    is_cast_on: bool = False
    bound_off: list[int] = field(default_factory=list)   # loop ids cast off in (or right after) this course
    turned: bool = False           # ended with 'turn' (a short row)
    partial: bool = False          # did not span the whole width (short row or started mid-way)
    picked_from: list[int] = field(default_factory=list)   # for a pick-up course: the edge loops it hangs on


@dataclass
class SectionResult:
    name: str
    first_course: int
    last_course: int
    circular: bool
    needle: str | None
    needle_mm: float | None
    declared_kind: str | None
    kind: str = ""                 # resolved stitch kind (declared or classified)
    classified: bool = False
    folded: bool = False
    piece: str = ""


@dataclass
class Diagnostic:
    severity: str                  # "error" | "warning" | "info"
    line: int | None
    message: str
    course: int | None = None

    def format(self, filename: str = "") -> str:
        loc = f"{filename}:{self.line}" if self.line else (filename or "-")
        return f"{loc}: {self.severity}: {self.message}"


@dataclass
class Assertion:
    line: int
    course: int
    expected: int
    actual: int


@dataclass
class SeamResult:
    a: list[int]                   # loop ids along one edge, in order
    b: list[int]                   # loop ids along the other edge, in order
    line: int
    label: str
    closes: str | None = None      # section name when the seam joins that section's own two side edges into a tube
    closure: bool = False          # the two halves of one round joined to each other (closed cast-on, grafted toe)


@dataclass
class StitchGraph:
    pattern_name: str
    size: str
    loops: list[Loop] = field(default_factory=list)
    courses: list[Course] = field(default_factory=list)
    sections: list[SectionResult] = field(default_factory=list)
    notes: list[tuple[int, str]] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    assertions: list[Assertion] = field(default_factory=list)
    length_resolutions: list[str] = field(default_factory=list)
    closed_by: str | None = None
    seams: list[SeamResult] = field(default_factory=list)
    pieces: list[str] = field(default_factory=list)
    named_edges: dict[str, list[int]] = field(default_factory=dict)   # 'bind off as NAME' edges

    def count_at(self, course: int) -> int:
        return len(self.courses[course].loops)

    def course_loops(self, course: int) -> list[Loop]:
        return [self.loops[i] for i in self.courses[course].loops]

    def section(self, name: str) -> SectionResult:
        return next(s for s in self.sections if s.name == name)

    def section_courses(self, name: str, include_cast_on: bool = False) -> list[Course]:
        s = self.section(name)
        cs = self.courses[s.first_course:s.last_course + 1] if s.last_course >= s.first_course else []
        # a picked-up course is a real row of new loops (it adds length and yarn); a plain cast-on does not
        return [c for c in cs if include_cast_on or not c.is_cast_on or c.picked_from]

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == "error"]
