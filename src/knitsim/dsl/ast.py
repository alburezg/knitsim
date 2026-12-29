"""Parsed form of a pattern file (no interpretation yet)."""
from __future__ import annotations

from dataclasses import dataclass, field


class PatternError(Exception):
    def __init__(self, line: int, msg: str, col: int | None = None):
        self.line, self.col, self.msg = line, col, msg
        where = f"line {line}" + (f", col {col}" if col else "")
        super().__init__(f"{where}: {msg}")


@dataclass(frozen=True)
class SizeNum:
    """A number that may differ per size: '68 (84)' -> (68, 84)."""
    values: tuple[float, ...]

    def get(self, i: int) -> float:
        return self.values[i] if len(self.values) > 1 else self.values[0]

    def iget(self, i: int) -> int:
        return int(round(self.get(i)))

    def __str__(self) -> str:
        f = lambda v: str(int(v)) if float(v).is_integer() else str(v)
        if len(self.values) == 1:
            return f(self.values[0])
        return f"{f(self.values[0])} (" + ", ".join(f(v) for v in self.values[1:]) + ")"


@dataclass
class Target:
    kind: str                    # "m" | "before_m" | "end" | "last" | "wrap" | "before_wrap"
    n: SizeNum | None = None


@dataclass
class SimpleOp:
    name: str
    count: SizeNum | None
    mods: tuple[str, ...]
    target: Target | None
    col: int = 0


@dataclass
class StarRepeat:
    ops: list
    times: SizeNum
    more: bool
    col: int = 0


@dataclass
class BraceRepeat:
    ops: list
    target: Target | None
    times: SizeNum | None
    col: int = 0


@dataclass
class InlineNote:
    text: str


@dataclass
class ChartOp:
    """'chart NAME row N': work the cells of a colour chart row (knit, in the cells' colours)."""
    name: str
    row: int
    col: int = 0


# ---- statements -------------------------------------------------------------------------------
@dataclass
class CastOn:
    n: SizeNum
    line: int
    closed: bool = False         # 'cast on 20 closed': a seamless closed start (Judy's magic / Turkish cast-on)


@dataclass
class Course:
    word: str                    # "row" | "round"
    label: int | None
    ops: list
    line: int
    text: str = ""               # original op text, for reports


@dataclass
class CourseRange:
    word: str
    first: int
    last: int
    ops: list
    line: int
    text: str = ""


@dataclass
class SameAs:
    word: str
    label: int
    ref: int
    line: int


@dataclass
class RepeatBlock:
    word: str
    first: int
    last: int
    times: SizeNum
    more: bool
    line: int


@dataclass
class RepeatUntil:
    word: str
    ops: list                    # the course to repeat (empty when a labelled block is repeated)
    cond: str                    # "length" | "rows" | "sts"
    value: SizeNum
    total: bool                  # length measured over the whole piece rather than this section
    line: int
    text: str = ""
    block: bool = False          # repeat the labelled block first-last instead of a single course
    first: int = 0
    last: int = 0
    ending: str | None = None    # "rs" | "ws": stop only after a row of that side


@dataclass
class CastOffRows:
    """'cast off N sts at beg of next K rows'."""
    word: str
    n: SizeNum
    rows: SizeNum
    line: int


@dataclass
class EdgeRef:
    """An edge of a knitted piece: 'left edge of back.body', 'cast off edge of front.neck', 'held neck'."""
    kind: str                    # "left" | "right" | "cast_on" | "cast_off" | "top" | "held" | "named"
    section: str | None          # section name, optionally 'piece.section'; the holder name for "held"
    line: int
    part: tuple | None = None    # (which, amount, unit): which "first"|"last"|"not_first"|"not_last";
                                 # amount a SizeNum, or 0.5 for "half"; unit "sts" | "cm" | "frac"
    reverse: bool = False        # "… reversed": run the edge the other way (a seam between edges knit in opposite directions)


@dataclass
class PickUp:
    """'pick up 20 sts along left edge of back.opening' (several edges may be listed)."""
    n: SizeNum
    edges: list[EdgeRef]
    line: int


@dataclass
class Seam:
    """'seam left edge of back to right edge of front' (also 'graft', 'sew', 'join')."""
    a: EdgeRef
    b: EdgeRef
    line: int


@dataclass
class Chart:
    """A colour chart: rows of colour keys, as seen from the right side, left to right."""
    name: str
    rows: dict[int, list[str]]
    line: int


@dataclass
class Hold:
    """Put live stitches on a holder: 'hold first 20 sts as left', 'hold all sts as neck'."""
    which: str                   # "first" | "last" | "all"
    n: SizeNum | None
    name: str
    line: int


@dataclass
class Take:
    """Bring held stitches back: 'take left' / 'take left starting ws'."""
    name: str
    rs: bool | None
    line: int


@dataclass
class AssertSts:
    n: SizeNum
    line: int


@dataclass
class BindOff:
    method: str | None
    line: int
    name: str | None = None      # 'bind off as left_shoulder': names the edge for seams


@dataclass
class Note:
    text: str
    line: int


@dataclass
class Section:
    name: str
    circular: bool | None
    needle: str | None
    stitch_kind: str | None
    start_ws: bool
    stmts: list
    line: int
    folded: bool = False         # e.g. a brim worn folded in half
    start_rs: bool = False       # re-synchronise: the first row of the section is a right-side row
    colour: str | None = None    # yarn colour (key into Pattern.colours) the section starts with
    piece: str = ""              # which piece of a multi-piece pattern this section belongs to


@dataclass
class Gauge:
    sts: float
    rows: float
    per_mm: float
    kind: str | None
    needle: str | None
    line: int
    unblocked: bool = False     # measured before washing: wool shrinks ~15 % in area when wet-relaxed (Munden)


@dataclass
class Colour:
    key: str                     # lower-case name used in the pattern text (a, b, mc, cc, ...)
    name: str                    # as written (A, MC, ...)
    yarn: str | None             # yarn/shade name, if given
    css: str | None              # CSS colour (#hex or a name), if given


@dataclass
class Yarn:
    name: str
    weight: str | None
    m_per_100g: float | None


@dataclass
class Pattern:
    name: str
    sizes: list[str]
    gauge: Gauge
    yarn: Yarn | None
    needles: dict[str, float]
    sections: list[Section]
    source_lines: list[str] = field(default_factory=list)
    extra_gauges: list[Gauge] = field(default_factory=list)   # gauges measured in other stitch patterns
    ease_mm: float | None = None   # intended ease (negative = smaller than the body), middle of the stated range
    colours: dict[str, Colour] = field(default_factory=dict)   # keyed by lower-case name
    charts: dict[str, Chart] = field(default_factory=dict)
    pieces: list[str] = field(default_factory=list)
