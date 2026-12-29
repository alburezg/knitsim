"""Turn a parsed Pattern into a StitchGraph for one size.

The live stitches are kept in one list in right-side working order (the order a right-side row or a
round works them). A course starts at a position in that list and runs in a direction: right-side
rows and rounds forward, wrong-side rows backward. A full row runs to the edge; `turn` stops it early
(short rows), and the next row starts where the turn happened. Markers sit between live stitches;
knitters slip them as they reach them, so they are carried over implicitly (`sm` only checks).
Stitches can be cast off inside a row, put on a holder and taken back later, which is how shoulders,
necklines and the two halves of an opening are worked.
"""
from __future__ import annotations

from typing import Callable

from .dsl.ast import (AssertSts, BindOff, BraceRepeat, CastOffRows, CastOn, ChartOp, Course as CourseStmt,
                      CourseRange, EdgeRef, Hold, InlineNote, Note, Pattern, PickUp, RepeatBlock, RepeatUntil,
                      SameAs, Seam, SimpleOp, StarRepeat, Take, Target)
from .dsl.ops import OPS
from .model import Assertion, Course, Diagnostic, Loop, SeamResult, SectionResult, StitchGraph, rs_face

# (graph, section) -> row height in mm for that section given the courses worked so far
RowEstimator = Callable[[StitchGraph, SectionResult], float]

MAX_COURSES = 10_000


class _Abort(Exception):
    """Stop executing the current course after an error (the course is then padded)."""


class _Turn(Exception):
    """Stop executing the current course at a `turn` (short row): nothing is padded."""


class Interpreter:
    def __init__(self, pattern: Pattern, size: str, row_estimator: RowEstimator):
        if size not in pattern.sizes:
            raise ValueError(f"unknown size {size!r}; pattern sizes are {', '.join(pattern.sizes)}")
        self.p = pattern
        self.si = pattern.sizes.index(size)
        self.est = row_estimator
        self.g = StitchGraph(pattern.name, size)
        self.live: list[int] = []          # live stitches in right-side working order
        self.markers: list[int] = []       # marker positions in self.live (0 < p < len, or == len when flat)
        self.pos = 0                       # where the next course starts (index into self.live)
        self.circular = False
        self.rs = True
        self.needle: str | None = next(iter(pattern.needles), None)
        self.holders: dict[str, list[int]] = {}
        self.wrapped: set[int] = set()
        self.colour: str = ""              # current yarn colour name ("" = main)
        self.last_turned = False
        self.piece = ""

    # ---- diagnostics ----------------------------------------------------------------------------
    def diag(self, sev: str, line: int | None, msg: str, course: int | None = None):
        self.g.diagnostics.append(Diagnostic(sev, line, msg, course))

    # ---- course execution ---------------------------------------------------------------------
    def _reach(self, forward: bool) -> tuple[list[int], dict[int, int]]:
        """The live stitches the next course can work, in working order, and the marker positions
        in that order (number of reach stitches before the marker)."""
        n = len(self.live)
        if self.circular:
            # rotate so that the course starts at index 0 (the beginning of the round moves with it)
            if self.pos % n:
                k = self.pos % n
                self.live = self.live[k:] + self.live[:k]
                self.markers = sorted(set(((m - k) % n) or n for m in self.markers))   # a marker at the turn stays
                self.pos = 0
            if forward:
                return list(self.live), {m: m for m in self.markers}
            self.pos = n                      # a backward course starts at the end of the rotated list
            return list(reversed(self.live)), {n - m: m for m in self.markers}
        if forward:
            return self.live[self.pos:], {m - self.pos: m for m in self.markers if m >= self.pos}
        return list(reversed(self.live[:self.pos])), {self.pos - m: m for m in self.markers if m <= self.pos}

    def run_course(self, ops: list, word: str, label: str, line: int, sec: SectionResult):
        if not self.live:
            self.diag("error", line, "no live stitches here: cast on, or take stitches from a holder")
            return
        if len(self.g.courses) >= MAX_COURSES:
            raise RuntimeError("pattern produces more than 10 000 courses; check repeats")
        mid_round = self.circular and (self.last_turned or self.pos % len(self.live))
        if word == "round" and not self.circular:
            self.diag("warning", line, "'round' used in a flat section (treated as a row)")
        if self.circular and word == "round":
            self.rs = True                  # rounds are always worked from the right side
        forward = self.rs
        ci = len(self.g.courses)
        self.src, mpos = self._reach(forward)
        self._cur: list[int] = []
        self._cursor = 0
        self._mstate = {p: "pending" for p in mpos}
        self._new_markers: list[int] = []
        self._tokens: list[str] = []
        self._bound: list[int] = []
        self._line, self._ci, self._sec = line, ci, sec
        aborted = turned = False
        try:
            self.exec_ops(ops)
        except _Abort:
            aborted = True               # the cause is already reported; just pad below
        except _Turn:
            turned = True
            self._carry_at(self._cursor)       # a marker right at the turn is kept
        n = len(self.src)
        if not turned:
            if self._cursor < n and not aborted:
                self.diag("error", line, f"{label}: works {self._cursor} of {n} stitches "
                          f"({n - self._cursor} left unworked)", ci)
            while self._cursor < n:      # pad so later courses can still be checked
                self._carry_at(self._cursor)
                self._emit("k", "k", [self.src[self._cursor]])
                self._cursor += 1
            self._carry_at(n)
        if word == "row" and self.circular and not mid_round and not turned:
            self.diag("warning", line, "'row' used in a section worked in the round (treated as a round)")
        k = self._cursor                 # stitches of the reach that were worked
        started_at_edge = (self.pos == 0 if forward else self.pos == len(self.live)) or self.circular
        self._finish_course(label, line, sec, ci, forward, k, turned, partial=turned or not started_at_edge)

    def _finish_course(self, label, line, sec, ci, forward: bool, k: int, turned: bool, partial: bool):
        cur = self._cur
        n_old = len(self.live)
        new_markers = sorted(set(self._new_markers))
        # splice the new loops into the live list (which is in right-side order)
        if forward:
            start = self.pos
            spatial = list(cur)
            mk_new = [start + m for m in new_markers]
        else:
            start = self.pos - k
            spatial = list(reversed(cur))
            mk_new = [start + (len(cur) - m) for m in new_markers]
        end = start + k
        delta = len(cur) - k
        kept = [m for m in self.markers if m < start or m > end]
        kept = [m if m < start else m + delta for m in kept]
        self.live = self.live[:start] + spatial + self.live[end:]
        n_new = len(self.live)
        self.markers = sorted(m for m in set(kept + mk_new)
                              if 0 < m < n_new or (m == n_new and (not self.circular or turned or partial)))
        if self.circular and not turned and not partial:
            self.markers = [m for m in self.markers if m % n_new]
        if turned:
            self.pos = start + len(cur) if forward else start
        else:
            self.pos = n_new if forward else 0
            if self.circular:
                self.pos = 0
        self.g.courses.append(Course(ci, sec.name, label, self.rs, self.circular, list(cur), list(self.markers),
                                     line, compress(self._tokens), False, list(self._bound), turned, partial))
        sec.last_course = ci
        self.last_turned = turned
        if not self.circular or turned or self.rs is False:
            self.rs = not self.rs
        if self.circular and not turned and not partial:
            self.rs = True
        if not self.live and self._bound:
            self.g.closed_by = self.g.closed_by or "bind off"

    def _emit(self, kind, face, parents, mods=(), lean=""):
        lid = len(self.g.loops)
        self.g.loops.append(Loop(lid, self._ci, len(self._cur), kind, face, list(parents), self._sec.name,
                                 self._line, tuple(mods), lean, self.colour))
        self._cur.append(lid)

    def _carry_at(self, pos: int):
        if self._mstate.get(pos) == "pending":
            self._new_markers.append(len(self._cur))
            self._mstate[pos] = "done"

    def _err(self, msg):
        self.diag("error", self._line, msg, self._ci)
        raise _Abort

    def _consume(self, n: int, what: str) -> list[int]:
        avail = len(self.src) - self._cursor
        if n > avail:
            self._err(f"{what} needs {n} stitch(es) but only {avail} remain in this course")
        self._carry_at(self._cursor)
        for p in range(self._cursor + 1, self._cursor + n):
            if self._mstate.get(p) == "pending":
                self._err(f"{what} would work across a marker (stitches {self._cursor + 1}-{self._cursor + n})")
        taken = self.src[self._cursor:self._cursor + n]
        self._cursor += n
        return taken

    def _next_marker(self) -> int:
        pend = [p for p, s in self._mstate.items() if s == "pending" and p >= self._cursor]
        return min(pend) if pend else len(self.src)

    def _next_wrap(self) -> int:
        for j in range(self._cursor, len(self.src)):
            if self.src[j] in self.wrapped:
                return j
        self._err("'to … wrap': there is no wrapped stitch ahead in this row")

    def _target_count(self, target) -> int:
        n_live = len(self.src)
        if target.kind == "m":
            n = self._next_marker() - self._cursor
        elif target.kind == "before_m":
            n = self._next_marker() - target.n.iget(self.si) - self._cursor
        elif target.kind == "end":
            n = n_live - self._cursor
        elif target.kind == "wrap":
            n = self._next_wrap() - self._cursor
        elif target.kind == "before_wrap":
            n = self._next_wrap() - target.n.iget(self.si) - self._cursor
        else:
            n = n_live - target.n.iget(self.si) - self._cursor
        if n < 0:
            self._err(f"'to {target.kind.replace('_', ' ')}' is already passed ({-n} stitch(es) too far)")
        return n

    # ---- ops ----------------------------------------------------------------------------------
    def exec_ops(self, ops: list):
        for op in ops:
            if isinstance(op, InlineNote):
                continue
            if isinstance(op, SimpleOp):
                self.exec_simple(op)
            elif isinstance(op, ChartOp):
                self.exec_chart(op)
            elif isinstance(op, StarRepeat):
                total = op.times.iget(self.si) + (1 if op.more else 0)
                for _ in range(total):
                    self.exec_ops(op.ops)
            elif isinstance(op, BraceRepeat):
                if op.times is not None:
                    reps = op.times.iget(self.si)
                else:
                    per = self.static_consumes(op.ops)
                    if per <= 0:
                        self._err("a {…} group repeated 'to' a target must consume stitches")
                    r = self._target_count(op.target)
                    if r % per:
                        self._err(f"{{…}} group works {per} stitches but {r} remain before the target "
                                  f"(not a whole number of repeats)")
                    reps = r // per
                for _ in range(reps):
                    self.exec_ops(op.ops)

    def static_consumes(self, ops: list) -> int:
        tot = 0
        for op in ops:
            if isinstance(op, SimpleOp):
                if op.target:
                    self._err("a {…} group repeated to a target cannot itself contain 'to' targets")
                if op.name not in OPS:            # colour change
                    continue
                tot += OPS[op.name].consumes * (op.count.iget(self.si) if op.count else 1)
            elif isinstance(op, ChartOp):
                tot += len(self.p.charts[op.name].rows[op.row])
            elif isinstance(op, StarRepeat):
                tot += self.static_consumes(op.ops) * (op.times.iget(self.si) + (1 if op.more else 0))
            elif isinstance(op, BraceRepeat):
                if op.times is None:
                    self._err("nested {…} groups with targets are not supported")
                tot += self.static_consumes(op.ops) * op.times.iget(self.si)
        return tot

    def exec_simple(self, op: SimpleOp):
        if op.name not in OPS:                     # a colour change
            self.colour = op.name
            self._tokens.append(self.p.colours[op.name].name)
            return
        d = OPS[op.name]
        if d.marker:
            self.exec_marker(d.marker)
            return
        if d.kind == "turn":
            self._tokens.append("turn")
            raise _Turn
        if d.kind == "wrap":
            self._wrap_next()
            self._tokens.append("wrap")
            return
        if d.kind == "wt":
            self._wrap_next()
            self._tokens.append("w&t")
            raise _Turn
        if op.target:
            n = self._target_count(op.target)
            if d.consumes == 0:
                self._err(f"'{op.name} to …' makes no sense: {op.name} does not work stitches")
            if n % d.consumes:
                self._err(f"'{op.name} to …': {n} stitches is not a multiple of {d.consumes}")
            reps = n // d.consumes
        else:
            reps = op.count.iget(self.si) if op.count else 1
        for _ in range(reps):
            parents = self._consume(d.consumes, op.name) if d.consumes else []
            if d.kind == "castoff":
                self._bound.extend(parents)
                continue
            if d.kind == "work":                    # knit the knits and purl the purls, as they face you
                face = self._facing(parents[0])
                self._emit(face, face, parents, op.mods)
                self._tokens.append(face)
                continue
            else:
                for _k in range(d.produces):
                    self._emit(d.kind, d.face, parents, op.mods, d.lean)
        if d.kind == "castoff":
            self._tokens.append(f"cast off {reps}")
        elif d.kind != "work":
            name = "m1" if op.name == "m" else op.name          # 'm1' lexes as op 'm' with count 1
            self._tokens.extend([name + ("".join(" " + m for m in op.mods))] * reps)

    def exec_chart(self, op: ChartOp):
        cells = self.p.charts[op.name].rows[op.row]
        # charts are drawn as seen from the right side, left to right; a right-side row works them right to left
        order = list(reversed(cells)) if self.rs else list(cells)
        keep = self.colour
        for cell in order:
            parents = self._consume(1, f"chart {op.name}")
            self.colour = cell
            self._emit("k" if self.rs else "p", "k" if self.rs else "p", parents)   # WS rows are purled
        self.colour = keep
        self._tokens.append(f"chart {op.name} row {op.row}")

    def _facing(self, lid: int) -> str:
        """The stitch to work so the fabric continues 'as it appears'."""
        lp = self.g.loops[lid]
        shown = rs_face(lp.face, self.g.courses[lp.course].rs)      # bump on the right side
        if shown not in ("k", "p"):
            return "k"
        return shown if self.rs else ("p" if shown == "k" else "k")

    def _wrap_next(self):
        if self._cursor < len(self.src):
            self.wrapped.add(self.src[self._cursor])
            self.g.loops[self.src[self._cursor]].mods += ("wrapped",)

    def exec_marker(self, kind: str):
        c = self._cursor
        at_end = c == len(self.src)
        has = self._mstate.get(c) == "pending"
        if kind == "pm":
            # In the round, a marker at the very start or end is the beginning-of-round marker,
            # which always exists implicitly.
            if not (self.circular and (at_end or (c == 0 and not self._cur))):
                self._new_markers.append(len(self._cur))
        elif kind == "sm":
            if has:
                self._carry_at(c)
            elif not (at_end or (self.circular and c == 0)):
                self._err(f"'sm' but there is no marker here (after stitch {c} of {len(self.src)})")
        elif kind == "rm":
            if has:
                self._mstate[c] = "removed"
            elif not (at_end or (self.circular and c == 0)):
                self._err(f"'rm' but there is no marker here (after stitch {c} of {len(self.src)})")
        self._tokens.append(kind)

    # ---- statements -----------------------------------------------------------------------------
    def run(self) -> StitchGraph:
        for sec_ast in self.p.sections:
            if sec_ast.piece != self.piece:
                if self.live:
                    self.diag("error", sec_ast.line, f"piece {self.piece or '(first)'!s} still has {len(self.live)} "
                              "live stitches when the next piece starts; bind them off or hold them")
                self.live, self.markers, self.pos, self.rs = [], [], 0, True
                self.piece = sec_ast.piece
                self.last_turned = False
            if sec_ast.piece and sec_ast.piece not in self.g.pieces:
                self.g.pieces.append(sec_ast.piece)
            if sec_ast.circular is not None:
                self.circular = sec_ast.circular
            if sec_ast.needle:
                self.needle = sec_ast.needle
            if sec_ast.start_ws:
                self.rs = False
                self.pos = len(self.live) if not self.circular else 0
            if sec_ast.start_rs:
                self.rs = True
                self.pos = 0
            if sec_ast.colour:
                self.colour = sec_ast.colour
            qname = f"{sec_ast.piece}.{sec_ast.name}" if sec_ast.piece else sec_ast.name
            sec = SectionResult(qname, len(self.g.courses), len(self.g.courses) - 1, self.circular,
                                self.needle, self.p.needles.get(self.needle) if self.needle else None,
                                sec_ast.stitch_kind, folded=sec_ast.folded, piece=sec_ast.piece)
            self.g.sections.append(sec)
            labels: dict[int, tuple[list, str, int]] = {}
            self._worked: dict[int, int] = {}
            for st in sec_ast.stmts:
                self.statement(st, sec, labels)
            if sec.last_course < sec.first_course and not any(isinstance(st, Seam) for st in sec_ast.stmts):
                self.diag("warning", sec_ast.line, f"section {sec.name!r} has no courses")
        if self.holders:
            names = ", ".join(self.holders)
            self.diag("warning", None, f"stitches left on holders at the end: {names}")
        return self.g

    def _label(self, word, lab, rep=None):
        s = f"{word} {lab}" if lab is not None else word
        return s + (f" (repeat {rep})" if rep else "")

    def _rep_label(self, word, lab, worked: dict):
        worked[lab] = worked.get(lab, 1) + 1
        return self._label(word, lab, worked[lab])

    def statement(self, st, sec: SectionResult, labels: dict):
        si = self.si
        if isinstance(st, CastOn):
            if self.live:
                self.diag("error", st.line, "cast on while stitches are live: bind them off or put them on a holder first")
                return
            n = st.n.iget(si)
            ci = len(self.g.courses)
            self._cur, self._new_markers, self._tokens = [], [], [f"cast on {n}"]
            self._line, self._ci, self._sec = st.line, ci, sec
            for _ in range(n):
                self._emit("co", "-", [])
            self.g.courses.append(Course(ci, sec.name, "cast on", True, self.circular, list(self._cur), [], st.line,
                                         f"cast on {n}" + (" closed" if st.closed else ""), True))
            sec.last_course = ci
            if st.closed:
                if not self.circular:
                    self.diag("warning", st.line, "'cast on … closed' is meant for work in the round")
                self._closure(list(self._cur), st.line, "closed cast on")
            self.live, self.markers = list(self._cur), []
            self.pos, self.rs, self.last_turned = 0, True, False
            # The first worked course after a cast-on is a RS course (or WS if the section says so).
        elif isinstance(st, CourseStmt):
            if st.label is not None:
                if st.label in labels:
                    self.diag("error", st.line, f"{st.word} {st.label} is defined twice in section {sec.name!r}")
                labels[st.label] = (st.ops, st.word, st.line)
            self.run_course(st.ops, st.word, self._label(st.word, st.label), st.line, sec)
        elif isinstance(st, CourseRange):
            for lab in range(st.first, st.last + 1):
                labels[lab] = (st.ops, st.word, st.line)
                self.run_course(st.ops, st.word, self._label(st.word, lab), st.line, sec)
        elif isinstance(st, SameAs):
            if st.ref not in labels:
                self.diag("error", st.line, f"'same as {st.word} {st.ref}': no such {st.word} in section {sec.name!r}")
                return
            ops, word, _ = labels[st.ref]
            labels[st.label] = (ops, st.word, st.line)
            self.run_course(ops, st.word, self._label(st.word, st.label), st.line, sec)
        elif isinstance(st, RepeatBlock):
            if not self._block_defined(st, labels, sec):
                return
            k = st.times.iget(si)
            extra = k if st.more else k - 1
            if extra < 0:
                self.diag("error", st.line, "repeat count must be at least 1")
                return
            for rep in range(extra):
                for lab in range(st.first, st.last + 1):
                    ops, word, _ = labels[lab]
                    self.run_course(ops, st.word, self._rep_label(st.word, lab, self._worked), st.line, sec)
        elif isinstance(st, CastOffRows):
            n, rows = st.n.iget(si), st.rows.iget(si)
            for r in range(rows):
                ops = [SimpleOp("castoff", st.n, (), None), SimpleOp("work", None, (), _TO_END)]
                self.run_course(ops, st.word, f"cast off {n} at beg ({r + 1} of {rows})", st.line, sec)
        elif isinstance(st, RepeatUntil):
            self.repeat_until(st, sec, labels)
        elif isinstance(st, AssertSts):
            exp, act = st.n.iget(si), len(self.live)
            self.g.assertions.append(Assertion(st.line, len(self.g.courses) - 1, exp, act))
            if exp != act:
                self.diag("error", st.line, f"pattern says {exp} stitches here, but the instructions give {act}",
                          len(self.g.courses) - 1)
        elif isinstance(st, BindOff):
            if not self.live:
                self.diag("error", st.line, "bind off with no live stitches")
                return
            if self.g.courses:
                self.g.courses[-1].bound_off.extend(self.live)
            if st.name:
                if st.name in self.g.named_edges:
                    self.diag("error", st.line, f"'bind off as {st.name}': that edge name is already used")
                self.g.named_edges[st.name] = list(self.live)
            if st.method == "graft":
                self._closure(list(self.live), st.line, "grafted")
            self.live, self.markers, self.pos = [], [], 0
            self.g.closed_by = st.method or "bind off"
        elif isinstance(st, Hold):
            self.hold(st)
        elif isinstance(st, PickUp):
            self.pick_up(st, sec)
        elif isinstance(st, Seam):
            a = self.edge_loops(st.a)
            b = self.edge_loops(st.b)
            if a is None or b is None:
                return
            closes = None
            if {st.a.kind, st.b.kind} == {"left", "right"} and st.a.section and st.b.section:
                sa = self._find_section(st.a.section, st.line)
                sb = self._find_section(st.b.section, st.line)
                if sa is not None and sa is sb:
                    closes = sa.name
            self.g.seams.append(SeamResult(a, b, st.line, f"{self._edge_name(st.a)} to {self._edge_name(st.b)}",
                                           closes))
        elif isinstance(st, Take):
            if self.live:
                self.diag("error", st.line, f"'take {st.name}': {len(self.live)} stitches are still live; "
                          "bind them off or hold them first")
                return
            if st.name not in self.holders:
                self.diag("error", st.line, f"'take {st.name}': no stitches are held under that name")
                return
            self.live = self.holders.pop(st.name)
            self.markers = []
            self.rs = True if st.rs is None else st.rs
            self.pos = 0 if (self.rs or self.circular) else len(self.live)
            self.last_turned = False
        elif isinstance(st, Note):
            self.g.notes.append((st.line, st.text))

    # ---- edges, pick-up, seams -----------------------------------------------------------------
    def _closure(self, loops: list[int], line: int, label: str):
        """Join the two halves of one round to each other: the first half to the second half reversed."""
        h = len(loops) // 2
        if h == 0:
            return
        self.g.seams.append(SeamResult(loops[:h], loops[len(loops) - h:][::-1], line, label, closure=True))

    def _edge_name(self, ref: EdgeRef) -> str:
        if ref.kind in ("held", "named"):
            return f"{ref.kind} {ref.section}" if ref.kind == "held" else ref.section
        return f"{ref.kind.replace('_', ' ')} edge of {ref.section}"

    def _find_section(self, name: str, line: int) -> SectionResult | None:
        piece, _, sec = name.rpartition(".")
        hits = [s for s in self.g.sections
                if (s.name == name) or (s.name.rpartition(".")[2] == sec and not piece)]
        if not hits:
            self.diag("error", line, f"no section {name!r} has been knitted yet")
            return None
        if len(hits) > 1:                       # an unqualified name means this piece's section, if it has one
            own = [s for s in hits if s.piece == self.piece]
            if len(own) == 1:
                return own[0]
            self.diag("error", line, f"section {sec!r} exists in several pieces; say which, e.g. "
                      f"'{hits[0].name}'")
            return None
        return hits[0]

    def edge_loops(self, ref: EdgeRef) -> list[int] | None:
        """Loop ids along an edge, in order (selvedges bottom to top); 'first half of', 'last 8 of' cut it;
        'reversed' runs the (cut) edge the other way."""
        loops = self._edge_part(ref)
        return loops[::-1] if (loops is not None and ref.reverse) else loops

    def _edge_part(self, ref: EdgeRef) -> list[int] | None:
        loops = self._edge_loops_all(ref)
        if loops is None or not ref.part:
            return loops
        which, amt, unit = ref.part
        if unit == "frac":
            k = int(round(len(loops) * amt))
        elif unit == "cm":                       # along a selvedge: one loop per row
            sec = self._find_section(ref.section, ref.line) if ref.kind in ("left", "right") else None
            if sec is None:
                self.diag("error", ref.line, f"'{which} … cm of {self._edge_name(ref)}': lengths only cut a left or right edge")
                return None
            rh = self.est(self.g, sec)
            k = int(round(amt.get(self.si) * 10 / rh)) if rh else 0
        else:
            k = amt.iget(self.si)
        if k > len(loops):
            self.diag("error", ref.line, f"'{which} {k} of {self._edge_name(ref)}': the edge has only {len(loops)} stitches")
            return None
        if which == "first":
            return loops[:k]
        if which == "last":
            return loops[len(loops) - k:]
        if which == "not_first":
            return loops[k:]
        return loops[:len(loops) - k]

    def _edge_loops_all(self, ref: EdgeRef) -> list[int] | None:
        if ref.kind == "held":
            if ref.section not in self.holders:
                self.diag("error", ref.line, f"no stitches are held as {ref.section!r}")
                return None
            return list(self.holders[ref.section])
        if ref.kind == "named":
            if ref.section not in self.g.named_edges:
                self.diag("error", ref.line, f"no edge is named {ref.section!r} (use 'bind off as {ref.section}')")
                return None
            return list(self.g.named_edges[ref.section])
        sec = self._find_section(ref.section, ref.line)
        if sec is None:
            return None
        courses = self.g.courses[sec.first_course:sec.last_course + 1]
        if ref.kind in ("left", "right"):
            if sec.circular:
                self.diag("error", ref.line, f"section {sec.name!r} is worked in the round and has no side edges")
                return None
            out = []
            for c in courses:
                if c.partial or not c.loops:
                    continue
                # loops are in working order: a right-side row starts at the right edge of the fabric
                at_right = c.loops[0] if c.rs else c.loops[-1]
                at_left = c.loops[-1] if c.rs else c.loops[0]
                out.append(at_left if ref.kind == "left" else at_right)
            return out
        if ref.kind == "cast_on":
            return list(courses[0].loops) if courses else []
        if ref.kind == "cast_off":
            out = [p for c in courses for p in c.bound_off]
            if not out:
                self.diag("error", ref.line, f"section {sec.name!r} has no cast-off edge")
                return None
            # stepped cast-offs ('cast off N at beg of next 4 rows') alternate sides: order the edge by where
            # each stitch sits across the fabric (right-side right to left), not by when it was cast off
            pos: dict[int, float] = {}
            first = self.g.courses[sec.first_course]
            n0 = len(first.loops)
            for j, lid in enumerate(first.loops):
                pos[lid] = float(j if (first.rs or first.circular) else n0 - 1 - j)
            for c in courses[1:]:
                for lid in c.loops:
                    par = [pos[q] for q in self.g.loops[lid].parents if q in pos]
                    pos[lid] = sum(par) / len(par) if par else pos.get(lid, 0.0)
            out.sort(key=lambda lid: pos.get(lid, 0.0))
            return out
        if ref.kind == "top":
            return list(courses[-1].loops) if courses else []
        self.diag("error", ref.line, f"unknown edge kind {ref.kind!r}")
        return None

    def pick_up(self, st: PickUp, sec: SectionResult):
        if self.live:
            self.diag("error", st.line, f"'pick up' while {len(self.live)} stitches are live: hold or bind them off first")
            return
        n = st.n.iget(self.si)
        edges = []
        for ref in st.edges:
            loops = self.edge_loops(ref)
            if loops is None:
                return
            edges.append((ref, loops))
        if self.circular and any(r.kind == "held" for r, _ in edges) and any(r.kind == "top" for r, _ in edges):
            # a round picked up around an opening (an afterthought thumb or heel): the held stitches are the
            # lower lip, the top edge the upper lip, and the round goes along one and back along the other
            edges = [(r, l[::-1] if r.kind == "top" else l) for r, l in edges]
            self.diag("info", st.line, "pick up round an opening: the top edge is taken in reverse so that the "
                      "round runs round the hole")
        held_n = sum(len(l) for ref, l in edges if ref.kind == "held")
        free = [(ref, l) for ref, l in edges if ref.kind != "held"]
        rest = n - held_n
        if rest < 0 or (free and rest <= 0):
            self.diag("error", st.line, f"'pick up {n}': the held stitches alone are {held_n}")
            return
        total_edge = sum(len(l) for _, l in free) or 1
        alloc = [int(round(rest * len(l) / total_edge)) for _, l in free]
        if free:
            alloc[-1] += rest - sum(alloc)
        ci = len(self.g.courses)
        self._cur, self._new_markers, self._tokens = [], [], [f"pick up {n}"]
        self._line, self._ci, self._sec = st.line, ci, sec
        picked: list[int] = []
        k = 0
        for ref, loops in edges:
            if ref.kind == "held":
                for lid in loops:
                    self._emit("k", "k", [lid])
                    picked.append(-1)
                self.holders.pop(ref.section, None)
            else:
                m = alloc[k]; k += 1
                for j in range(m):
                    src = loops[min(len(loops) - 1, int(j * len(loops) / max(m, 1)))] if loops else -1
                    self._emit("pu", "-", [])
                    picked.append(src)
        self.g.courses.append(Course(ci, sec.name, "pick up", True, self.circular, list(self._cur), [], st.line,
                                     f"pick up {n} along " + ", ".join(self._edge_name(r) for r, _ in edges),
                                     True, picked_from=picked))
        sec.last_course = ci
        self.live, self.markers = list(self._cur), []
        # the pick-up row is a right-side course; the next flat row is a wrong-side row
        self.rs = self.circular
        self.pos = 0 if self.circular else len(self.live)
        self.last_turned = False

    def hold(self, st: Hold):
        n_live = len(self.live)
        if not n_live:
            self.diag("error", st.line, "'hold': no live stitches")
            return
        n = n_live if st.which == "all" else st.n.iget(self.si)
        if n > n_live:
            self.diag("error", st.line, f"'hold {n} sts': only {n_live} stitches are live")
            return
        if st.name in self.holders:
            self.diag("error", st.line, f"'hold … as {st.name}': that holder is already in use")
            return
        # "first"/"last" are in the order the next row would work them
        first_in_rs_order = (st.which == "first") == self.rs or st.which == "all"
        if first_in_rs_order:
            held, rest = self.live[:n], self.live[n:]
            self.markers = sorted(m - n for m in self.markers if m - n > 0)
        else:
            held, rest = self.live[n_live - n:], self.live[:n_live - n]
            self.markers = sorted(m for m in self.markers if m < len(rest))
        self.holders[st.name] = held
        self.live = rest
        self.pos = 0 if (self.rs or self.circular) else len(self.live)
        self.last_turned = False

    def _block_defined(self, st, labels, sec) -> bool:
        missing = [l for l in range(st.first, st.last + 1) if l not in labels]
        if missing:
            self.diag("error", st.line, f"repeat {st.word}s {st.first}-{st.last}: "
                      f"{st.word} {', '.join(map(str, missing))} not defined in section {sec.name!r}")
            return False
        return True

    def section_length(self, sec: SectionResult) -> float:
        rows = sum(1 for c in self.g.section_courses(sec.name) if not c.partial)
        return rows * self.est(self.g, sec) if rows else 0.0

    def repeat_until(self, st: RepeatUntil, sec: SectionResult, labels: dict):
        si = self.si
        target = st.value.get(si)
        count = 0
        if st.block:
            if not self._block_defined(st, labels, sec):
                return
            block = [(labels[l][0], l) for l in range(st.first, st.last + 1)]
        else:
            block = [(st.ops, None)]

        def one(k):
            nonlocal count
            ops, lab = block[k % len(block)]
            if lab is None:
                label = self._label(st.word, None) + f" ({count + 1})"
            else:
                label = self._rep_label(st.word, lab, self._worked)
            self.run_course(ops, st.word, label, st.line, sec)
            count += 1

        def ending_ok() -> bool:
            if not st.ending or not self.g.courses:
                return True
            last = self.g.courses[-1]
            return last.rs == (st.ending == "rs")

        if st.cond == "length":
            before = sum(self.section_length(s) for s in self.g.sections
                         if s is not sec and s.piece == sec.piece) if st.total else 0.0   # 'total' = this piece
            while True:
                # a labelled block was already worked once when it was written: it may add no rows at all
                reached = before + self.section_length(sec) >= target - 1e-9
                if st.block and count == 0 and reached and ending_ok():
                    break
                one(count)
                reached = before + self.section_length(sec) >= target - 1e-9
                if (reached and ending_ok()) or not self.live:
                    break
                if count >= MAX_COURSES:
                    self.diag("error", st.line, "'until length' never reached")
                    break
            rh = self.est(self.g, sec)
            self.g.length_resolutions.append(
                f"{sec.name}: until {target / 10:.1f} cm{' total' if st.total else ''} -> {count} {st.word}s "
                f"at {rh:.2f} mm per {st.word} (estimated from gauge)")
            self.diag("info", st.line, self.g.length_resolutions[-1])
        elif st.cond == "rows":
            want = int(round(target))          # 'until rows N' = work the course(s) N times
            while count < want:
                one(count)
        else:  # sts
            want = int(round(target))
            start_of_pass = len(self.live)
            while len(self.live) != want:
                before = len(self.live)
                one(count)
                after = len(self.live)
                # a plain row inside a block keeps the count; a full block pass that changes nothing never ends
                stuck = after == before and (len(block) == 1 or (count % len(block) == 0
                                                                 and len(self.live) == start_of_pass))
                if count % len(block) == 0:
                    start_of_pass = len(self.live)
                if stuck or (before > want and after < want) or (before < want and after > want) \
                        or count >= MAX_COURSES:
                    self.diag("error", st.line, f"'until sts {want}' cannot be reached exactly "
                              f"(count went {before} -> {after})")
                    break


_TO_END = Target("end")


def interpret(pattern: Pattern, size: str, row_estimator: RowEstimator) -> StitchGraph:
    return Interpreter(pattern, size, row_estimator).run()


# ---- expanded-text compression -----------------------------------------------------------------
def _rle(tokens: list[str]) -> list[str]:
    out: list[str] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        j = i
        while j < len(tokens) and tokens[j] == t:
            j += 1
        n = j - i
        base, _, mods = t.partition(" ")
        if base in ("k", "p", "sl"):
            out.append(f"{base}{n}" + (f" {mods}" if mods else ""))
        else:
            out.extend([t] if n == 1 else [f"{t} ×{n}"] if base in ("pm", "sm", "rm", "chart") else [t] * n)
        i = j
    return out


def compress(tokens: list[str]) -> str:
    """Readable course text: run-length encode, then fold repeated motifs into '{…} ×N' (nested)."""
    toks = _rle(tokens)
    while True:
        folded = _fold(toks)
        if folded == toks:
            break
        toks = folded
    return ", ".join(toks)


def _fold(toks: list[str]) -> list[str]:
    out: list[str] = []
    i = 0
    while i < len(toks):
        best = (1, 1)                      # (period, repeats)
        for p in range(2, 9):
            if i + 2 * p > len(toks):
                break
            reps = 1
            while toks[i:i + p] == toks[i + reps * p:i + (reps + 1) * p]:
                reps += 1
            if reps >= 2 and p * reps > best[0] * best[1]:
                best = (p, reps)
        p, reps = best
        if reps >= 2:
            out.append("*" + ", ".join(toks[i:i + p]) + f"* ×{reps}" if any("{" in t for t in toks[i:i + p])
                       else "{" + ", ".join(toks[i:i + p]) + f"}} ×{reps}")
            i += p * reps
        else:
            out.append(toks[i])
            i += 1
    return out
