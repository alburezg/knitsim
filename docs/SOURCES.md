# Sources and attribution

**Code provenance.** All code in `knitsim/` was written new for this project by Claude (Anthropic) under
the user's direction. No source code was copied from any repository, except the vendored three.js files
listed below, which are used unmodified under their MIT licence. Repositories were *read* for ideas as
listed. Licence notes come from each repository's LICENSE file as checked on 2026-12-28. Paths such as
`code/…`, `papers/…` and `data/…` refer to the author's local research folder, which is not part of this
repository.

## Code and data

| Drawn from | Where | What we take | Licence / status |
|---|---|---|---|
| three.js r170 (mrdoob and contributors) | `src/knitsim/viewer/vendor/three.module.min.js`, `OrbitControls.js`, `three-LICENSE.txt` | 3D rendering and camera controls in the viewer, embedded into each generated `_3d.html`. | MIT; licence file shipped alongside. |
| knotty (Tom Price) | `code/knotty/knotty-lib/knitspeak-grammar.rkt`, `rowcount.rkt`, `stitch.rkt` | The idea of a knitting-prose grammar (rows/rounds, `*…*` and `{…}` repeats, to-targets), a stitch table with stitches in/out, and row-to-row stitch-count validation. | GPL-3 (some MIT-headed files). No code copied. |
| knit_graphs (Megan Hofmann) | `code/knit_graph/src/knit_graphs/Loop.py`, `Knit_Graph.py`, `Course.py` | Shape of the stitch-graph model: loops as nodes with parent loops, courses. | MIT. No code copied; own dataclasses. |
| KnitDB (CMU Textiles Lab) | `data/knitdb/swatches.csv` → `scripts/knitdb_factors.py` → `src/knitsim/knitdb_factors.json`, `docs/knitdb_factors.md` | Relaxed and stretched width and height of machine-knit swatches → stitch-pattern width/height/stretch factors. | **No licence file.** We use derived numbers and cite the source; the CSV is not redistributed. |
| KnitSim (Kantz et al., VINCI 2025) | `code/KnitSim/`, `papers/2025_Kantz_KnitSim_VINCI.pdf` | The overall idea of a hand-knitting DSL whose stitch graph is relaxed into a 3D surface. | **No licence**: idea only, no code. |
| KnitScape / blended-primitives (Twigg-Smith et al.) | `code/knitscape*/`, `code/blended-primitives/` | Not used yet; candidates for yarn-level close-ups. | MIT. |
| autoknit (CMU) | `code/autoknit/` | Precedent for stitch width/height in mm as parameters. | Public domain. Idea only. |
| Leaf et al. (2018) dataset | `data/yarnsim_Leaf2018/` | Not used yet (validation candidate). | Project-page download; cite the paper. |
| Rhinebeck Beanie (Tori Yu, 2026) | `patterns/Rhinebeck_Beanie.pdf` | Test pattern, translated by hand into `patterns/rhinebeck_beanie.knit`. | © Tori Yu. Private test material; do not publish the translation. |

Python packages: numpy (BSD) at run time; pytest (MIT) for tests; pandas (BSD, toolkit venv) only for the
one-off KnitDB script. The plan named Lark as the parser; a small hand-written parser was used instead
(see below), so Lark is not a dependency.

## Papers whose content is used in the code

| Paper | What is used | Where in knitsim |
|---|---|---|
| Munden, D. L. (1959). The geometry and dimensional properties of plain-knit fabrics. *Journal of the Textile Institute Transactions* 50(7), T448–T471, doi:10.1080/19447025908659923. `papers/1959_Munden_…pdf` | Courses and wales per unit length are inversely proportional to loop length: cpi = Kc/l, wpi = Kw/l; constants for the wet-relaxed state Kc = 5.3, Kw = 4.1 (dry-relaxed 5.0, 3.8), read from the paper's text pp. 18–19 of the PDF. Used to turn the gauge into yarn length per stitch. | `physical.py` (`MUNDEN_KC_WET`, `MUNDEN_KW_WET`, `loop_length`) |
| Hofmann et al. (2019). KnitPicking Textures. UIST. `papers/2019_Hofmann_KnitPickingTextures_UIST.pdf` | Origin and description of the KnitDB swatches. | `physical.py`, `scripts/knitdb_factors.py` |
| Kantz et al. (2025). KnitSim. VINCI. | Idea of relaxing a hand-knitting stitch graph into a surface. | `geometry.py` (approach only) |
| Yuksel et al. (2012). Stitch Meshes. SIGGRAPH. | Idea that a stitch-level surface carries knitting structure; per-stitch geometry placed in local frames; colour-coding per-stitch stretch after relaxation (p. 10). | `geometry.py`, viewer "stretch" view (approach only) |
| Kantz et al. (2025), p. 2 | Clicking a stitch highlights the pattern line that made it. | viewer click-to-highlight |
| Kaldor et al. (2008), p. 3 fn. 1; Whealan (StitchDraft), pp. 21–22 | Wrong-side rows of flat knitting show the opposite bump on the right side. | `model.rs_face`, viewer |
| Hofmann et al. (2019), pp. 6–7 | How the KnitDB swatches were knit and measured (machine, acrylic, dry, border), i.e. the caveats on the factors. | README "Known limits"; second `gauge:` line |

The full reading notes on all 33 collected papers, with page references, are in `papers/notes/`
(index and synthesis: `papers/notes/README.md`).

## Own assumptions (not from a source)

- Loop size proportional to needle diameter when the needle differs from the gauge needle.
- Spring stiffnesses (course 1/stretch^1.5 in tension and 1 % of that in compression until the loops jam
  at half a stitch width, wale 0.9, shear 0.15, bending 0.2), the decrease squeeze (two loops worked
  together sit half a stitch width apart), the Poisson exponents (1 for plain fabrics, 0.3 for rib) and the
  head proxy (an elliptical cylinder 1.08 : 0.92 of the head radius with straight sides up to 0.75 r
  above the brim line, then a dome of height 0.6 r) were set by hand and checked
  against the photos of the test pattern. Area preservation under strain follows Munden (1959) p. 3–4,
  Fig. 1; nearly free widthwise compression is our reading of how knit loops close up.
- Yarn tail allowance of 1 m per piece.
- The "lying flat" pose: a tube is flattened analytically onto a stadium cross-section two fabric layers
  thick (a hat on a table spreads to half its circumference), then relaxed between two planes.
- A tube's axis follows the knitting: where short rows or a pick-up make one side of a round longer than
  the other, the next full round is tilted to sit on its parents (a least-squares sinusoid of the parents'
  heights round the tube) and the axis bends away from the long side by asin(amplitude / radius). This is
  what turns a sock heel into an L-shaped sock; a flat piece whose side edges are seamed together is laid
  out as the tube it becomes.
- Garments in pieces are laid out sewn up and flat: pieces joined by seams go on opposite layers (the piece
  named "front" face up, its neighbours face down and mirrored), each piece is placed by a 2-D Procrustes
  fit of its seam stitches to the pieces already placed, and seam springs then pull the seams shut.

- **Full rounds are evenly spaced.** A full round starts out evenly spaced around its tube, turned so it sits
  over its parents on average; stitches cast on across an opening or increased are therefore not crammed
  between their neighbours. Flat rows and partial rounds keep the positions of their parents.
- **Branch tubes.** A round picked up around an opening in the side of a tube (a thumb, an afterthought
  heel) gets a tube of its own, pointing out of the parent tube and a little up; the parent tube then lies
  flat with that opening at a fold, and the branch is moved onto the flattened opening. Pieces not joined
  to each other (a pair) lie side by side without overlapping.
- **Knit/purl relief in the viewer.** Each stitch glyph is moved a little along the surface normal, forward for a
  knit and back for a purl (about half a yarn thickness each way), so ribbing shows its corrugation and garter its
  ridges. A drawing convention, not a mechanical model: the stitch positions themselves are unchanged.
- **"Your knitting" rescaling in the viewer.** Widths are proportional to the pattern's stitches per cm divided
  by the knitter's, lengths likewise for rows; the stitch counts are unchanged, so the 3D shape is the same
  mesh scaled anisotropically (the worn pose is left as fitted to the head). "Tight" and "loose" are ±7 % on
  both counts, and the needle guess takes loop size proportional to needle diameter (the same assumption as
  above). The cast-on advice is wanted width / (section width at your gauge / stitches at its start), rounded to
  the greatest common divisor of that section's cast-on counts across the pattern's sizes. All set by hand.
  The resized pattern (`knitsim resize`) multiplies every whole-number size-dependent value, and the `cast on`
  and `sts:` values of a single-size pattern, by one ratio and rounds; values followed by a length unit are kept.
  The checker then reports what no longer adds up. No grading rules from any source are used.
- **Local web app.** `knitsim serve` is a standard-library HTTP server bound to 127.0.0.1 that runs the same
  pipeline as `render`; no framework, nothing sent anywhere.

## Deviations from the stage-1 plan

- Hand-written recursive-descent parser instead of a Lark grammar: clearer error messages with columns,
  no dependency, and pattern-like constructs (`k 15 (19)`, `{p1, k1} to 1 before m`) were easier to handle.
- Markers are carried automatically (a knitter slips them without writing `sm`); `sm` checks position.
- numpy added as a dependency for the 3D stage; a second `gauge:` line and an `ease:` line were added to
  the language.

## Not reused, and why

KnitSim and KnitDB have no licence (ideas and derived numbers only); knotty is GPL (would force GPL on
this code); stitchMeshing needs Gurobi; the CMU knitout tools model machine needle beds, which hand
knitting does not have.
