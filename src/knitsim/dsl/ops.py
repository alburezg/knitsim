"""The stitch-operation table: one place to add new stitches.

Each op consumes some live stitches and produces new loops. Vocabulary follows common English
pattern abbreviations (as also used by Knitspeak / Stitch Maps); counts and semantics are our own.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OpDef:
    name: str
    consumes: int          # live stitches taken from the previous course
    produces: int          # new loops created
    kind: str              # loop kind recorded on produced loops ("k", "p", "k2tog", ...)
    face: str              # "k" or "p": which bump shows on the right side; "s" slipped, "-" none
    lean: str = ""         # "l", "r", "c" for decreases (left/right/centre)
    marker: str = ""       # "pm", "sm", "rm" for marker ops


def _d(name, c, p, kind=None, face="k", lean="", marker=""):
    return OpDef(name, c, p, kind or name, face, lean, marker)


OPS: dict[str, OpDef] = {d.name: d for d in [
    _d("k", 1, 1), _d("p", 1, 1, face="p"),
    _d("sl", 1, 1, "sl", face="s"),
    _d("k2tog", 2, 1, lean="r"), _d("ssk", 2, 1, lean="l"),
    _d("p2tog", 2, 1, face="p", lean="r"), _d("ssp", 2, 1, face="p", lean="l"),
    _d("k3tog", 3, 1, lean="r"), _d("sssk", 3, 1, lean="l"),
    _d("sk2p", 3, 1, lean="l"), _d("cdd", 3, 1, lean="c"), _d("s2kp", 3, 1, "cdd", lean="c"),
    _d("yo", 0, 1, face="-"),
    _d("m", 0, 1, "m1"), _d("m1", 0, 1), _d("m1l", 0, 1), _d("m1r", 0, 1), _d("m1p", 0, 1, face="p"),
    _d("kfb", 1, 2), _d("pfb", 1, 2, face="p"),
    _d("pm", 0, 0, face="-", marker="pm"), _d("sm", 0, 0, face="-", marker="sm"),
    _d("rm", 0, 0, face="-", marker="rm"),
    # construction
    _d("castoff", 1, 0, "castoff", face="-"),      # written 'cast off N' / 'bind off N' / 'bo N'
    _d("work", 1, 1, "work"),                      # knit the knits and purl the purls as they face you
    _d("turn", 0, 0, "turn", face="-"),            # end the row here (short row)
    _d("wrap", 0, 0, "wrap", face="-"),            # wrap the next stitch (then usually 'turn')
    _d("wt", 0, 0, "wt", face="-"),                # 'w&t' = wrap and turn
]}
ALIASES = {"bo": "castoff", "patt": "work", "w&t": "wt", "wandt": "wt"}

MODIFIERS = {"tbl", "wyif", "wyib", "kwise", "pwise"}

# Ops whose count is a repetition count ("k 15" = 15 knits). All ops accept a count.
DECREASES = {n for n, d in OPS.items() if d.consumes > d.produces}
