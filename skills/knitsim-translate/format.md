# The knitsim pattern language (`.knit`)

A `.knit` file reads like a written hand-knitting pattern, but strictly enough to be checked stitch by
stitch. This page is the full specification. It is also meant to be precise enough to serve as the
instructions when Claude translates a PDF or web pattern into the language.

## A complete example

```
pattern "Small hat"
sizes: child, adult
gauge: 20 sts x 28 rounds = 10 cm in stockinette on main
gauge: 22 sts x 30 rounds = 10 cm in rib1x1 on rib       # optional: a second gauge for another stitch pattern
ease: -3 to -5 cm
yarn: "Any worsted", worsted, 200 m / 100 g
needles: main 4.5 mm, rib 3.75 mm

section brim: in the round, needles rib, stitch rib1x1, folded
  cast on 80 (96)
  repeat round: *k1, p1* to end
    until length 10 (12) cm

section body: needles main
  round: *k 20 (24), pm* x3, k to end
  repeat round: k to end
    until length 18 (21) cm total

section crown:
  round 1: *k to 2 before m, k2tog, sm* x4      (4 sts dec'd)
  round 2: k to end
  repeat rounds 1-2 x7 (11) more
  sts: 48
  round: *{k2tog} to m, rm* x4                   # 24 sts, markers removed
  repeat round: *k2tog* to end
    until sts 12
  bind off: gather
```

## Lexical rules

- One statement per line. Blank lines are ignored. `#` starts a comment that runs to the end of the line.
- Keywords and stitch names are case-insensitive (`K1`, `k1`, `Ssk`). Section and size names are
  case-sensitive words (`[A-Za-z_][A-Za-z0-9_]*`).
- Indentation does not matter; a section runs until the next `section` line. Indenting section bodies by
  two spaces is the house style.
- **Size-dependent numbers**: `N` or `N (N, N, …)`, one value per declared size, e.g. `68 (84)`. A plain
  `N` applies to all sizes. The count of values must be 1 or the number of sizes.
- Lengths accept decimals and the units `cm`, `mm`, `in` (or `inch`, `inches`, `"`); stored in mm.

## Header lines (before the first `section`, any order)

| Line | Meaning |
|---|---|
| `pattern "Name"` | Required. |
| `sizes: youth, adult` | Optional; default is one size called `one`. |
| `gauge: 18 sts x 28 rounds = 10 cm [in <stitch>] [on <needle>]` | Required. `rows` or `rounds`. The stitch pattern and needle it was measured in default to stockinette and the first needle. |
| a second `gauge:` line … `in <stitch>` | Optional. A gauge measured in another stitch pattern (e.g. the rib). Sections in that stitch pattern take their sizes from it instead of from the KnitDB factors. Must say `in <stitch>`. |
| `ease: -5 to -11.5 cm` | Optional. Intended ease (negative = smaller than the head/body). The middle of the range sets the default head size for the "worn" view. |
| `yarn: "Name", worsted, 183 m / 100 g` | Optional. Weight word and meterage optional; meterage gives grams. |
| `needles: main 4.5 mm, rib 3.75 mm` | Optional. Names are yours; the first is the default. |
| `colours: A "Lagoon" #2a9d8f, B "Acid" #e9c46a, MC red` | Optional. Yarn colours: a short name (A, B, MC, CC, …), an optional shade name in quotes and an optional CSS colour (`#hex` or a name). Colour names are used in rows and charts. |

## Pieces (optional)

A garment knitted in several pieces lists them in one file:

```
piece back
section body: flat
  cast on 80
  …
piece front
section body: flat
  …
piece neckband
section band: flat, needles rib
  pick up 60 sts along left edge of front.neck, held back_neck, right edge of front.neck
  …
seam left edge of front.body to right edge of back.body
```

`piece <name>` starts a new piece; every section after it belongs to that piece until the next `piece`
line. Each piece starts with no live stitches (so the previous piece must end with `bind off` or `hold`).
Sections of different pieces may share a name; refer to them as `piece.section` (`back.body`).
`piece sleeve_right same as sleeve_left` copies every section of an earlier piece ("make two"); seams
then name `sleeve_right.body` and `sleeve_left.body` separately.

## Sections

```
section <name>: [in the round | flat] [, needles <needle>] [, stitch <stitch>] [, starting ws | starting rs] [, folded] [, colour A]
```

- The first section defaults to `flat` on the first needle. Later sections **inherit** flat/in-the-round
  and the needle from the previous section unless they say otherwise.
- `stitch <stitch>` names the main stitch pattern, used for the physical sizes: `stockinette`,
  `reverse_stockinette`, `garter`, `seed`, `moss`, `rib1x1`, `rib2x2`, or `texture` (anything else). If
  omitted, knitsim recognises it from the rows themselves and says so in the check output.
- `starting ws` / `starting rs`: the first row of the section is a wrong-side / right-side row (use
  `starting rs` where a pattern re-synchronises with "with RS facing" or "beg with a k row").
- `folded`: the section is folded in half (a turned-up brim); the 3D shape folds its first half up outside.
- `colour A`: the yarn colour the section starts in (see `colours:`).
- The piece is continuous: stitches and markers carry over from one section to the next.

## Statements

| Statement | Meaning |
|---|---|
| `cast on N` / `cast on N closed` | Make N stitches; `closed` means a seamless closed start in the round (Judy's magic or Turkish cast-on for a toe-up sock), i.e. the two halves of the cast-on round are joined to each other. |
| `round: <ops>` / `row: <ops>` | One unnumbered round/row. |
| `round N: <ops>` | A numbered round. Labels are per section and used by `same as` and `repeat`. |
| `rounds N-M: <ops>` | The same instructions for rounds N to M. |
| `round N: same as round M` | Copy round M's instructions. |
| `repeat rounds N-M xK more` | The block N–M was worked once when written; work it **K more** times. |
| `repeat rounds N-M xK` | Work the block **K times in total** (K−1 more). |
| `repeat round N xK more` | The same for a single labelled round. |
| `repeat round: <ops>` then `until length X cm` | Repeat until the section measures X. Add `total` to measure from the cast-on edge (`until length 18 cm total`). Add `ending ws` (or `ending rs`) to stop only after a wrong-side (right-side) row: "until back measures 32 cm, ending with a WS row". |
| … `until rounds N` / `until sts N` | Work the course N times / until the stitch count reaches N. |
| `repeat rows 1-4 until length 32 cm total, ending ws` | The same, repeating a labelled block of rows (rows 1-4 as written above). The `until …` part may also go on the next line. |
| `cast off 11 sts at beg of next 4 rows` | Shoulder/armhole shaping shorthand: 4 rows, each `cast off 11, work to end`. |
| `hold first 20 sts as left` / `hold last 20 sts as right` / `hold all sts as neck` | Put stitches on a holder (first/last in the order the next row would work them). The rest stay live. |
| `take left` / `take left starting ws` | Make held stitches live again (the current stitches must have been bound off or held first). The next row is a right-side row unless `starting ws`. |
| `pick up 60 sts along <edge>[, <edge>…]` | Start a new course of 60 stitches hanging on an edge of a finished part (see Edges). Held stitches listed as `held <name>` are knitted across as part of the count. |
| `seam <edge> to <edge>` (also `graft`, `sew`, `join`) | Join two edges in the 3D shape. Can be written after the last section. |
| `sts: N` | Check: the stitch count here must be N. |
| `bind off` / `bind off: gather` / `bind off: graft` / `bind off as left_shoulder` | Close the live stitches; `gather` threads the tail through the last stitches; `graft` joins the two halves of the last round to each other (a Kitchener-stitched toe or mitten top); `as NAME` names the bound-off edge so a seam can refer to it. |
| `note: "text"` | Free text carried into the report (e.g. what was not modelled). |

**Edges** (for `pick up` and `seam`): `left edge of <section>`, `right edge of <section>`, `cast on edge
of <section>`, `cast off edge of <section>` (every stitch cast off in that section, in order), `top of
<section>` (its last row), `held <name>`, or a bare edge name given by `bind off as <name>`. A part of an
edge: `first half of <edge>`, `last 8 sts of <edge>`, `last 11 (12, 13) sts of <edge>` (per size),
`last 14 (15, 16) cm of left edge of back.body` (a length along a selvedge, e.g. "sew the sleeve between
markers 14 cm down from the shoulder"), and `all but last 14 cm of <edge>` for the rest of that edge.
Add `reversed` after any edge to run it the other way (`left edge of front.body reversed`).
Shoulders cast off in steps ("cast off 11 sts at beg of next 4 rows") share one cast-off edge whose
stitches are ordered across the fabric, right-side right to left, so `first half of cast off edge of
back.shoulders` is the whole right-hand shoulder and `last half` the left-hand one. Left and right
are as seen from the right side of the fabric; selvedges run bottom to top; `top of` and `held` edges are
in knitting order. One exception: a round picked up from held stitches together with a `top of` edge (an
afterthought thumb or heel, `pick up 28 sts along last 13 sts of top of hand, held thumb`) takes the top
edge in reverse, so that the round runs round the opening. Write `piece.section` when two pieces have a
section of the same name.

**Short rows.** `turn` ends a row early; the next row starts there and works back. `w&t` (or `wrap and
turn`, `wrap 1, turn`) wraps the next stitch first. Targets `to wrap` and `to 1 before wrap` find the next
wrapped stitch ahead: `row 3: k to 1 before wrap, w&t`. After short rows in a section `in the round`, write
the back-and-forth rows as `row:` and the next full round as `round:`; the round starts where the last
short row ended.

**Charts** (colourwork). Declare the colours, then a chart as rows of colour names seen from the right
side, left to right (one row per line, `N: cells`; cells separated by spaces, or single letters run together):

```
chart fairisle:
  1: A A B B A A B B
  2: BAAABAAA
round 1: {chart fairisle row 1} to end
row 2: k1, {chart fairisle row 2} to last 1, k1
```

`chart NAME row N` knits the cells in their colours (a right-side row reads the chart right to left, as
knitters do). A bare colour name in a row changes the working yarn from there on: `row: B, k to end`
(stripes), `round: *A, k2, B, k2* to end` (two-colour rib).

In a `flat` section the rows alternate right side / wrong side; in a section `in the round` every round
is worked from the right side. Use `row` in flat sections and `round` in round sections.

## Stitches and groups (`<ops>` is a comma-separated list)

| Op | Uses → makes | Notes |
|---|---|---|
| `k`, `k1`, `k5`, `k 15 (19)` | n → n | knit; `k` alone is one stitch |
| `p…` | n → n | purl |
| `sl1`, `sl1 wyif`, `sl1 wyib`, `kwise`, `pwise` | 1 → 1 | slipped stitch |
| `k1 tbl` | 1 → 1 | modifiers are recorded (`tbl`, `wyif`, `wyib`, `kwise`, `pwise`) |
| `k2tog`, `p2tog` | 2 → 1 | right-leaning decrease |
| `ssk`, `ssp` | 2 → 1 | left-leaning decrease |
| `k3tog`, `sssk` | 3 → 1 | |
| `sk2p`, `cdd`, `s2kp` | 3 → 1 | centred double decrease (`cdd`, `s2kp`) |
| `yo`, `m1`, `m1l`, `m1r`, `m1p` | 0 → 1 | increases between stitches |
| `kfb`, `pfb` | 1 → 2 | |
| `pm`, `sm`, `rm` | 0 → 0 | place / slip / remove marker |
| `cast off 3`, `bind off 3`, `bo 3` | n → 0 | cast off inside a row (armholes, necklines, shoulders) |
| `work`, `work to end`, `patt to last 3` | n → n | "as they appear": knit the knits and purl the purls facing you (keeps stockinette, rib and garter going) |
| `turn`, `wrap`, `w&t` | 0 → 0 | short rows (see below) |
| `A`, `B`, `MC` … | 0 → 0 | change to that yarn colour from here on |
| `chart NAME row N` | n → n | knit a chart row in its colours |

**To-targets** make an op or group run until a point: `k to m` (next marker), `k to 2 before m`,
`k to end`, `k to last 3 sts`. Markers are carried along automatically, like a knitter slipping them;
`sm` checks that you are at a marker. The beginning of the round counts as a marker, so `*k to m, sm* x4`
works with three placed markers. `pm` at the beginning of the round and `sm`/`rm` at the end are accepted
and do nothing.

**Groups**

- `*k1, p1* x4` repeats the group 4 times in total; `*…* x3 more` means 4 in total (the pattern-writer's
  "repeat from * 3 more times").
- `*k1, p1* to end` / `{k1, p1} to m` / `{p1, k1} to 1 before m`: repeat the group until the target. It is
  an error if the remaining stitches are not a whole number of repeats.
- `(8 sts dec'd)` after the ops is a note; it is ignored by the checker but shown in the report.

## What the checker reports

- **error**: a row uses more stitches than there are, or does not use all of them; a group does not fit
  its target; a decrease crosses a marker; `sm` not at a marker; an `sts:` check fails; an unknown round
  label; unknown stitch names (with line and column).
- **warning**: markers lost without `rm`, a row/round mismatch.
- **info**: how each `until length` was turned into a number of rounds, which stitch pattern each section
  was recognised as, which gauge each section uses, totals and estimated yarn.

## Writing tips for translations

- Keep every number as written in the source, with sizes in brackets; put the source wording in a
  comment when the translation has to interpret it (`# "or until work measures 18.5 (22.5) cm"`).
- Things the language cannot model yet (tubular cast-on set-up rows, cables as crossings, picot
  bind-offs, sewn buttonholes) go into a `note:` so the report shows them.
- Shaping: "cast off 3 sts at beg of next 2 rows" → `cast off 3 sts at beg of next 2 rows`; "work each
  side separately" → `hold`, work one side, `bind off`, `take` the other; "ending with a WS row" →
  `ending ws`; "cont in patt until …" with a multi-row pattern → `repeat rows 1-4 until …`.

## Construction recipes

How to write the shapes that come up again and again, so the layout can lay them out as sewn up:

- **Stitches cast on and knitted in later** (sleeves cast on at the ends of a body row, a centre-neck
  stitch): give them a section of their own with just `cast on N` and `hold all sts as <name>`, then
  `pick up … along held <name>, held <body>, held <name2>` in one row. The layout puts such stitches
  beside the stitches they are knitted with, not where they were cast on.
- **A garment knitted over the shoulders** (back up, fronts down): bind off the neck, `hold` each side,
  and work each front as its own `piece` (`take <holder> starting ws`). The layout keeps a front knitted
  on from the back joined to it at the shoulder, face up over the back, with the hems at the bottom.
- **Sleeves worked as part of the body** (the `.knit` example above): the sleeve's bound-off edge on the
  front is seamed to its cast-on edge on the back: `seam cast on edge of back.sleeve_co_left to cast off
  edge of front_left.sleeve`.
- **Seam direction.** Write seams in plain knitting order; the layout turns an edge round when the two
  run opposite ways. `reversed` is still accepted and does no harm.
- **A pair** (mittens, socks): two pieces with no seam between them lie side by side.
- **A thumb or a finger**: a round picked up around an opening gets a tube of its own, pointing out.

## Known gaps and workarounds

Seen while translating eleven patterns (hats, socks, mittens, sweaters, a one-piece baby pullover):

- **One gauge per pattern.** A pattern whose sizes differ only by gauge renders in one size.
- **No "to the gap" target** for heel turns. Write each short row with explicit counts, or keep a marker one
  stitch before the gap; check with `sts:` lines.
- **Moving the round start.** There is no statement for it. Hold the stitches and `pick up` the round again
  starting at the new place (`pick up N sts along held a, held b`).
- **A stitch held from the middle of a round** needs three `hold` statements (first / first / all), then the
  wanted ones are picked up again in order.
- A `pick up` row cannot carry chart colours.
- The twist of a Latvian braid, cables, bobbles and pom poms are not modelled; say so in a `note:`.
- A picked-up row counts as one row of length; a plain cast-on adds none.
