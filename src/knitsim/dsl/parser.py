"""Hand-written parser for the knitsim pattern language (see docs/format.md).

Line-oriented: each logical line is a header field, a section header or a statement. The op list
after a course's colon is tokenised and parsed by recursive descent.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

from .ast import (AssertSts, BindOff, BraceRepeat, CastOffRows, CastOn, Chart, ChartOp, Colour, Course,
                  CourseRange, EdgeRef, Gauge, Hold, InlineNote, Note, Pattern, PatternError, PickUp,
                  RepeatBlock, RepeatUntil, SameAs, Seam, Section, SimpleOp, SizeNum, StarRepeat, Take,
                  Target, Yarn)
from .ops import ALIASES, MODIFIERS, OPS

NUM = r"\d+(?:\.\d+)?"
SIZENUM = rf"{NUM}(?:\s*\(\s*{NUM}(?:\s*,\s*{NUM})*\s*\))?"
NAME = r"[A-Za-z_][A-Za-z0-9_]*"
UNIT_MM = {"mm": 1.0, "cm": 10.0, "in": 25.4, "inch": 25.4, "inches": 25.4, '"': 25.4}
COURSE = r"(?P<word>rows?|rounds?)"

_TOKEN_RE = re.compile(
    rf"(?P<ws>\s+)|(?P<num>{SIZENUM})|(?P<word>[A-Za-z][A-Za-z_]*(?:&[A-Za-z]+)?(?:\d+[A-Za-z][A-Za-z0-9_]*)?)"
    rf"|(?P<note>\([^()]*\))|(?P<punct>[,*{{}}:\-.;])"
)


def parse_sizenum(text: str, n_sizes: int, line: int) -> SizeNum:
    vals = tuple(float(v) for v in re.findall(NUM, text))
    if not vals:
        raise PatternError(line, f"expected a number, got {text!r}")
    if len(vals) not in (1, n_sizes):
        raise PatternError(line, f"{text!r} gives {len(vals)} values but the pattern has {n_sizes} sizes")
    return SizeNum(vals)


# ---- op lists ---------------------------------------------------------------------------------
class _Ops:
    def __init__(self, text: str, line: int, n_sizes: int, col0: int, colours=(), charts=()):
        self.line, self.n_sizes = line, n_sizes
        self.colours = set(colours)
        self.charts = dict(charts)
        self.toks: list[tuple[str, str, int]] = []
        pos = 0
        while pos < len(text):
            m = _TOKEN_RE.match(text, pos)
            if not m:
                raise PatternError(line, f"unexpected character {text[pos]!r}", col0 + pos + 1)
            kind = m.lastgroup
            if kind != "ws":
                val = m.group(kind)
                self.toks.append((kind, val if kind != "word" else val.lower(), col0 + pos + 1))
            pos = m.end()
        self.i = 0

    # helpers
    def peek(self, k=0):
        j = self.i + k
        return self.toks[j] if j < len(self.toks) else ("eof", "", 0)

    def take(self):
        t = self.peek()
        self.i += 1
        return t

    def err(self, msg, tok=None):
        tok = tok or self.peek()
        raise PatternError(self.line, msg, tok[2] or None)

    def is_word(self, *words, k=0):
        t = self.peek(k)
        return t[0] == "word" and t[1] in words

    def is_punct(self, p, k=0):
        t = self.peek(k)
        return t[0] == "punct" and t[1] == p

    def sizenum(self):
        t = self.take()
        if t[0] != "num":
            self.err(f"expected a number, got {t[1]!r}", t)
        return parse_sizenum(t[1], self.n_sizes, self.line)

    def skip_filler(self):
        while self.is_word("st", "sts", "stitch", "stitches", "the"):
            self.take()

    # grammar
    def parse(self):
        ops = self.op_list(end=None)
        # trailing period is tolerated ("k to end.")
        if self.is_punct("."):
            self.take()
        if self.peek()[0] != "eof":
            self.err(f"unexpected {self.peek()[1]!r}")
        return ops

    def op_list(self, end):
        items = []
        while True:
            items.append(self.item())
            while self.peek()[0] == "note":
                items.append(InlineNote(self.take()[1][1:-1].strip()))
            if self.is_punct(",") or self.is_punct(";"):
                self.take()
                while self.peek()[0] == "note":
                    items.append(InlineNote(self.take()[1][1:-1].strip()))
                if self.peek()[0] == "eof" or (end and self.is_punct(end)):
                    break
                continue
            break
        return items

    def item(self):
        t = self.peek()
        if self.is_punct("*"):
            self.take()
            inner = self.op_list(end="*")
            if not self.is_punct("*"):
                self.err("missing closing '*'")
            self.take()
            if self.is_word("to"):                    # "*k1, p1* to end" = repeat to a target
                return BraceRepeat(inner, self.target(), None, t[2])
            if not self.is_word("x"):
                self.err("expected 'xN' or 'to …' after the repeat (e.g. '*k1, p1* x4' or '*k1, p1* to end')")
            times, more = self.times_clause(required=True)
            return StarRepeat(inner, times, more, t[2])
        if self.is_punct("{"):
            self.take()
            inner = self.op_list(end="}")
            if not self.is_punct("}"):
                self.err("missing closing '}'")
            self.take()
            if self.is_word("to"):
                return BraceRepeat(inner, self.target(), None, t[2])
            if self.is_word("x"):
                times, more = self.times_clause(required=True)
                total = SizeNum(tuple(v + (1 if more else 0) for v in times.values))
                return BraceRepeat(inner, None, total, t[2])
            self.err("a {…} group needs 'to m', 'to end', 'to last N', 'to N before m' or 'xN'")
        if t[0] == "word":
            name = t[1]
            if name in self.colours and name not in OPS:        # a colour change: 'A, k3, B, k1'
                self.take()
                return SimpleOp(name, None, (), None, t[2])
            if name == "chart":                                  # 'chart NAME row N'
                self.take()
                ct = self.take()
                if ct[0] != "word" or ct[1] not in self.charts:
                    self.err(f"unknown chart {ct[1]!r}", ct)
                if self.is_word("row", "round", "rows", "rounds"):
                    self.take()
                rt = self.take()
                if rt[0] != "num":
                    self.err("expected the chart row number", rt)
                row = int(float(rt[1]))
                if row not in self.charts[ct[1]].rows:
                    self.err(f"chart {ct[1]!r} has no row {row}", rt)
                return ChartOp(ct[1], row, t[2])
            if name in ("cast", "bind") and self.is_word("off", k=1):
                self.take(); self.take()
                name = "castoff"
            elif name == "wrap" and self.is_word("and", k=1) and self.is_word("turn", k=2):
                self.take(); self.take(); self.take()
                name = "wt"
            elif name == "wrap":
                self.take()
                if self.peek()[0] == "num":              # 'wrap 1'
                    self.take()
                name = "wrap"
            else:
                name = ALIASES.get(name, name)
                if name not in OPS:
                    self.err(f"unknown stitch or operation {name!r}", t)
                self.take()
            count = self.sizenum() if self.peek()[0] == "num" else None
            if name in ("castoff",):
                self.skip_filler()
            mods = []
            while self.peek()[0] == "word" and self.peek()[1] in MODIFIERS:
                mods.append(self.take()[1])
            target = self.target() if self.is_word("to") else None
            if target and count:
                self.err(f"'{name} {count} to …': give either a count or a 'to' target, not both", t)
            return SimpleOp(name, count, tuple(mods), target, t[2])
        self.err(f"expected a stitch, '*' or '{{', got {t[1]!r}" if t[0] != "eof" else "expected a stitch")

    def times_clause(self, required):
        if not self.is_word("x"):
            if required:
                self.err("expected 'xN' after the repeat (e.g. '*k1, p1* x4')")
            return None, False
        self.take()
        times = self.sizenum()
        more = False
        if self.is_word("more"):
            self.take()
            more = True
        while self.is_word("time", "times"):
            self.take()
        return times, more

    def target(self):
        self.take()  # "to"
        if self.is_word("m", "marker"):
            self.take()
            return Target("m")
        if self.is_word("end"):
            self.take()
            return Target("end")
        if self.is_word("wrap", "wrapped", "the"):
            self.skip_filler()
            if not self.is_word("wrap", "wrapped"):
                self.err("expected 'wrap' after 'to'")
            self.take()
            self.skip_filler()
            return Target("wrap")
        if self.is_word("last"):
            self.take()
            n = self.sizenum()
            self.skip_filler()
            return Target("last", n)
        if self.peek()[0] == "num":
            n = self.sizenum()
            self.skip_filler()
            if not self.is_word("before"):
                self.err("expected 'before m'")
            self.take()
            self.skip_filler()
            if self.is_word("wrap", "wrapped"):
                self.take()
                self.skip_filler()
                return Target("before_wrap", n)
            if not self.is_word("m", "marker"):
                self.err("expected 'm' or 'wrap' after 'before'")
            self.take()
            return Target("before_m", n)
        self.err("expected 'm', 'end', 'last N', 'N before m' or 'N before wrap' after 'to'")


def parse_ops(text: str, line: int, n_sizes: int, col0: int = 0, colours=(), charts=()) -> list:
    return _Ops(text, line, n_sizes, col0, colours, charts).parse()


EDGE_RE = (r"(?:(?P<kind>left|right|cast\s*on|cast\s*off|bound\s*off|top|bottom)\s+(?:edge\s+)?of\s+(?P<sec>[A-Za-z_][A-Za-z0-9_.]*)"
           r"|held\s+(?P<held>[A-Za-z_][A-Za-z0-9_]*)"
           r"|(?P<sec2>[A-Za-z_][A-Za-z0-9_.]*)\s+(?P<kind2>left|right|cast\s*on|cast\s*off|bound\s*off|top|bottom)(?:\s+edge)?)")


def parse_edge(text: str, line: int, n_sizes: int = 1) -> EdgeRef:
    text = text.strip()
    part = None
    rev = re.search(r"\s+(?:reversed|in\s+reverse|backwards)$", text, re.IGNORECASE)
    if rev:
        text = text[:rev.start()].strip()
    pm = re.match(r"(?:(?P<neg>all\s+but|except)\s+)?(?P<which>first|last)\s+(?P<amt>half|[\d.() ,]+?)\s*"
                  r"(?P<unit>sts?|stitches|cm|mm|rows?)?\s+of\s+(?P<rest>.+)", text, re.IGNORECASE)
    if pm:
        which = pm.group("which").lower()
        if pm.group("neg"):
            which = "not_" + which
        amt = pm.group("amt").strip()
        unit = (pm.group("unit") or "sts").lower()
        if amt.lower() == "half":
            part = (which, 0.5, "frac")
        elif unit in ("cm", "mm"):
            sn = parse_sizenum(amt, n_sizes, line)
            if unit == "mm":
                sn = SizeNum(tuple(v / 10 for v in sn.values))
            part = (which, sn, "cm")
        else:
            part = (which, parse_sizenum(amt, n_sizes, line), "sts")
        text = pm.group("rest").strip()
    ref = _parse_edge_core(text, line)
    ref.part = part
    ref.reverse = bool(rev)
    return ref


def _parse_edge_core(text: str, line: int) -> EdgeRef:
    m = re.fullmatch(EDGE_RE, text.strip(), re.IGNORECASE)
    if not m and re.fullmatch(NAME, text.strip()):
        return EdgeRef("named", text.strip(), line)
    if not m:
        raise PatternError(line, f"expected an edge such as 'left edge of back.body', 'cast off edge of front' "
                                 f"or 'held neck', got {text.strip()!r}")
    if m.group("held"):
        return EdgeRef("held", m.group("held"), line)
    kind = (m.group("kind") or m.group("kind2")).lower().replace(" ", "")
    kind = {"caston": "cast_on", "castoff": "cast_off", "boundoff": "cast_off", "bottom": "cast_on"}.get(kind, kind)
    return EdgeRef(kind, m.group("sec") or m.group("sec2"), line)


def split_edges(text: str, line: int, n_sizes: int = 1) -> list[EdgeRef]:
    parts = re.split(r"\s*(?:,|\band\b|\bthen\b)\s*", text.strip(), flags=re.IGNORECASE)
    return [parse_edge(p, line, n_sizes) for p in parts if p]


# ---- lines ------------------------------------------------------------------------------------
_HEX_COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}(?![0-9a-zA-Z])")


def _strip_comment(s: str) -> str:
    out, q = [], False
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == '"':
            q = not q
        if ch == "#" and not q:
            m = _HEX_COLOUR.match(s, i)
            if m:                                   # a colour code such as #2a9d8f, not a comment
                out.append(m.group(0))
                i = m.end()
                continue
            break
        out.append(ch)
        i += 1
    return "".join(out).rstrip()


def _word(w: str) -> str:
    return "round" if w.lower().startswith("round") else "row"


def _f(rx: str, s: str):
    return re.fullmatch(rx, s.strip(), re.IGNORECASE)


def parse(text: str) -> Pattern:
    raw = text.splitlines()
    lines = [(i + 1, _strip_comment(l)) for i, l in enumerate(raw)]
    lines = [(n, l) for n, l in lines if l.strip()]

    name, sizes, gauge, yarn, needles = None, None, None, None, {}
    gauge_line = None
    extra_gauges: list[Gauge] = []
    ease_mm = None
    colours: dict[str, Colour] = {}
    charts: dict[str, Chart] = {}
    pieces: list[str] = []
    piece = ""
    sections: list[Section] = []
    cur: Section | None = None
    n_sizes = 1
    i = 0

    def ops_after_colon(s: str, ln: int, start: int) -> tuple[list, str]:
        body = s[start:]
        return parse_ops(body, ln, n_sizes, col0=start + (len(s) - len(s.lstrip())), colours=colours, charts=charts), body.strip()

    while i < len(lines):
        ln, s = lines[i]
        st = s.strip()
        i += 1
        low = st.lower()

        # ---- pieces and charts (anywhere) ------------------------------------------------------------
        if m := _f(rf"piece\s+({NAME})\s*:?(?:\s+same\s+as\s+({NAME}))?", st):
            piece = m.group(1)
            if piece in pieces:
                raise PatternError(ln, f"piece {piece!r} is defined twice")
            pieces.append(piece)
            if m.group(2):                       # 'piece sleeve_right same as sleeve_left': a copy of its sections
                src = [sec for sec in sections if sec.piece == m.group(2)]
                if not src:
                    raise PatternError(ln, f"piece {m.group(2)!r} has no sections to copy")
                for sec in src:
                    dup = copy.deepcopy(sec)
                    dup.piece = piece
                    sections.append(dup)
            cur = None
            continue
        if m := _f(rf"chart\s+({NAME})\s*:?", st):
            rows: dict[int, list[str]] = {}
            while i < len(lines):
                ln2, s2 = lines[i]
                rm = _f(r"(?:rows?|rounds?)?\s*(\d+)\s*[:|]\s*([A-Za-z_][A-Za-z0-9_ ]*)", s2)
                if not rm:
                    break
                cells_text = rm.group(2).strip()
                cells = cells_text.split() if " " in cells_text else list(cells_text)
                cells = [c.lower() for c in cells]
                bad = [c for c in cells if c not in colours]
                if bad:
                    raise PatternError(ln2, f"chart {m.group(1)!r}: unknown colour(s) {', '.join(sorted(set(bad)))}")
                rows[int(rm.group(1))] = cells
                i += 1
            if not rows:
                raise PatternError(ln, f"chart {m.group(1)!r} has no rows (write '1: A A B B' lines under it)")
            charts[m.group(1).lower()] = Chart(m.group(1).lower(), rows, ln)
            continue

        # ---- header fields -----------------------------------------------------------------------
        if cur is None and not low.startswith("section") and not low.startswith(("seam", "graft", "sew", "join")):
            if m := _f(r'pattern\s*:?\s*"(.*)"', st):
                name = m.group(1)
            elif m := _f(r"sizes\s*:\s*(.+)", st):
                sizes = [x.strip() for x in m.group(1).split(",") if x.strip()]
                if not all(re.fullmatch(NAME, x) for x in sizes):
                    raise PatternError(ln, "size names must be single words, e.g. 'sizes: youth, adult'")
                n_sizes = len(sizes)
            elif m := _f(rf"gauge\s*:\s*({NUM})\s*sts?\s*(?:x|by|and)\s*({NUM})\s*(rows?|rounds?)\s*=\s*({NUM})\s*(cm|mm|in|inch|inches|\")"
                         rf"(?:\s+in\s+({NAME}))?(?:\s+on\s+({NAME}))?(?:\s*,?\s*(unblocked|blocked))?", st):
                gg = Gauge(float(m.group(1)), float(m.group(2)),
                           float(m.group(4)) * UNIT_MM[m.group(5).lower()],
                           m.group(6), m.group(7), ln, m.group(8) == "unblocked")
                if gauge is None:
                    gauge, gauge_line = gg, ln
                elif not gg.kind:
                    raise PatternError(ln, "a second 'gauge:' line must say which stitch pattern it was measured in, "
                                           "e.g. 'gauge: 24 sts x 30 rounds = 10 cm in rib1x1 on rib'")
                else:
                    extra_gauges.append(gg)
            elif m := _f(rf"ease\s*:\s*(-?{NUM})(?:\s*to\s*(-?{NUM}))?\s*(cm|mm|in|inch|inches|\")", st):
                lo = float(m.group(1)); hi = float(m.group(2)) if m.group(2) else lo
                ease_mm = (lo + hi) / 2 * UNIT_MM[m.group(3).lower()]
            elif m := _f(rf'yarn\s*:\s*"([^"]*)"\s*(?:,\s*([A-Za-z][A-Za-z\- ]*?))?\s*(?:,\s*({NUM})\s*m\s*/\s*({NUM})\s*g)?', st):
                mper = float(m.group(3)) / float(m.group(4)) * 100 if m.group(3) else None
                yarn = Yarn(m.group(1), m.group(2), mper)
            elif m := _f(r"colou?rs\s*:\s*(.+)", st):
                for part in [x.strip() for x in m.group(1).split(",") if x.strip()]:
                    cm = _f(rf'({NAME})(?:\s+"([^"]*)")?(?:\s+(#[0-9a-fA-F]{{3,8}}|[A-Za-z]+))?', part)
                    if not cm:
                        raise PatternError(ln, f"colour should look like 'A \"Lagoon\" #2a9d8f' or 'MC red', got {part!r}")
                    key = cm.group(1).lower()
                    if key in OPS or key in ALIASES:
                        raise PatternError(ln, f"colour name {cm.group(1)!r} clashes with a stitch name")
                    colours[key] = Colour(key, cm.group(1), cm.group(2), cm.group(3))
            elif m := _f(r"needles\s*:\s*(.+)", st):
                for part in m.group(1).split(","):
                    nm = _f(rf"({NAME})\s+({NUM})\s*mm", part)
                    if not nm:
                        raise PatternError(ln, f"needle should look like 'main 4.5 mm', got {part.strip()!r}")
                    needles[nm.group(1)] = float(nm.group(2))
            else:
                raise PatternError(ln, f"unrecognised header line {st!r} (expected pattern/sizes/gauge/ease/yarn/needles/colours or a section)")
            continue

        # ---- section header ------------------------------------------------------------------------
        if m := _f(rf"section\s+({NAME})\s*:?\s*(.*)", st):
            circ, needle, kind, ws, folded, rs, colour = None, None, None, False, False, False, None
            opts = m.group(2).strip()
            for opt in [o.strip() for o in opts.split(",") if o.strip()]:
                if _f(r"in\s+the\s+round", opt):
                    circ = True
                elif _f(r"flat", opt):
                    circ = False
                elif om := _f(rf"needles?\s+({NAME})", opt):
                    needle = om.group(1)
                    if needles and needle not in needles:
                        raise PatternError(ln, f"needle {needle!r} is not declared in 'needles:'")
                elif om := _f(rf"stitch\s+({NAME})", opt):
                    kind = om.group(1).lower()
                elif _f(r"starting\s+ws", opt):
                    ws = True
                elif _f(r"starting\s+rs", opt):
                    rs = True
                elif om := _f(rf"(?:colou?r|with|in)\s+({NAME})", opt):
                    colour = om.group(1).lower()
                    if colour not in colours:
                        raise PatternError(ln, f"colour {om.group(1)!r} is not declared in 'colours:'")
                elif _f(r"folded(?:\s+in\s+half)?", opt):
                    folded = True
                else:
                    raise PatternError(ln, f"unknown section option {opt!r}")
            cur = Section(m.group(1), circ, needle, kind, ws, [], ln, folded, rs, colour, piece)
            sections.append(cur)
            continue
        if cur is None:
            # a seam line outside any section: collect it in a 'finishing' section
            cur = Section("finishing", None, None, None, False, [], ln, piece=piece)
            sections.append(cur)

        # ---- statements ----------------------------------------------------------------------------
        if m := _f(rf"cast\s+on\s+({SIZENUM})(?:\s*sts?)?(?:\s*,?\s*(closed))?", st):
            cur.stmts.append(CastOn(parse_sizenum(m.group(1), n_sizes, ln), ln, bool(m.group(2))))
        elif m := _f(rf"repeat\s+{COURSE}\s+(\d+)\s*-\s*(\d+)\s+x\s*({SIZENUM})\s*(more)?(?:\s*times?)?", st):
            cur.stmts.append(RepeatBlock(_word(m.group("word")), int(m.group(2)), int(m.group(3)),
                                         parse_sizenum(m.group(4), n_sizes, ln), bool(m.group(5)), ln))
        elif m := _f(rf"repeat\s+{COURSE}\s+(\d+)\s+x\s*({SIZENUM})\s*(more)?(?:\s*times?)?", st):
            # "repeat round 1 x14 more": a block of one labelled round
            n = int(m.group(2))
            cur.stmts.append(RepeatBlock(_word(m.group("word")), n, n,
                                         parse_sizenum(m.group(3), n_sizes, ln), bool(m.group(4)), ln))
        elif (m := _f(rf"repeat\s+{COURSE}\s*:(.*)", st)) or \
                (m := _f(rf"repeat\s+{COURSE}\s+(?P<first>\d+)\s*-\s*(?P<last>\d+)\s*:?(?:\s+(?P<until>until\s.*))?", st)):
            block = "first" in m.groupdict()
            if block:
                ops, body = [], ""
                if m.group("until"):
                    ln2, s2 = ln, m.group("until")
                else:
                    if i >= len(lines):
                        raise PatternError(ln, "'repeat rows N-M' must be followed by an 'until …' line (or say 'xK')")
                    ln2, s2 = lines[i]
                    i += 1
            else:
                colon = s.index(":")
                ops, body = ops_after_colon(s, ln, colon + 1)
                if i >= len(lines):
                    raise PatternError(ln, "'repeat round:' must be followed by an 'until …' line")
                ln2, s2 = lines[i]
                i += 1
            um = _f(rf"until\s+(?:(length)\s+({SIZENUM})\s*(cm|mm|in|inch|inches|\")(\s+total)?|(rows|rounds|sts)\s+({SIZENUM}))"
                    rf"(?:,?\s*ending\s+(?:with\s+)?(?:an?\s+)?(rs|ws)(?:\s+rows?)?)?", s2)
            if not um:
                raise PatternError(ln2, "expected 'until length X cm [total] [ending ws]', 'until rows N' or 'until sts N'")
            if um.group(1):
                v = parse_sizenum(um.group(2), n_sizes, ln2)
                v = SizeNum(tuple(x * UNIT_MM[um.group(3).lower()] for x in v.values))
                cond, total = "length", bool(um.group(4))
            else:
                v = parse_sizenum(um.group(6), n_sizes, ln2)
                cond, total = ("sts" if um.group(5) == "sts" else "rows"), False
            ending = um.group(7).lower() if um.group(7) else None
            cur.stmts.append(RepeatUntil(_word(m.group("word")), ops, cond, v, total, ln, body,
                                         block, int(m.group("first")) if block else 0,
                                         int(m.group("last")) if block else 0, ending))
        elif m := _f(rf"{COURSE}\s+(\d+)\s*:\s*same\s+as\s+(?:rows?|rounds?)\s+(\d+)\.?", st):
            cur.stmts.append(SameAs(_word(m.group("word")), int(m.group(2)), int(m.group(3)), ln))
        elif m := _f(rf"{COURSE}\s+(\d+)\s*(?:-|to)\s*(\d+)\s*:(.*)", st):
            colon = s.index(":")
            ops, body = ops_after_colon(s, ln, colon + 1)
            cur.stmts.append(CourseRange(_word(m.group("word")), int(m.group(2)), int(m.group(3)), ops, ln, body))
        elif m := _f(rf"{COURSE}(?:\s+(\d+))?\s*:(.*)", st):
            colon = s.index(":")
            ops, body = ops_after_colon(s, ln, colon + 1)
            lab = int(m.group(2)) if m.group(2) else None
            cur.stmts.append(Course(_word(m.group("word")), lab, ops, ln, body))
        elif m := _f(rf"(?:cast|bind)\s+off\s+({SIZENUM})\s*(?:sts?)?\s+at\s+(?:the\s+)?beg(?:inning)?\s+of\s+(?:the\s+)?next\s+({SIZENUM})\s*{COURSE}", st):
            cur.stmts.append(CastOffRows(_word(m.group("word")), parse_sizenum(m.group(1), n_sizes, ln),
                                         parse_sizenum(m.group(2), n_sizes, ln), ln))
        elif m := _f(rf"hold\s+(?:(first|last)\s+({SIZENUM})|(all|rem(?:aining)?))\s*(?:sts?|stitches)?\s+(?:as|on|to)\s+(?:holder\s+)?({NAME})", st):
            which = m.group(1) or "all"
            n = parse_sizenum(m.group(2), n_sizes, ln) if m.group(2) else None
            cur.stmts.append(Hold(which.lower(), n, m.group(4), ln))
        elif m := _f(rf"pick\s+up(?:\s+and\s+knit)?\s+({SIZENUM})\s*(?:sts?|stitches)?\s+(?:along|from|around)\s+(.+)", st):
            cur.stmts.append(PickUp(parse_sizenum(m.group(1), n_sizes, ln), split_edges(m.group(2), ln, n_sizes), ln))
        elif m := _f(r"(?:seam|graft|sew|join)\s+(.+?)\s+to\s+(.+)", st):
            cur.stmts.append(Seam(parse_edge(m.group(1), ln, n_sizes), parse_edge(m.group(2), ln, n_sizes), ln))
        elif m := _f(rf"take\s+({NAME})(?:\s*,?\s*starting\s+(rs|ws))?", st):
            rs = None if not m.group(2) else m.group(2).lower() == "rs"
            cur.stmts.append(Take(m.group(1), rs, ln))
        elif m := _f(rf"sts\s*:\s*({SIZENUM})", st):
            cur.stmts.append(AssertSts(parse_sizenum(m.group(1), n_sizes, ln), ln))
        elif m := _f(rf"(?:bind|cast)\s+off(?:\s*:\s*({NAME}))?(?:\s+as\s+({NAME}))?", st):
            cur.stmts.append(BindOff(m.group(1).lower() if m.group(1) else None, ln, m.group(2)))
        elif m := _f(r'note\s*:\s*"(.*)"', st):
            cur.stmts.append(Note(m.group(1), ln))
        elif low.startswith("until"):
            raise PatternError(ln, "'until' must directly follow a 'repeat round:' line")
        else:
            raise PatternError(ln, f"unrecognised statement {st!r}")

    if name is None:
        raise PatternError(1, "missing 'pattern \"name\"' line")
    if gauge is None:
        raise PatternError(1, "missing 'gauge:' line, e.g. 'gauge: 18 sts x 28 rows = 10 cm'")
    if not sections:
        raise PatternError(len(raw) or 1, "no sections")
    for gg in [gauge, *extra_gauges]:
        if gg.needle and needles and gg.needle not in needles:
            raise PatternError(gg.line, f"gauge needle {gg.needle!r} is not declared in 'needles:'")
    return Pattern(name, sizes or ["one"], gauge, yarn, needles, sections, raw, extra_gauges, ease_mm, colours,
                   charts, pieces)


def parse_file(path: str | Path) -> Pattern:
    return parse(Path(path).read_text(encoding="utf-8"))
