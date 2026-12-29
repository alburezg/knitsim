"""3D shape of a knitted piece from its stitch graph (stage 2).

Every loop is a point. Springs join (a) neighbouring loops in a course, rest length = stitch width,
(b) each loop to the loop(s) it was pulled through, rest length = row height, plus weak shear and
bending springs. Rest lengths are in millimetres from the physical layer, so increases and decreases
bend the fabric into its real shape. Positions are relaxed with an iterative position-based solver.

The idea of relaxing a stitch graph into a 3D surface follows KnitSim (Kantz et al., VINCI 2025) and
the stitch-mesh line of work (Yuksel et al. 2012); the implementation here is our own.

Two poses:
- "relaxed": the piece on its own, no gravity (shows its knitted shape);
- "worn": for pieces knit in the round, stretched over an ellipsoid head proxy with a given
  circumference (negative ease stretches the fabric, mostly in the stretchy stitch patterns).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .model import StitchGraph
from .physical import Dimensions, factors_for


@dataclass
class Shape:
    relaxed: np.ndarray            # (N, 3) mm, free (no gravity, nothing touching it)
    worn: np.ndarray | None        # (N, 3) mm, or None
    triangles: np.ndarray          # (T, 3) loop ids
    head: dict | None              # head proxy used for the worn pose
    stats: dict
    flipped: np.ndarray | None = None   # bool (N,): loops turned inside out by a fold (show their wrong side)
    flat: np.ndarray | None = None      # (N, 3) mm: lying on a table, pressed flat; stored as (x, length, thickness)


# ---- helpers -----------------------------------------------------------------------------------
def _section_sizes(graph: StitchGraph, dims: Dimensions):
    sd = {s.name: s for s in dims.sections}
    w = np.zeros(len(graph.courses))
    h = np.zeros(len(graph.courses))
    stretch = np.ones(len(graph.courses))
    for c in graph.courses:
        s = sd.get(c.section)
        if s is None:                                   # section without worked rows (cast-on only)
            s = dims.sections[0]
        w[c.index], h[c.index] = s.stitch_w, s.row_h
        stretch[c.index] = factors_for(s.kind).get("stretch_w") or 1.8
    return w, h, stretch


def _u_param(graph: StitchGraph) -> np.ndarray:
    """Position of each loop around/along its course in [0, 1), aligned with its parents."""
    u = np.zeros(len(graph.loops))
    for c in graph.courses:
        n = len(c.loops)
        base = [(j + 0.5) / n for j in range(n)]
        if not c.circular and not c.rs:
            base = [1 - b for b in base]
        if c.is_cast_on or c.index == 0:
            for j, lid in enumerate(c.loops):
                u[lid] = base[j]
            continue
        vals = []
        for j, lid in enumerate(c.loops):
            par = graph.loops[lid].parents
            if par:
                if c.circular:   # circular mean of parents' u
                    a = np.array([u[p] for p in par]) * 2 * np.pi
                    v = (math.atan2(np.sin(a).mean(), np.cos(a).mean()) / (2 * np.pi)) % 1.0
                else:
                    v = float(np.mean([u[p] for p in par]))
                vals.append(v)
            else:
                vals.append(None)
        # loops without parents (yo, m1): halfway between neighbours
        for j, v in enumerate(vals):
            if v is None:
                left = next((vals[k] for k in range(j - 1, -1, -1) if vals[k] is not None), None)
                right = next((vals[k] for k in range(j + 1, n) if vals[k] is not None), None)
                if left is None and right is None:
                    vals[j] = base[j]
                elif left is None or right is None:          # an increase at a row end: one step outward
                    known = [v for v in vals if v is not None]
                    # one stitch's share of the row (on a round the known values wrap, so use the nominal step)
                    step = 1.0 / n if (c.circular or len(known) < 2) else (known[-1] - known[0]) / (len(known) - 1)
                    vals[j] = (right - step * (next(k for k in range(j + 1, n) if vals[k] is not None) - j)
                               if left is None else
                               left + step * (j - next(k for k in range(j - 1, -1, -1) if vals[k] is not None)))
                    if c.circular:
                        vals[j] %= 1.0
                else:
                    if c.circular and abs(right - left) > 0.5:
                        right += 1 if right < left else -1
                    vals[j] = ((left + right) / 2) % 1.0 if c.circular else (left + right) / 2
        if c.circular and not c.partial and n > 2:
            # a full round sits evenly around the tube: keep the order, turn it to fit the parents on average
            # (stitches cast on across a gap, or increased, would otherwise be crammed between their neighbours)
            known = [(v, base[j]) for j, v in enumerate(vals) if v is not None and graph.loops[c.loops[j]].parents]
            if known:
                dth = np.array([(v - b) for v, b in known]) * 2 * np.pi
                off = math.atan2(np.sin(dth).mean(), np.cos(dth).mean()) / (2 * np.pi)
                vals = [(b + off) % 1.0 for b in base]
        for j, lid in enumerate(c.loops):
            u[lid] = vals[j]
    return u


COURSE, COURSE_BEND, WALE, WALE_BEND, SHEAR, SQUEEZE_K, SEAM = range(7)
SQUEEZE = 0.5            # two loops worked together sit this many stitch widths apart
COMPRESSION = 0.01       # stiffness in compression relative to tension (knit loops close up almost freely)
POISSON_LO = 0.6         # rows get taller where the fabric is gathered, shorter where it is stretched (Munden)
JAM = 0.5                # below this fraction of the rest width the loops jam and the spring is stiff again


def _springs(graph: StitchGraph, w, h, stretch, bend: float = 0.2, nu_by_course=None):
    """Springs between loops. Returns I, J, rest, stiffness, kind, nu (Poisson exponent, wale only)."""
    I, J, R, K, T, NU = [], [], [], [], [], []

    def add(a, b, rest, k, kind, nu=0.0):
        I.append(a); J.append(b); R.append(rest); K.append(k); T.append(kind); NU.append(nu)

    # an increase (kfb, m1 into a loop) gives one loop two children: they sit side by side above it
    nkids: dict[int, int] = {}
    for lp in graph.loops:
        for p in lp.parents:
            nkids[p] = nkids.get(p, 0) + 1
    pos_in = {}
    for c in graph.courses:
        for k, lid in enumerate(c.loops):
            pos_in[lid] = (c, k)

    def across(c, k):
        """Position of loop k across its course, centred, as seen from the right side (flat rows are
        stored in knitting order, which alternates)."""
        x = k - (len(c.loops) - 1) / 2
        return x if (c.circular or c.rs) else -x
    for c in graph.courses:
        ids = c.loops
        n = len(ids)
        wc, hc = w[c.index], h[c.index]
        kc = 1.0 / stretch[c.index] ** 1.5           # stretchy stitch patterns give way more easily
        nu = nu_by_course[c.index] if nu_by_course is not None else 1.0
        pairs = list(zip(ids, ids[1:])) + ([(ids[-1], ids[0])] if c.circular and n > 2 else [])
        for a, b in pairs:
            add(a, b, wc, kc, COURSE)
        bend2 = list(zip(ids, ids[2:])) + ([(ids[-2], ids[0]), (ids[-1], ids[1])] if c.circular and n > 4 else [])
        for a, b in bend2:
            add(a, b, 2 * wc, bend, COURSE_BEND)
        # a flat row with increases is wider than its parents' row: the stitches beyond an increase sit
        # a stitch over from their parents (the wales lean), so their wale springs get that slant
        grows = (not c.circular) and any(nkids.get(graph.loops[lid].parents[0], 1) > 1
                                         for lid in ids if len(graph.loops[lid].parents) == 1)
        for k, lid in enumerate(ids):
            par = graph.loops[lid].parents
            m = len(par)
            # a decrease pulls its parent loops through one loop: they are squeezed to SQUEEZE x a stitch
            # width apart, which gathers the round below (this is what makes a decreased crown rise)
            for j, p in enumerate(par):
                off = (j - (m - 1) / 2) * SQUEEZE * wc
                if m == 1 and grows and p in pos_in:
                    pc_, pk = pos_in[p]
                    off = (across(c, k) - across(pc_, pk)) * wc
                add(lid, p, math.hypot(hc, off), 0.9, WALE, nu)
            for pa, pb in zip(par, par[1:]):
                add(pa, pb, SQUEEZE * wc, 0.6, SQUEEZE_K)
            # bending along the wale: loop to grandparent
            if par and graph.loops[par[0]].parents:
                add(lid, graph.loops[par[0]].parents[0], 2 * hc, bend, WALE_BEND)
    # shear: loop to its parent's course neighbours (parents may sit several courses back after short rows)
    for c in graph.courses:
        if c.is_cast_on:
            continue
        grows = (not c.circular) and any(nkids.get(graph.loops[lid].parents[0], 1) > 1
                                         for lid in c.loops if len(graph.loops[lid].parents) == 1)
        for i, lid in enumerate(c.loops):
            par = graph.loops[lid].parents
            if len(par) != 1:
                continue
            pc, k = pos_in[par[0]]
            n = len(pc.loops)
            for dk in (-1, 1):
                kk = k + dk
                if pc.circular and not pc.partial:
                    kk %= n
                elif not (0 <= kk < n):
                    continue
                dx = abs(across(c, i) - across(pc, kk)) if grows else 1.0   # the slant of a widening row
                add(lid, pc.loops[kk], math.hypot(dx * w[c.index], h[c.index]), 0.15, SHEAR)
    # picked-up stitches hang on the edge they were picked up along
    for c in graph.courses:
        if c.picked_from:
            for lid, src in zip(c.loops, c.picked_from):
                if src >= 0:
                    add(lid, src, 0.7 * h[c.index], 0.9, SEAM)
    return (np.array(I), np.array(J), np.array(R, float), np.array(K, float), np.array(T), np.array(NU, float))


def _triangles(graph: StitchGraph, u: np.ndarray) -> np.ndarray:
    """Surface triangles from the stitch structure: each pair of neighbouring loops in a course and
    their parents make a quad; a loop with several parents fans over them. Built from parent links,
    so short rows, held stitches and cast-off edges leave exactly the gaps the fabric has."""
    tris = []
    loops = graph.loops
    for c in graph.courses:
        if c.is_cast_on:
            continue
        ids = c.loops
        n = len(ids)
        pairs = list(zip(ids, ids[1:]))
        if c.circular and n > 2 and not c.partial:
            pairs.append((ids[-1], ids[0]))
        for a_, b_ in pairs:
            pa, pb = loops[a_].parents, loops[b_].parents
            if pa and pb:
                if pa[-1] == pb[0]:                      # kfb: both loops share the parent
                    tris.append((a_, b_, pb[0]))
                else:
                    tris.append((a_, b_, pb[0]))
                    tris.append((a_, pb[0], pa[-1]))
            elif pa:
                tris.append((a_, b_, pa[-1]))
            elif pb:
                tris.append((a_, b_, pb[0]))
        for lid in ids:
            par = loops[lid].parents
            for j in range(len(par) - 1):
                tris.append((lid, par[j + 1], par[j]))
    return np.array(tris, dtype=np.int64) if tris else np.zeros((0, 3), np.int64)


# ---- initial layout ------------------------------------------------------------------------------
def _rodrigues(k: np.ndarray, phi: float) -> np.ndarray:
    """Rotation matrix for angle phi about the unit axis k."""
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(phi) * K + (1 - math.cos(phi)) * (K @ K)


def _fill_gaps(vals: list, circular: bool) -> list:
    """Replace None entries by the mean of the nearest filled neighbours (wrapping round a tube)."""
    n = len(vals)
    if all(v is None for v in vals):
        return vals
    out = list(vals)
    for j, v in enumerate(vals):
        if v is not None:
            continue
        left = right = None
        for k in range(1, n):
            jl, jr = j - k, j + k
            if left is None and (circular or jl >= 0) and vals[jl % n] is not None:
                left = vals[jl % n]
            if right is None and (circular or jr < n) and vals[jr % n] is not None:
                right = vals[jr % n]
            if left is not None and right is not None:
                break
        out[j] = (left + right) / 2 if left is not None and right is not None else (left if right is None else right)
    return out


def _extend_row(vals: list, step: float, default_dir: np.ndarray) -> list:
    """Fill the None entries of a flat row by carrying it on in a straight line, one stitch width apart:
    stitches before the first known one and after the last continue the row outwards (sleeve stitches
    cast on at both ends of the body), and a gap between known stitches is spread evenly across it."""
    known = [j for j, v in enumerate(vals) if v is not None]
    if not known:
        return vals
    out = list(vals)
    a, b = known[0], known[-1]
    if b > a:
        dvec = np.asarray(vals[b]) - np.asarray(vals[a])
        nd = np.linalg.norm(dvec)
        dirn = dvec / nd if nd > 1e-9 else default_dir
    else:
        dirn = default_dir
    for j in range(a):
        out[j] = np.asarray(vals[a]) - (a - j) * step * dirn
    for j in range(b + 1, len(vals)):
        out[j] = np.asarray(vals[b]) + (j - b) * step * dirn
    for k0, k1 in zip(known, known[1:]):
        for j in range(k0 + 1, k1):
            f = (j - k0) / (k1 - k0)
            out[j] = (1 - f) * np.asarray(vals[k0]) + f * np.asarray(vals[k1])
    return out


def _tube_sections(graph: StitchGraph) -> set[str]:
    """Sections knitted flat whose two side edges are seamed together: they are tubes once sewn up."""
    return {sm.closes for sm in graph.seams if sm.closes}


def _initial(graph: StitchGraph, w, h, u, frames: dict | None = None) -> np.ndarray:
    """Starting positions, one row height above the parents. A piece worked in the round is a tube whose
    axis follows the knitting: where short rows or a pick-up make one side of the tube longer than the
    other (a sock heel), the next full round is tilted to sit on its parents and the axis bends away from
    the long side. Flat rows and partial rounds sit directly above their parents, so short rows stack where
    they are worked and the two halves of an opening rise side by side. Pieces lie side by side along x.
    If `frames` is given it receives per-loop tube frames (centre C, axis d, bend-plane normal n, across
    direction a) for flattening a bent tube."""
    N = len(graph.loops)
    P = np.zeros((N, 3))
    Cl = np.zeros((N, 3)); Dl = np.zeros((N, 3)); Nl = np.zeros((N, 3))
    piece_of = {sec.name: sec.piece for sec in graph.sections}
    widths: dict[str, float] = {}
    for c in graph.courses:
        pc = piece_of.get(c.section, "")
        wd = len(c.loops) * w[c.index] * (1 / np.pi if (c.circular or c.section in _tube_sections(graph)) else 1.0)
        widths[pc] = max(widths.get(pc, 0.0), wd)
    xoff: dict[str, float] = {}
    x = 0.0
    for pc, wd in widths.items():
        xoff[pc] = x + wd / 2
        x += wd + 0.5 * max(widths.values())
    for pc in xoff:
        xoff[pc] -= x / 2
    fr: dict[str, dict] = {pc: {"C": np.array([xoff[pc] if len(widths) > 1 else 0.0, 0.0, 0.0]),
                                "e1": np.array([1.0, 0, 0]), "e2": np.array([0, 1.0, 0]),
                                "d": np.array([0, 0, 1.0]), "n": None, "piece": pc} for pc in widths}
    tubes = _tube_sections(graph)
    # stitches that are cast on and put on hold without being worked (sleeve stitches cast on to be knitted
    # in with the body, a centre-neck stitch): they have no place of their own until they are picked up, so
    # they are laid out where the pick-up puts them, beside the stitches they are knitted with
    by_sec: dict[str, list] = {}
    for c in graph.courses:
        by_sec.setdefault(c.section, []).append(c)
    loose: set[int] = set()
    for cs in by_sec.values():
        if len(cs) == 1 and cs[0].is_cast_on and not cs[0].picked_from:
            loose.update(cs[0].loops)
    key_of: dict[int, str] = {}                               # frame key of every loop (piece, or a branch of it)
    branches: list[dict] = []                                 # a thumb, a finger: a tube picked up off another tube
    for c in graph.courses:
        n = len(c.loops)
        if n == 0:
            continue
        pc = piece_of.get(c.section, "")
        # a course continues in the frame most of its parents are in (a thumb stays a thumb)
        keys = [key_of.get(q) for lid in c.loops for q in graph.loops[lid].parents if q in key_of]
        key = max(set(keys), key=keys.count) if keys else pc
        f = fr[key]
        e1, e2, d = f["e1"], f["e2"], f["d"]
        hh = h[c.index]
        ring = c.circular or c.section in tubes            # a seamed flat section is laid out as the tube it becomes
        pp: list = []
        moved_src: list[tuple[int, int]] = []
        for j, lid in enumerate(c.loops):
            par = graph.loops[lid].parents
            src = c.picked_from[j] if c.picked_from else -1
            if par and c.is_cast_on and all(q in loose for q in par):   # held loose stitches taken up
                pp.append(None)
                moved_src += [(j, q) for q in par]
            elif par:
                pp.append(P[par].mean(axis=0))
            elif src >= 0 and src in loose:
                pp.append(None)
                moved_src.append((j, src))
            elif src >= 0:
                pp.append(P[src].copy())
            else:
                pp.append(None)
        has = any(v is not None for v in pp)
        if has and moved_src and not ring:
            pp = _extend_row(pp, w[c.index], -e1)
            for j, src in moved_src:                             # the loose cast-on sits just below its pick-up
                P[src] = pp[j] - hh * d
        if has:
            pp = _fill_gaps(pp, c.circular)
            PP = np.array(pp)
        fresh = False
        if ring and not c.partial and has and c.picked_from:
            # a round picked up around an opening in the side of a tube (a thumb): it does not go round this
            # axis at all, so it gets a tube of its own, pointing away from the parent tube
            r_new = max(n * w[c.index] / (2 * np.pi), 0.5)
            Cp0 = f["C"] + float((PP.mean(axis=0) - f["C"]) @ d) * d
            lat = PP.mean(axis=0) - Cp0
            if np.linalg.norm(lat) > r_new:
                if f["n"] is None:                               # an unbent tube lies flat with the thumb at a fold
                    nn = np.cross(d, lat)
                    f["n"] = nn / np.linalg.norm(nn)
                n_tab = f["n"]
                rad = lat - float(lat @ n_tab) * n_tab           # sideways, in the plane the piece lies in
                if np.linalg.norm(rad) < 1e-6:
                    rad = np.cross(n_tab, d)
                rad /= np.linalg.norm(rad)
                d2 = rad + 0.8 * d                               # a thumb points out and up
                d2 /= np.linalg.norm(d2)
                e1b = np.cross(n_tab, d2); e1b /= np.linalg.norm(e1b)
                e2b = np.cross(d2, e1b)
                key = f"{key}#{len(branches)}"
                f = fr[key] = {"C": PP.mean(axis=0) - hh * d2, "e1": e1b, "e2": e2b, "d": d2, "n": n_tab, "piece": pc}
                e1, e2, d = e1b, e2b, d2
                branches.append({"key": key, "ring": list(c.loops),
                                 "parents": [q for q in c.picked_from if q >= 0]})
                fresh = True
        for lid in c.loops:
            key_of[lid] = key
        if ring and not c.partial:
            r = max(n * w[c.index] / (2 * np.pi), 0.5)
            th = -2 * np.pi * u[c.loops]                         # knitting runs right-to-left seen from outside
            if not has:                                          # the cast-on round
                C = f["C"].copy()
            else:
                # the axis keeps its lateral position; only its height comes from the parents
                Cp = f["C"] + float((PP.mean(axis=0) - f["C"]) @ d) * d
                rel = PP - Cp
                # turn the round so it sits over its parents' angular positions (matters after a pick-up)
                ang = np.arctan2(rel @ e2, rel @ e1)
                dth = ang - th
                off = math.atan2(np.sin(dth).mean(), np.cos(dth).mean())
                th = th + off
                t = rel @ d                                      # parents' heights along the axis
                X = np.column_stack([np.cos(th), np.sin(th), np.ones(n)])
                coef = np.linalg.lstsq(X, t, rcond=None)[0]
                A = math.hypot(coef[0], coef[1])
                if fresh:                                        # the base of a branch: no tilt to read yet
                    resid = np.zeros(n)
                elif A > 0.1 * r and A > 2 * hh:                 # one side is really longer: bend the axis
                    high = (coef[0] * e1 + coef[1] * e2) / A     # direction of the long side
                    low = -high
                    # a round tilted by phi spans 2 r sin(phi) in height: take the angle from the parents'
                    # height range (the sinusoid only gives the direction; it underestimates a step)
                    phi = math.asin(min(float(t.max() - t.min()) / (2 * r), 1.0))
                    k = np.cross(d, low)
                    kn = np.linalg.norm(k)
                    if kn > 1e-9:
                        R = _rodrigues(k / kn, phi)              # the axis bends away from the long side
                        e1, e2, d = R @ e1, R @ e2, R @ d
                        f["e1"], f["e2"], f["d"] = e1, e2, d
                        if f["n"] is None:
                            f["n"] = k / kn
                    resid = t - X @ coef
                elif not fresh:
                    resid = t - t.mean()
                C = Cp + (hh + max(float(resid.max()), 0.0)) * d
            P[c.loops] = C + r * (np.cos(th)[:, None] * e1 + np.sin(th)[:, None] * e2)
            f["C"] = C
        elif has:                                                # partial rounds, flat rows, pick-ups
            Q = PP + hh * d
            if c.is_cast_on and not c.partial:
                # a row that knits several held groups together joins them: close the gaps between them
                # (two fronts and a centre stitch become one row), keeping the row centred where it was
                mean0 = Q.mean(axis=0)
                step = Q[1:] - Q[:-1]
                gap = np.linalg.norm(step, axis=1)
                wide = gap > 3 * w[c.index]
                if wide.any():
                    shrink = np.zeros_like(step)
                    shrink[wide] = step[wide] * (1 - w[c.index] / gap[wide])[:, None]
                    Q[1:] -= np.cumsum(shrink, axis=0)
                    Q += mean0 - Q.mean(axis=0)
            if not c.partial and not c.picked_from and n > 2:
                # a flat row that increased is wider than its parents: spread it to its own width along
                # its direction (new stitches would otherwise sit bunched on their neighbours)
                mean0 = Q.mean(axis=0)
                ax_ = Q[-1] - Q[0]
                na = np.linalg.norm(ax_)
                if na > 1e-9:
                    ax_ /= na
                    s_ = (Q - mean0) @ ax_
                    want = (n - 1) * w[c.index]
                    have = float(s_.max() - s_.min())
                    if 1e-9 < have < 0.85 * want:
                        Q += ((want / have - 1) * s_)[:, None] * ax_
            if not c.partial:                                    # a full row is level with its highest parent
                sl = (Q - f["C"]) @ d
                Q = Q + (sl.max() - sl)[:, None] * d
            P[c.loops] = Q
        else:                                                    # a flat cast-on: spread over its width
            width = n * w[c.index]
            P[c.loops] = f["C"] - ((u[c.loops] - 0.5) * width)[:, None] * e1   # viewer at +y: u grows to viewer's left
        Cl[c.loops] = f["C"]; Dl[c.loops] = d
    if frames is not None:
        for i in range(N):
            nn = fr[key_of.get(i, piece_of.get(graph.loops[i].section, ""))]["n"]
            Nl[i] = nn if nn is not None else np.array([0, 1.0, 0])
        for b in branches:
            b["loops"] = [i for i in range(N) if key_of.get(i) == b["key"]]
        frames["branches"] = branches
        Al = np.cross(Nl, Dl)
        norm = np.linalg.norm(Al, axis=1, keepdims=True)
        bad = norm[:, 0] < 1e-9
        Al[bad] = np.array([1.0, 0, 0])
        Al[~bad] /= norm[~bad]
        frames.update({"C": Cl, "d": Dl, "n": Nl, "a": Al})
    return P


def _fold(graph: StitchGraph, P: np.ndarray, yarn_d: float) -> np.ndarray:
    """Fold every 'folded' section in half: its first half is turned up outside the second half.
    Returns a mask of the loops that now show their wrong side outwards."""
    flipped = np.zeros(len(P), bool)
    for s in graph.sections:
        if not s.folded or s.last_course < s.first_course:
            continue
        ids = [lid for c in graph.courses[s.first_course:s.last_course + 1] for lid in c.loops]
        z0 = min(P[i, 2] for i in ids)
        z1 = max(P[i, 2] for i in ids)
        zf = (z0 + z1) / 2
        for i in ids:
            if P[i, 2] < zf:
                x, y, z = P[i]
                r = math.hypot(x, y)
                if r > 1e-9:
                    k = (r + 1.6 * yarn_d) / r          # outer layer sits one fabric thickness out (rib is thick)
                    P[i, 0], P[i, 1] = x * k, y * k
                P[i, 2] = 2 * zf - z
                flipped[i] = True
        # everything is now at or above zf; shift the whole piece down so the fold sits at z = 0
    P[:, 2] -= P[:, 2].min()
    return flipped


# ---- solver --------------------------------------------------------------------------------------
def _relax(P, S, iters=1500, fixed_z=None, collide=None, gather=None, gravity=0.0, omega=1.0,
           compression=COMPRESSION):
    """Position-based Jacobi relaxation.

    Course and shear springs are soft in compression (COMPRESSION x tension stiffness) until the loops
    jam at JAM x rest width: knitted fabric gathers easily but resists stretching. Wale springs have their
    rest length reduced where the fabric is stretched widthwise (Poisson coupling: Munden 1959 Fig. 1
    found the stitch density nearly constant under strain), with exponent nu per section: 1 for plain
    fabrics, small for rib, which unfolds instead of thinning."""
    I, J, R0, K0, kind, nu = S
    N = len(P)
    deg = np.bincount(np.concatenate([I, J]), minlength=N).astype(float)
    deg[deg == 0] = 1
    soft = (kind == COURSE) | (kind == SHEAR) | (kind == COURSE_BEND)   # in-plane compression is nearly free
    is_course = kind == COURSE
    wale = ((kind == WALE) | (kind == WALE_BEND)) & (nu > 0)
    cdeg = np.bincount(np.concatenate([I[is_course], J[is_course]]), minlength=N).astype(float)
    cdeg[cdeg == 0] = 1
    R = R0.copy()
    for it in range(iters):
        d = P[J] - P[I]
        L = np.linalg.norm(d, axis=1)
        L[L < 1e-9] = 1e-9
        if it % 4 == 0 and wale.any():
            # widthwise stretch per loop -> shorter rows where the fabric is pulled wide
            sc = L[is_course] / R0[is_course]
            sn = (np.bincount(I[is_course], sc, minlength=N) + np.bincount(J[is_course], sc, minlength=N)) / cdeg
            sn[cdeg == 1] = 1.0
            sw = 0.5 * (sn[I[wale]] + sn[J[wale]])
            R[wale] = R0[wale] * np.clip(sw, POISSON_LO, 1.6) ** (-nu[wale])
        K = K0.copy()
        comp = soft & (L < R)
        K[comp] *= compression
        K[soft & (L < JAM * R)] = K0[soft & (L < JAM * R)]
        corr = (K * (L - R) / L / 2.0)[:, None] * d
        acc = np.zeros_like(P)
        for ax in range(3):
            acc[:, ax] += np.bincount(I, corr[:, ax], minlength=N)
            acc[:, ax] -= np.bincount(J, corr[:, ax], minlength=N)
        P += omega * acc / deg[:, None] * 2.0
        if gravity:
            P[:, 2] -= gravity
        if gather is not None:
            ids, rg = gather
            cen = P[ids].mean(axis=0)
            v = P[ids] - cen
            dist = np.linalg.norm(v, axis=1)
            over = dist > rg
            P[ids[over]] = cen + v[over] * ((rg + 0.5 * (dist[over] - rg)) / dist[over])[:, None]
        if collide is not None:
            collide(P, it / iters)
        if fixed_z is not None:
            ids, zs = fixed_z
            P[ids, 2] = zs
    return P


def _edge_loops(graph) -> np.ndarray:
    """Loops on an open edge of the fabric: cast on, or never worked into (bound off, or left live)."""
    n = len(graph.loops)
    kids = np.zeros(n, int)
    for l in graph.loops:
        for p in l.parents:
            kids[p] += 1
    return np.array([len(l.parents) == 0 or kids[l.id] == 0 for l in graph.loops])


def _branch_group(frames: dict, n: int) -> np.ndarray:
    """0 for the main tube, k for the loops of branch k (a thumb, a finger)."""
    grp = np.zeros(n, int)
    for k, b in enumerate(frames.get("branches", []), start=1):
        grp[b["loops"]] = k
    return grp


def _inflate(F: np.ndarray, S, iters: int, gather=None, fullness: float = 0.5, group=None, course=None,
             parent_of=None, circular=None, edge=None) -> np.ndarray:
    """A 'worn' pose for any piece from its lying-flat pose: the two layers are pushed apart by a body
    inside, whose cross-section at every point is an ellipse as wide as the fabric is there and
    `fullness` times as thick (capped by the fabric's height at that x, so a sleeve is as thick as a sleeve
    and a body as a body). A hand, a foot, a torso and an arm all come out this way without a model of
    each. Own method; the springs then settle the fabric round it."""
    F0 = F.copy()
    x, y, z = F0[:, 0], F0[:, 1], F0[:, 2]
    # which layer a loop is on: the sign of its thickness coordinate, smoothed over its neighbours in the
    # fabric so that loops lying near the middle (a fold, a pick-up row) go with the layer around them
    I, J = S[0], S[1]
    fabric = (S[4] == COURSE) | (S[4] == WALE)
    Ii, Jj = I[fabric], J[fabric]
    deg = np.bincount(np.concatenate([Ii, Jj]), minlength=len(F0)).astype(float)
    deg[deg == 0] = 1
    ys = y.copy()
    for _ in range(6):
        nb = (np.bincount(Ii, ys[Jj], minlength=len(F0)) + np.bincount(Jj, ys[Ii], minlength=len(F0))) / deg
        ys = 0.5 * (ys + nb)
    side = np.where(ys >= 0, 1.0, -1.0)
    # on a fold the smoothed sign is near zero and can differ from the loop's parent's, which would push
    # the loop through the fabric: there, a loop goes with the wale it hangs from
    if parent_of is not None:
        unsure = np.abs(ys) < 0.5 * float(np.median(np.abs(y)))
        for i in np.where(unsure & (parent_of >= 0))[0]:    # ids are in knitting order: parents first
            side[i] = side[parent_of[i]]
    # the separate things on the table (the two mittens of a pair) each get a body of their own:
    # connected components of the springs (seams included)
    parent = np.arange(len(F0))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i_, j_ in zip(I.tolist(), J.tolist()):
        ri, rj = find(i_), find(j_)
        if ri != rj:
            parent[ri] = rj
    comp = np.array([find(i) for i in range(len(F0))])
    if group is not None:                                 # a thumb, a finger: a body of its own
        comp = comp * (int(group.max()) + 1) + group
    binx = 8.0                                            # mm
    gap = 25.0                                            # a gap wider than this splits a row into runs
    N = len(F0)
    if course is None:
        course = np.zeros(N, int)
    # the fabric's extent through each loop up the table (runs of loops in x-bins, split at gaps) and
    # across it (runs in z-bins): the length of the tube a row belongs to, and a cap on the thickness,
    # so that a sleeve is as thick as a sleeve and a body as a body
    if edge is None:
        edge = np.zeros(N, bool)
    seamed = np.zeros(N, bool)
    seamed[np.concatenate([I[S[4] == SEAM], J[S[4] == SEAM]])] = True
    free = edge & ~seamed

    def extents(along_, across_):
        c_ = np.zeros(N); h_ = np.zeros(N); olo = np.zeros(N, bool); ohi = np.zeros(N, bool)
        bins = np.floor(across_ / binx).astype(int)
        for key_ in set(zip(comp.tolist(), bins.tolist())):
            ids_ = np.where((comp == key_[0]) & (bins == key_[1]))[0]
            order_ = ids_[np.argsort(along_[ids_])]
            cuts_ = np.where(np.diff(along_[order_]) > gap)[0] + 1
            for run_ in np.split(order_, cuts_):
                lo_, hi_ = along_[run_].min(), along_[run_].max()
                c_[run_] = 0.5 * (lo_ + hi_); h_[run_] = 0.5 * (hi_ - lo_)
                # an end is open (a hem, a cuff: cast on or bound off, and not sewn) or closed (a fold,
                # a shoulder seam): an edge row among the last few rows makes it open
                olo[run_] = free[run_[along_[run_] < lo_ + binx]].mean() > 0.2
                ohi[run_] = free[run_[along_[run_] > hi_ - binx]].mean() > 0.2
        return c_, h_, olo, ohi
    cz, hv, zlo, zhi = extents(z, x)                      # up the table
    cx, hh, xlo, xhi = extents(x, z)                      # across it
    # loops of the other layer close by: there the fabric is a tube (or sewn into one) and its edge is a fold
    cell = {}
    gx, gz = np.floor(x / 10.0).astype(int), np.floor(z / 10.0).astype(int)
    for i_, (cx_, cz_, sd) in enumerate(zip(gx.tolist(), gz.tolist(), side.tolist())):
        cell.setdefault((comp[i_], cx_, cz_), set()).add(sd)

    def other_layer_near(i_):
        for dx_ in (-1, 0, 1):
            for dz_ in (-1, 0, 1):
                if -side[i_] in cell.get((comp[i_], gx[i_] + dx_, gz[i_] + dz_), ()):
                    return True
        return False
    # a course is a cross-section of the piece: the body's section there is a stadium (a rectangle with
    # round ends) along the course's own direction in the plane of the table, of half-thickness b and a
    # perimeter equal to the fabric's: half-width a_b = a - (pi/2 - 1) b. The loops beyond the round
    # ends are free, so the fabric can wrap round the sides without tearing (the push is only through
    # the thickness, so a body as wide as the fabric would pull the side folds apart). Taking each
    # course on its own, a leg and a foot, a hand and a thumb, a body and its sleeves each get a body
    # of their own, whichever way they lie. A row longer than the piece it crosses is knitted sideways
    # (a sleeve worked on from the shoulder): there the section is taken across the row instead.
    D = np.zeros((N, 2)); C = np.zeros((N, 2)); a = np.zeros(N); b = np.zeros(N)
    open_lo = np.zeros(N, bool); open_hi = np.zeros(N, bool)
    A2 = np.zeros(N); O2 = np.zeros(N); open2_lo = np.zeros(N, bool); open2_hi = np.zeros(N, bool)
    if circular is None:
        circular = np.ones(N, bool)
    XZ = F0[:, [0, 2]]
    key = comp * (int(course.max()) + 1) + course
    for k in np.unique(key):
        ids = np.where(key == k)[0]
        if len(ids) < 3:
            continue
        pts = XZ[ids]
        mean = pts.mean(axis=0)
        cov = np.cov((pts - mean).T)
        w_, v_ = np.linalg.eigh(cov)
        d = v_[:, -1]
        horizontal = abs(d[0]) >= abs(d[1])
        hp, cp = (hv, cz) if horizontal else (hh, cx)     # the piece's extent across this row
        plo, phi = (zlo, zhi) if horizontal else (xlo, xhi)
        t = (pts - mean) @ d
        order = ids[np.argsort(t)]
        ts = np.sort(t)
        # a row is split into runs at a gap, and where the piece's extent across it jumps (a sleeve
        # knitted on to the body in the same row): each run is a tube of its own
        h1, h2 = hp[order[:-1]], hp[order[1:]]
        jump = np.abs(h1 - h2) > 0.5 * np.maximum(h1, h2)
        cuts = np.where((np.diff(ts) > gap) | jump)[0] + 1
        runs_ = list(zip(np.split(order, cuts), np.split(ts, cuts)))
        ci = 1 if horizontal else 0                       # the coordinate across the row
        A2[ids] = hp[ids]; O2[ids] = XZ[ids, ci] - cp[ids]
        open2_lo[ids] = plo[ids]; open2_hi[ids] = phi[ids]
        for r_, (run, trun) in enumerate(runs_):
            lo, hi = trun.min(), trun.max()
            half = 0.5 * (hi - lo)
            across = float(np.median(hp[run]))
            if half <= across:                            # the row is the section
                D[run] = d
                C[run] = mean + d * 0.5 * (lo + hi)
                a[run] = half
                b[run] = max(fullness * half, 1.0)
                # the end of a run is rounded where the fabric turns round there (a fold of a tube, a
                # seam); it is open (the body goes straight out) at a free selvedge or where another
                # run follows
                flat_row = not circular[run[0]]
                open_lo[run] = flat_row and not seamed[run[0]] and not other_layer_near(run[0])
                open_hi[run] = flat_row and not seamed[run[-1]] and not other_layer_near(run[-1])
            else:                                         # knitted sideways: the section is across the row
                dp = np.array([-d[1], d[0]])
                sg = 1.0 if dp[ci] >= 0 else -1.0
                off = (XZ[run, ci] - cp[run]) * sg        # so that (XZ - C) . dp is the offset from the centre
                D[run] = dp
                C[run] = XZ[run] - dp[None, :] * off[:, None]
                a[run] = hp[run]
                b[run] = np.maximum(fullness * hp[run], 1.0)
    b = np.minimum(b, a / (np.pi / 2))                    # at most a round tube
    ab = a - (np.pi / 2 - 1) * b
    b2 = np.minimum(b, A2 / (np.pi / 2))                  # the section across the row: the same thickness,
    ab2 = A2 - (np.pi / 2 - 1) * b2                       # rounded at a closed end (a shoulder, a toe)

    def collide(Q, t):
        g = 0.3 + 0.7 * min(1.0, t / 0.6)                # the body grows into the piece
        off = np.einsum("ij,ij->i", Q[:, [0, 2]] - C, D)
        dx = np.abs(off)
        bg, abg = g * b, ab - (1 - g) * b                 # the body at this stage of its growth
        straight = np.where(off < 0, open_lo, open_hi)   # an open end: the body goes straight out
        flat_part = (dx <= abg - bg) | (straight & (dx <= a))
        # the thickness allowed by the section across the row
        d2 = np.abs(O2)
        bg2, abg2 = g * b2, ab2 - (1 - g) * b2
        straight2 = np.where(O2 < 0, open2_lo, open2_hi)
        e2 = d2 - (abg2 - bg2)
        cap = np.where((d2 <= abg2 - bg2) | straight2, bg2, np.sqrt(np.maximum(bg2 * bg2 - e2 * e2, 0.0)))
        push = flat_part & (np.abs(Q[:, 1]) < np.minimum(bg, cap))
        Q[push, 1] = side[push] * np.minimum(bg, cap)[push]
        # the round ends: push the loop out of the circle radially, so that a row can slide round the
        # end instead of tearing where its loops change layer at the fold
        e = dx - (abg - bg)
        r = np.sqrt(e * e + Q[:, 1] ** 2)
        en = ~flat_part & ~straight & (dx < abg) & (r < bg) & (bg > 0) & (cap >= bg)
        if en.any():
            sc = bg[en] / np.maximum(r[en], 1e-6)
            tiny = r[en] < 0.05 * bg[en]
            ynew = Q[en, 1] * sc
            ynew[tiny] = side[en][tiny] * bg[en][tiny]
            enew = e[en] * sc
            enew[tiny] = 0.0
            Q[en, 1] = ynew
            newoff = np.sign(off[en]) * (abg[en] - bg[en] + enew)
            Q[np.ix_(en, [0, 2])] = C[en] + D[en] * newoff[:, None]
    return _relax(F0, S, iters=iters, collide=collide, gather=gather, compression=0.3)


def relaxation_error(P, S) -> dict:
    """RMS relative edge-length error of the course and wale springs (Gray et al. 2024, Eq. 1)."""
    I, J, R, K, kind, nu = S
    L = np.linalg.norm(P[J] - P[I], axis=1)
    out = {}
    for name, m in (("course", kind == COURSE), ("wale", kind == WALE)):
        e = L[m] / R[m] - 1
        out[name + "_rms"] = float(np.sqrt(np.mean(e * e)))
        out[name + "_p95_abs"] = float(np.percentile(np.abs(e), 95))
    return out


def _stadium(P: np.ndarray, t: float, frames: dict | None = None, mask=None) -> np.ndarray:
    """Flatten a tube: every loop keeps its height and its arc-length position around the tube, mapped
    onto a stadium of half-thickness t with the same perimeter (two flat faces joined by semicircles).
    With `frames` (from _initial) the tube may be bent: each loop is flattened in the frame of its own
    round, the folds lie in the bend plane, and the result is turned so that plane is y = 0."""
    if frames is not None:
        idx = np.arange(len(P)) if mask is None else np.flatnonzero(mask)
        C, d, nrm, a = (frames[k][idx] for k in ("C", "d", "n", "a"))
        rel = P[idx] - C
        local = np.column_stack([np.sum(rel * a, 1), np.sum(rel * nrm, 1), np.sum(rel * d, 1)])
        L = _stadium(local, t)
        out = C + L[:, 2:3] * d + L[:, 0:1] * a + L[:, 1:2] * nrm
        Q = P.copy()
        Q[idx] = out
        # a branch (a thumb) was flattened about its own axis: move it so its base ring sits on the flattened
        # opening it was picked up around
        inset = set(idx.tolist())
        for b in frames.get("branches", []):
            if b["loops"] and b["loops"][0] in inset and b["parents"]:
                shift = Q[b["parents"]].mean(axis=0) - Q[b["ring"]].mean(axis=0)
                Q[b["loops"]] += shift
        # turn the piece so its bend plane is y = 0 (the table), keeping the first round's axis
        n0 = nrm[0]
        y = np.array([0, 1.0, 0])
        k = np.cross(n0, y)
        kn = np.linalg.norm(k)
        if kn > 1e-9:
            R = _rodrigues(k / kn, math.atan2(kn, float(n0 @ y)))
            c0 = Q[idx].mean(axis=0)
            Q[idx] = (Q[idx] - c0) @ R.T + c0
        Q[idx, 1] -= Q[idx, 1].mean()                     # the table is y = 0: the two faces at +t and -t
        return Q
    Q = P.copy()
    r = np.hypot(P[:, 0], P[:, 1])
    th = np.arctan2(P[:, 1], P[:, 0])
    C = 2 * np.pi * r
    Lw = np.maximum(C / 2 - np.pi * t, 0.0)          # straight run on each face
    s = r * th                                        # arc length from +x, in (-C/2, C/2]: 0 = middle of the right arc
    a = np.abs(s)
    sg = np.sign(s)
    sg[sg == 0] = 1
    x = np.empty_like(a)
    y = np.empty_like(a)
    arc = a <= np.pi * t / 2                          # on the right semicircle
    phi = a[arc] / t
    x[arc] = Lw[arc] / 2 + t * np.cos(phi)
    y[arc] = sg[arc] * t * np.sin(phi)
    face = (~arc) & (a <= np.pi * t / 2 + Lw)         # on a face
    x[face] = Lw[face] / 2 - (a[face] - np.pi * t / 2)
    y[face] = sg[face] * t
    rest = ~(arc | face)                              # on the left semicircle
    phi = (a[rest] - np.pi * t / 2 - Lw[rest]) / t
    x[rest] = -Lw[rest] / 2 - t * np.sin(phi)
    y[rest] = sg[rest] * t * np.cos(phi)
    Q[:, 0] = x
    Q[:, 1] = y
    return Q


def _same_way(a: list[int], b: list[int], Q: np.ndarray | None) -> list[int]:
    """The partner edge b, turned round if it runs the other way from a in the layout Q: two edges sewn
    together must run alongside each other, whichever way the rows were knitted. (A pattern may still say
    `reversed`; this makes the result the same either way.)"""
    if Q is None or len(a) < 2 or len(b) < 2:
        return b
    da = Q[a[-1], [0, 2]] - Q[a[0], [0, 2]]
    db = Q[b[-1], [0, 2]] - Q[b[0], [0, 2]]
    return b[::-1] if float(da @ db) < 0 else b


def _resample_pairs(a: list[int], b: list[int], Q: np.ndarray | None = None) -> list[tuple[int, int]]:
    b = _same_way(a, b, Q)
    m = max(len(a), len(b))
    out = []
    for k in range(m):
        ia = a[min(len(a) - 1, int(round(k * (len(a) - 1) / max(m - 1, 1))))]
        ib = b[min(len(b) - 1, int(round(k * (len(b) - 1) / max(m - 1, 1))))]
        if ia != ib:
            out.append((ia, ib))
    return out


def _seam_pairs(graph: StitchGraph, Q: np.ndarray) -> list[tuple[int, int]]:
    """Which loop is sewn to which, given the flat layout Q. An edge that runs across a fold (the top of
    a folded sleeve) is a U: each half is matched to the whole partner edge, the second half backwards."""
    def halves(e):
        ys = Q[e, 1]
        if (ys > 0).any() and (ys < 0).any():
            first_sign = 1 if ys[0] >= 0 else -1
            h1 = [i for i in e if (Q[i, 1] >= 0) == (first_sign > 0)]
            h2 = [i for i in e if (Q[i, 1] >= 0) != (first_sign > 0)]
            return [h1, h2]
        return [list(e)]
    pairs = []
    for sm in graph.seams:
        if not sm.a or not sm.b:
            continue
        A, B = halves(sm.a), halves(sm.b)
        if len(A) == 2 and len(B) == 1:
            pairs += _resample_pairs(A[0], B[0], Q) + _resample_pairs(A[1], B[0][::-1], Q)
        elif len(B) == 2 and len(A) == 1:
            pairs += _resample_pairs(A[0], B[0], Q) + _resample_pairs(A[0][::-1], B[1], Q)
        else:
            for x, y in zip(A, B):
                pairs += _resample_pairs(x, y, Q)
    for c in graph.courses:
        if c.picked_from:
            pairs.extend((lid, src) for lid, src in zip(c.loops, c.picked_from) if src >= 0)
    return pairs


def _seam_springs(S, pairs, rest: float):
    I, J, R, K, T, NU = S
    if not pairs:
        return S
    pi = np.array([a for a, b in pairs]); pj = np.array([b for a, b in pairs])
    return (np.concatenate([I, pi]), np.concatenate([J, pj]), np.concatenate([R, np.full(len(pi), rest)]),
            np.concatenate([K, np.full(len(pi), 0.9)]), np.concatenate([T, np.full(len(pi), SEAM)]),
            np.concatenate([NU, np.zeros(len(pi))]))


def _flat_pieces(graph: StitchGraph, P: np.ndarray, t: float, frames: dict | None = None) -> np.ndarray:
    """Lay a multi-piece garment flat on a table, as it is sewn up: pieces joined by seams go on opposite
    layers (front face up, back face down and mirrored), a piece seamed to itself (a sleeve) is folded in
    half, and each piece is moved so its seams line up. Own model; the relaxation then pulls the seams shut."""
    loops = graph.loops
    piece_of = {sec.name: sec.piece for sec in graph.sections}
    lp_piece = np.array([piece_of.get(lp.section, "") for lp in loops])
    pieces = list(dict.fromkeys(lp_piece.tolist()))
    # seam graph between pieces
    adj: dict[str, set[str]] = {pc: set() for pc in pieces}
    self_seamed: set[str] = set()
    for sm in graph.seams:
        if not sm.a or not sm.b:
            continue
        pa, pb = lp_piece[sm.a[0]], lp_piece[sm.b[0]]
        if pa == pb:
            self_seamed.add(pa)
        else:
            adj[pa].add(pb); adj[pb].add(pa)
    # the front (if there is one) lies face up; layers alternate across seams
    anchor = next((pc for pc in pieces if pc.lower() == "front"),
                  next((pc for pc in pieces if "front" in pc.lower()), pieces[0]))
    order = [anchor] + [pc for pc in pieces if pc != anchor]
    layer = {}
    for start in order:
        if start in layer:
            continue
        layer[start] = 1
        stack = [start]
        while stack:
            u_ = stack.pop()
            for v_ in adj[u_]:
                if v_ not in layer:
                    layer[v_] = -layer[u_]
                    stack.append(v_)
    Q = P.copy()
    for pc in pieces:
        m = lp_piece == pc
        xs = Q[m, 0]
        cx = xs.mean()
        tubes = _tube_sections(graph)
        circ_frac = np.mean([graph.courses[lp.course].circular or lp.section in tubes
                             for lp in loops if piece_of.get(lp.section, "") == pc])
        if circ_frac > 0.5 and frames is not None:   # a tube, bent or not (a sock with a flat heel flap is still one)
            Q = _stadium(Q, t, frames, m)
        elif circ_frac > 0.5:
            sub = Q[m].copy()
            sub[:, 0] -= cx
            sub = _stadium(sub, t)
            sub[:, 0] += cx
            Q[m] = sub
        elif pc in self_seamed:                      # fold in half: the two side edges meet
            half = (xs.max() - xs.min()) / 4
            Q[m, 1] = np.where(xs > cx, t, -t)
            Q[m, 0] = np.abs(xs - cx) - half + cx
        else:
            Q[m, 1] = t * layer[pc]
            if layer[pc] < 0:
                Q[m, 0] = 2 * cx - xs                # face down: mirrored
    # slide and turn pieces so their seams line up
    pairs = _seam_pairs(graph, Q)
    # stitches knitted straight on from another piece (fronts worked on from the back over the shoulder):
    # the two pieces stay joined there, so those stitches count as join points too
    cont = [(lid, lp.parents[0]) for lid, lp in enumerate(loops)
            if lp.parents and lp_piece[lp.parents[0]] != lp_piece[lid]]
    knitted_on = {lp_piece[a] for a, b in cont} | {lp_piece[b] for a, b in cont}
    pairs = pairs + cont
    if pairs:
        I = np.array([a for a, b in pairs]); J = np.array([b for a, b in pairs])
        # pieces joined by pick-ups count as neighbours too, for the placing order
        for a_, b_ in pairs:
            pa, pb = lp_piece[a_], lp_piece[b_]
            if pa != pb:
                adj[pa].add(pb); adj[pb].add(pa)
        bfs, seen = [anchor], {anchor}
        for u_ in bfs:
            for v_ in sorted(adj[u_]):
                if v_ not in seen:
                    seen.add(v_); bfs.append(v_)
        bfs += [pc for pc in order if pc not in seen]

        def fit(pc, against):
            m = lp_piece == pc
            ok_i = np.isin(lp_piece[J], against); ok_j = np.isin(lp_piece[I], against)
            mi = (lp_piece[I] == pc) & ok_i
            mj = (lp_piece[J] == pc) & ok_j
            if not (mi.any() or mj.any()):
                return
            X = np.concatenate([Q[I[mi]], Q[J[mj]]])[:, [0, 2]]      # this piece's seam points
            Y = np.concatenate([Q[J[mi]], Q[I[mj]]])[:, [0, 2]]      # where they should be
            cx, cy = X.mean(axis=0), Y.mean(axis=0)
            H = (X - cx).T @ (Y - cy)
            U, _, Vt = np.linalg.svd(H)
            d = np.sign(np.linalg.det(U @ Vt)) or 1.0
            R = U @ np.diag([1.0, d]) @ Vt                           # best rotation (no mirror)
            pts = Q[m][:, [0, 2]]
            partners = set(lp_piece[J[mi]].tolist()) | set(lp_piece[I[mj]].tolist())
            others = Q[np.isin(lp_piece, list(partners))][:, [0, 2]]     # the pieces it is sewn to
            lo, hi = others.min(axis=0), others.max(axis=0)
            best, best_over = None, None
            # a sewn-in sleeve can point in or out: take the one lying clear. Not for a piece knitted on
            # from another or lying on the other layer from it (a front over a back): it belongs on top.
            flips = (R, -R) if pc in self_seamed or (pc not in knitted_on and
                                                     all(layer.get(p) == layer.get(pc) for p in partners)) else (R,)
            for RR in flips:
                moved = (pts - cx) @ RR + cy
                over = np.mean(np.all((moved > lo) & (moved < hi), axis=1))
                if best is None or over < best_over - 0.3:   # only a clear win overrides the best fit
                    best, best_over = moved, over
            Q[m, 0] = best[:, 0]
            Q[m, 2] = best[:, 1]

        # each piece is placed against the pieces before it in seam order (a tree: a sleeve follows the
        # body, never the other way round), repeated so later placements settle
        for _ in range(8):
            for k, pc in enumerate(bfs[1:], start=1):
                fit(pc, bfs[:k])
    # the right way up: a garment lies on the table with its widest part (sleeves, shoulders) in the upper
    # half. A front knitted downwards from the shoulders would otherwise put the hem at the top. Turning
    # half a circle within the table plane keeps the front face up.
    if pairs and len(pieces) > 1:
        rows = [c for c in graph.courses if len(c.loops) > 2 and not (c.is_cast_on and not c.picked_from
                and not any(loops[i].parents for i in c.loops))]
        spans = np.array([float(np.ptp(Q[c.loops, 0])) for c in rows]) if rows else np.zeros(0)
        if len(spans) and spans.max() > 1.5 * float(np.median(spans)):   # a yoke, a shoulder row: clearly the widest
            widest = rows[int(spans.argmax())]
            z = Q[:, 2]; zmid = 0.5 * (z.min() + z.max())
            if float(Q[widest.loops, 2].mean()) < zmid:
                cx0 = 0.5 * (Q[:, 0].min() + Q[:, 0].max())
                Q[:, 0] = 2 * cx0 - Q[:, 0]
                Q[:, 2] = 2 * zmid - Q[:, 2]
    # pieces that are not joined to each other (the two mittens of a pair, two socks) lie side by side on
    # the table without overlapping, whatever sticks out of them (a thumb)
    comp: dict[str, int] = {}
    for pc in pieces:
        if pc in comp:
            continue
        stack = [pc]; comp[pc] = len(comp)
        while stack:
            u_ = stack.pop()
            for v_ in adj[u_]:
                if v_ not in comp:
                    comp[v_] = comp[pc]; stack.append(v_)
    groups = sorted(set(comp.values()))
    if len(groups) > 1:
        gap = 0.08 * float(Q[:, 0].max() - Q[:, 0].min()) / len(groups) + 10.0
        x = None
        for gi in groups:
            m = np.isin(lp_piece, [pc for pc in pieces if comp[pc] == gi])
            lo, hi = Q[m, 0].min(), Q[m, 0].max()
            if x is not None and lo < x + gap:
                Q[m, 0] += (x + gap) - lo
                hi += (x + gap) - lo
            x = hi
    return Q


def all_circ(graph: StitchGraph) -> bool:
    return all(c.circular for c in graph.courses)


def build_shape(graph: StitchGraph, dims: Dimensions, head_circ_mm: float | None = None,
                iters: int = 1500, bend: float = 0.2, gravity: float = 0.003) -> Shape:
    w, h, stretch = _section_sizes(graph, dims)
    u = _u_param(graph)
    sd = {x.name: x for x in dims.sections}
    nu_by_course = np.array([0.3 if (sd.get(c.section) and "rib" in sd[c.section].kind) else 1.0
                             for c in graph.courses])
    S = _springs(graph, w, h, stretch, bend, nu_by_course)
    tris = _triangles(graph, u)
    yarn_d = 0.45 * float(np.median(w))

    frames: dict = {}
    P = _initial(graph, w, h, u, frames)
    flipped = _fold(graph, P, yarn_d)
    gather = None
    if graph.closed_by == "gather":
        last = np.array(graph.courses[-1].loops)
        rg = max(len(last) * yarn_d * 1.1 / (2 * np.pi), yarn_d)
        gather = (last, rg)
    multi = (len(graph.pieces) > 1 or any(not sm.closure for sm in graph.seams)
             or any(c.picked_from for c in graph.courses))
    if not multi and graph.seams:                      # a closed toe or a grafted top: join the halves of that round
        S = _seam_springs(S, _seam_pairs(graph, P), 0.5 * float(np.median(w)))
    if multi:
        # a garment in pieces: lay it out sewn up and flat; no free or worn pose
        half_t = yarn_d
        F0 = _flat_pieces(graph, P, half_t, frames)
        S = _seam_springs(S, _seam_pairs(graph, F0), 0.6 * float(np.median(w)))

        def press(Q, t):
            np.clip(Q[:, 1], -half_t, half_t, out=Q[:, 1])
        F = _relax(F0, S, iters=iters, collide=press, gather=gather, compression=0.3)
        F -= np.array([0, 0, F[:, 2].min()])
        stats = {"flat_width_mm": float(F[:, 0].max() - F[:, 0].min()),
                 "flat_height_mm": float(F[:, 2].max() - F[:, 2].min()),
                 "flat_fit": relaxation_error(F, S), "n_loops": len(graph.loops), "n_springs": int(len(S[2]))}
        flat = np.column_stack([-F[:, 0], F[:, 2], F[:, 1]])
        Wn = _inflate(F, S, iters, gather, group=_branch_group(frames, len(graph.loops)),
                      course=np.array([l.course for l in graph.loops]),
                      parent_of=np.array([l.parents[0] if l.parents else -1 for l in graph.loops]),
                      circular=np.array([graph.courses[l.course].circular for l in graph.loops]),
                      edge=_edge_loops(graph))
        # stood up as it is worn: the open edge (a hem, a cuff) at the bottom and the front facing the
        # viewer, except a sock, which hangs from its cuff with the foot below
        edge = _edge_loops(graph)
        seamed = np.zeros(len(graph.loops), bool)
        seamed[np.concatenate([S[0][S[4] == SEAM], S[1][S[4] == SEAM]])] = True
        free = edge & ~seamed
        open_high = free.any() and Wn[free, 2].mean() > Wn[:, 2].mean()
        sock = any(("heel" in sc.name or "toe" in sc.name) for sc in graph.sections)
        if open_high != sock:                             # turn it over (a half turn, not a mirror)
            worn = np.column_stack([Wn[:, 0], -Wn[:, 1], -Wn[:, 2]])
        else:
            worn = np.column_stack([-Wn[:, 0], -Wn[:, 1], Wn[:, 2]])
        stats["worn_height_mm"] = float(Wn[:, 2].max() - Wn[:, 2].min())
        stats["worn_fit"] = relaxation_error(Wn, S)
        return Shape(flat, worn, tris, None, stats, flipped, flat)
    relaxed = _relax(P.copy(), S, iters=iters, gather=gather)
    relaxed -= np.array([0, 0, relaxed[:, 2].min()])
    stats = {"relaxed_height_mm": float(relaxed[:, 2].max() - relaxed[:, 2].min()),
             "relaxed_fit": relaxation_error(relaxed, S)}

    # lying flat: the tube is flattened analytically onto a stadium cross-section two fabric layers thick
    # (own model: a hat on a table spreads to half its circumference), then relaxed between the two planes
    flat = None
    if all_circ(graph):
        half_t = yarn_d
        F0 = _stadium(P, half_t, frames)

        def press(Q, t):
            np.clip(Q[:, 1], -half_t, half_t, out=Q[:, 1])
        F = _relax(F0, S, iters=iters, collide=press, gather=gather, compression=0.3)
        F -= np.array([0, 0, F[:, 2].min()])
        stats["flat_width_mm"] = float(F[:, 0].max() - F[:, 0].min())
        stats["flat_height_mm"] = float(F[:, 2].max() - F[:, 2].min())
        stats["flat_fit"] = relaxation_error(F, S)
        flat = np.column_stack([-F[:, 0], F[:, 2], F[:, 1]])   # thickness becomes "up" in the viewer (a rotation, not a mirror)

    worn, head = None, None
    # a hat: worked in the round and closed at the top (gathered, or decreased to a small last round)
    last_n = len(graph.courses[-1].loops) if graph.courses else 0
    max_n = max((len(c.loops) for c in graph.courses), default=0)
    hat_like = (graph.closed_by == "gather" or (max_n and last_n <= max_n / 3)) and \
        not any(sm.closure and sm.label == "closed cast on" for sm in graph.seams)
    if head_circ_mm and all_circ(graph) and hat_like:
        r = head_circ_mm / (2 * np.pi)
        a, b = r * 1.08, r * 0.92                        # front-back and side semi-axes at the widest part
        z1, cz = 0.75 * r, 0.60 * r                      # straight sides to z1 above the brim line (about 6.5 cm), then a dome
        head = {"circumference_mm": head_circ_mm, "a": a, "b": b, "z1": z1, "c": cz, "shape": "cylinder+cap"}
        W = relaxed.copy()
        # the lowest round (the fold line of a folded brim, else the cast-on) rests on the head's brim line
        low = min(graph.courses, key=lambda c: float(W[c.loops, 2].mean()))
        bottom = np.array(low.loops)
        W[:, 2] -= W[bottom, 2].mean()

        def collide(Q, t):
            # the head grows into the hat over the first half of the solve, so the fabric is pushed out
            # only where the head touches it, and sits loose elsewhere
            g = 0.6 + 0.4 * min(1.0, t / 0.5)
            ga, gb, gc = g * a + 1.5, g * b + 1.5, g * cz + 1.5
            zz = np.maximum(Q[:, 2] - z1, 0.0) / gc        # 0 on the straight part, >0 on the cap
            x, y = Q[:, 0] / ga, Q[:, 1] / gb
            f = x * x + y * y + zz * zz
            inside = (f < 1) & (Q[:, 2] > -5.0)
            if inside.any():
                s = 1 / np.sqrt(f[inside])
                Q[inside, 0] *= s
                Q[inside, 1] *= s
                cap = inside & (Q[:, 2] > z1)
                sc = 1 / np.sqrt(f[cap])
                Q[cap, 2] = z1 + (Q[cap, 2] - z1) * sc
        fixed = (bottom, np.zeros(len(bottom)))
        worn = _relax(W, S, iters=iters, fixed_z=fixed, collide=collide, gather=gather, gravity=gravity)
        stats["worn_height_mm"] = float(worn[:, 2].max() - worn[:, 2].min())
        stats["worn_fit"] = relaxation_error(worn, S)
    if worn is None and flat is not None:                # not a hat: a hand, a foot, a body fills the piece
        Wn = _inflate(F, S, iters, gather, group=_branch_group(frames, len(graph.loops)),
                      course=np.array([l.course for l in graph.loops]),
                      parent_of=np.array([l.parents[0] if l.parents else -1 for l in graph.loops]),
                      circular=np.array([graph.courses[l.course].circular for l in graph.loops]),
                      edge=_edge_loops(graph))
        # stood up as it is worn: the open edge (a hem, a cuff) at the bottom and the front facing the
        # viewer, except a sock, which hangs from its cuff with the foot below
        edge = _edge_loops(graph)
        seamed = np.zeros(len(graph.loops), bool)
        seamed[np.concatenate([S[0][S[4] == SEAM], S[1][S[4] == SEAM]])] = True
        free = edge & ~seamed
        open_high = free.any() and Wn[free, 2].mean() > Wn[:, 2].mean()
        sock = any(("heel" in sc.name or "toe" in sc.name) for sc in graph.sections)
        if open_high != sock:                             # turn it over (a half turn, not a mirror)
            worn = np.column_stack([Wn[:, 0], -Wn[:, 1], -Wn[:, 2]])
        else:
            worn = np.column_stack([-Wn[:, 0], -Wn[:, 1], Wn[:, 2]])
        stats["worn_height_mm"] = float(Wn[:, 2].max() - Wn[:, 2].min())
        stats["worn_fit"] = relaxation_error(Wn, S)
    stats["n_loops"] = len(graph.loops)
    stats["n_springs"] = int(len(S[2]))
    return Shape(relaxed, worn, tris, head, stats, flipped, flat)
