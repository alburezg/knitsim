# knitsim: a hand-knitting pattern simulator

Write a knitting pattern in a pattern-like text language, and knitsim

- checks every row's stitch count, markers, repeats and the pattern's own "N sts on the needles" claims;
- works out finished sizes from gauge, needle sizes and stitch patterns, and estimates the yarn needed;
- draws a chart and a schematic and writes an HTML report with every row written out;
- builds a **3D preview** you can rotate and zoom: every stitch drawn as a loop of yarn in its colour, the
  piece lying flat, free, or worn (a hat on a head; a mitten, sock or sweater filled out by a hand, a foot
  or a body), and a stretch map of where the fabric is pulled.

Edit the pattern, press Render, see what the change does. It handles pieces knit flat or in the round,
short rows, held stitches, pick-ups, seams, stepped cast-offs, folded brims, gathered or grafted tops and
stranded colourwork from charts. It is a personal tool for hand knitters, not a yarn-level physics engine.

**Use of an LLM.** A large language model (Claude) was used to produce this app, under the author's direction,
and to translate published patterns (PDF, web page) into the `.knit` language, as described in
[docs/translating.md](docs/translating.md). If you want to do that yourself, you can use the skill in
[skills/knitsim-translate/](skills/knitsim-translate/). Running knitsim needs no model: it is plain Python and works
offline. See [docs/SOURCES.md](docs/SOURCES.md) for what was taken from where.

**See it online:** a gallery of free patterns rendered in 3D, each linked to the designer's own page, is at
<https://alburezg.github.io/knitsim/>.

## Acknowledgements: papers and code this builds on

knitsim stands on published research and open code. No source code was copied from any of the repositories
below; they were read for ideas, and the only third-party code shipped is three.js, unmodified, under its MIT
licence. Each row says what was taken. Details with page references are in [docs/SOURCES.md](docs/SOURCES.md).

**Code and data**

| Project | What knitsim takes from it | Licence |
|---|---|---|
| [three.js](https://threejs.org) (mrdoob and contributors) | 3D rendering and camera controls in the viewer, vendored unmodified in `src/knitsim/viewer/vendor/` | MIT |
| knotty (Tom Price) | The idea of a grammar for knitting prose: rows and rounds, `*…*` and `{…}` repeats, "to marker" targets, a stitch table with stitches in and out, row-to-row stitch-count checks | GPL-3; read only, no code copied |
| knit_graphs (Megan Hofmann) | The shape of the stitch-graph model: loops as nodes with parent loops, grouped into courses | MIT; own code |
| KnitDB (CMU Textiles Lab) | Relaxed and stretched swatch sizes, turned into width, height and stretch factors per stitch pattern (only the derived numbers are shipped) | no licence file; numbers cited, data not redistributed |
| KnitSim (Kantz et al., VINCI 2025) | The overall idea of a hand-knitting language whose stitch graph is relaxed into a 3D surface, and clicking a stitch to show the pattern line that made it | no licence; idea only |
| autoknit (CMU Textiles Lab) | Precedent for stitch width and height in millimetres as parameters | public domain; idea only |

**Papers whose content is used in the code**

| Paper | Used for |
|---|---|
| Munden, D. L. (1959). The geometry and dimensional properties of plain-knit fabrics. *Journal of the Textile Institute Transactions* 50(7), T448–T471. doi:10.1080/19447025908659923 | Loop length from gauge (courses and wales per unit length inversely proportional to loop length, with the paper's relaxed-state constants), hence the yarn estimate; area preservation under strain |
| Hofmann et al. (2019). KnitPicking Textures. *UIST* | The KnitDB swatches behind the stitch-pattern factors, and their caveats |
| Kantz et al. (2025). KnitSim. *VINCI* | Relaxing a hand-knitting stitch graph into a surface; click-to-highlight |
| Yuksel et al. (2012). Stitch Meshes. *SIGGRAPH* | Stitch-level surfaces with per-stitch geometry in local frames; the per-stitch stretch map |
| Kaldor et al. (2008). Simulating knitted cloth at the yarn level. *SIGGRAPH*; Whealan (2026). StitchDraft, technical report, Northwestern | Wrong-side rows of flat knitting show the opposite stitch on the right side |

These were also read in full and shaped the design choices (notes in the author's research folder):
Igarashi et al. (2008, two papers on knitting 3D models, *Pacific Graphics* and *Eurographics*); Kaldor (2010,
*SIGGRAPH*; 2011, PhD thesis); Battell (Purl, MSc thesis); Lee (Knit1Perl2, Columbia report); McCann et al.
(2016, *SIGGRAPH*); Narayanan et al. (2018, *TOG*; 2019, *SIGGRAPH*; 2021, PhD thesis, CMU); Leaf et al. (2018,
*SIGGRAPH Asia*, and its dataset); Wu et al. (2018, *SIGGRAPH*; 2019, *TOG*; 2021, PhD thesis, Utah); Kaspar et
al. (2019, arXiv; 2021, *TOG*); Sperl et al. (2020, *SIGGRAPH*; 2022, PhD thesis, ISTA; 2025, Stitch Graphs,
*TOG*); Kapllani et al. (2021, TopoKnit, arXiv); Jones et al. (2022, *TOG*); Gray (2024, arXiv); Hofmann et al.
(2024, KODA, *UIST*); Twigg-Smith et al. (2024, KnitScape, *CHI*; 2024, blended primitives, *UIST*); Yang et
al. (2025, *CAD*).

The patterns in the online gallery are free patterns by their designers, linked from the gallery. Their
`.knit` translations are not in this repository: the gallery holds only the rendered shapes.

## Quick start, for anyone with this repository

No AI, no account, nothing online: Python 3.12+ is all it takes.

```powershell
git clone <this repository>; cd knitsim
python -m venv .venv; .venv\Scripts\pip install .        # macOS/Linux: .venv/bin/pip
.venv\Scripts\knitsim new my_hat.knit                      # a commented template to start from
.venv\Scripts\knitsim serve my_hat.knit                    # opens the editor + 3D view in your browser
```

Edit the text on the left, press Render, look at the result on the right. The `Example` menu in the app
loads the patterns shipped with the package (a plain beanie, a sock with a short-row heel, a mini
sweater in pieces, the template); `Help` opens the language reference; `Open file…` loads any `.knit`
from your disk. To write a pattern from a book or a PDF, type it in the language yourself following
[src/knitsim/docs/format.md](src/knitsim/docs/format.md), or have an LLM translate a published pattern ([docs/translating.md](docs/translating.md));
either way the result is a plain text file that anyone with this repository can render.

## Set up for development

Needs Python 3.12 or newer and [uv](https://docs.astral.sh/uv/) (or plain `pip`).

```powershell
cd knitsim
uv venv
uv pip install -e ".[test]" --python .venv\Scripts\python.exe
```

On macOS/Linux the interpreter is `.venv/bin/python`. (`--python` matters when another virtualenv is
active: without it uv installs there.)

## Use

The easiest way is the local web app:

```powershell
.venv\Scripts\python -m knitsim serve patterns\my_hat.knit
```

It opens a page on `localhost` with the pattern source on the left and the 3D preview on the right.
`Render` (Ctrl+Enter) checks the pattern and rebuilds the view; problems are listed with line numbers (click
one to jump to the line); `Save` (Ctrl+S) writes the file back; `report <size>` opens the full report.
Without a file it opens a small example to play with. Nothing leaves your machine.

The command line does the same without the editor:

```powershell
.venv\Scripts\python -m knitsim check  patterns\my_hat.knit                 # problems + info, all sizes
.venv\Scripts\python -m knitsim expand patterns\my_hat.knit --size adult    # every round written out
.venv\Scripts\python -m knitsim render patterns\my_hat.knit --out out       # all outputs, all sizes
.venv\Scripts\python -m knitsim json   patterns\my_hat.knit --size adult    # stitch graph as JSON
```

`knitsim resize PATTERN.knit --size adult --cast-on 92 --gauge 22x30 --out mine.knit` writes the pattern
back with a new size column ("custom") in which every stitch and row count is scaled from the chosen size
(`--scale 1.1` instead of `--cast-on`, which refers to the first section's cast-on), lengths in cm kept and the
gauge line replaced by yours; the new size is checked and the places where the scaled counts no longer work out
are listed as comments at the top of the file. The same is behind the viewer's "Download pattern for these
measures" button. `knitsim new NAME.knit` writes a template (`--example sock_heel` copies another shipped example). `render` options: `--size S` (one size only), `--head 52,56` (head circumference in cm for the worn pose,
one value or one per size; default: the largest circumference minus the pattern's `ease:`), `--no-3d`,
`--iters N` (relaxation steps, default 1500). `check` exits with code 1 if there are errors; `--quiet`
hides info lines. With a plain `pip install .` the command `knitsim` is on the path.

## Outputs of `render` (in `--out`)

| File | What it is |
|---|---|
| `<name>.html` | The 3D viewer, at the top of the output folder: one 3D shape (the middle size; sizes differ too little to see, and one shape keeps the file small) with the measurements of every size; `--all-shapes` builds every size's shape. Self-contained (three.js is embedded), works offline; just open it. Views: stitches (each stitch one continuous loop of yarn: legs in front for a knit, head and sinker arcs in front for a purl, leaning heads for decreases; knit wales stand proud of purl wales, so ribbing is corrugated and garter ridged), structure, stretch. Hover shows the pattern line behind a stitch; click highlights all its stitches. Drag turns, the wheel zooms, and the Move arrows (or right-drag, Shift+drag, the arrow keys) slide the view sideways at the same zoom and angle. The "Your knitting" block answers the questions one has before casting on: enter your own gauge (or a needle size, or just "I knit tight / loose" if you did not swatch), and the measurements, the schematic and the 3D view are re-scaled to it; pick a section and the circumference or width you want, and it tells you how many stitches to cast on (rounded to the pattern's repeat), what each of the pattern's sizes would measure at your gauge, and for hats how much smaller than the head the hat is. "Download pattern for these measures" (in the app) writes a `.knit` with a new size for that cast-on and your gauge, checked, and offers to load it into the editor. URL options: `?size=adult&pose=worn&mode=stretch&view=side&color=b5523b&hl=31&cam=az,el,dist&sts=22&rows=30&tension=tight`. |
| `<name>/<size>_report.html` | Checks, measurements, schematic, chart and the expanded instructions. |
| `<name>/<size>_chart.svg` | Stitch chart, one cell per stitch, markers in red, read from the bottom. |
| `<name>/<size>_schematic.svg` | Flat schematic with measurements. |
| `<name>/<size>.json` | Stitch graph, colours and sizes (for other tools; schema in `export_json.py`). |

## How it works

```
pattern.knit -> parser -> interpreter (per size) -> stitch graph -> checker
                                                          |-> physical layer: mm sizes, yarn
                                                          |-> chart, schematic, report, JSON
                                                          |-> geometry: spring relaxation -> 3D viewer
```

- **Language**: [src/knitsim/docs/format.md](src/knitsim/docs/format.md). Examples in [src/knitsim/examples/](src/knitsim/examples/).
- **Stitch graph**: every stitch is a loop pulled through the loop(s) below it; courses are rows/rounds;
  seams, pick-ups and closures (closed toes, grafted tops) are extra links.
- **Sizes**: stitch width and row height come from the gauge, scaled by needle size (assumption: loop size
  proportional to needle diameter) and by stitch-pattern factors from the KnitDB swatch measurements,
  unless the pattern gives its own gauge for that stitch pattern. Yarn per stitch follows Munden (1959).
- **3D**: each stitch is a point; springs along rows (stiff when stretched, nearly free when compressed,
  because knit loops simply close up), up the columns (taller where the fabric is gathered, shorter where it
  is stretched), plus shear and bending springs. Loops worked together are squeezed to half a stitch apart,
  so decreases gather the fabric and a crown rises. A piece in the round starts as a tube whose axis bends
  where short rows or a pick-up make one side longer (a sock heel); a flat piece seamed into a tube is laid
  out as that tube; a garment in pieces is laid out sewn up, front face up, and the seams pulled shut.
  Poses, shown only where they differ: lying flat (the piece pressed onto a table; the only pose for a
  garment in pieces), free (a tube on its own, no gravity), worn (hats: a head grows into the relaxed
  piece, pushing the fabric out where it touches; everything else: the lying-flat piece is inflated by a
  body built from the knitting itself, each row taken as a cross-section of a tube and filled by a
  rounded slab whose perimeter is the row's, so a leg, a foot, a hand, a thumb, a body and a sleeve each
  fill out on their own; rows are split where a sleeve is knitted on, a sideways-knitted sleeve is
  sectioned across its rows, and ends are rounded at folds and seams but left open at a hem or cuff;
  the piece is then stood up as worn, open edge down and front facing, a sock hanging from its cuff).
- **Your gauge** (viewer): widths scale by pattern stitches per cm / your stitches per cm, lengths by the
  same ratio for rows; "tight" and "loose" are ±7 % on both. The stitch counts stay the pattern's, so the
  3D view is the same knitting at a different scale, and the worn view is not rescaled.
  The cast-on advice divides the wanted width by the width of one stitch of that section at your gauge and
  rounds to the common multiple of the pattern's sizes; decreases, panels and charts are not re-planned. The
  downloaded resized pattern scales every size-dependent count by the same ratio and reports what then fails
  to add up, so it is a checked starting point for your own edits, not a finished pattern.
- Sources and what was taken from each: [docs/SOURCES.md](docs/SOURCES.md).

## Public gallery (GitHub Pages)

`site/` holds the published gallery: one self-contained viewer per pattern, rendered with `--public`, which
leaves the pattern text out (hover then shows line numbers only, and the resize download is hidden). The
stitch-by-stitch shape is still in the file; the written pattern is not. `site/index.html` offers the patterns
in a drop-down; `site/credits.json` names each designer. Rebuild with

```
python scripts/build_site.py ../patterns      # a folder of .knit files, or single files
```

and push: `.github/workflows/pages.yml` publishes `site/` (in the repository settings, Pages > Source must
be "GitHub Actions"). `knitsim render --public` does the same for one pattern anywhere.

## Repository layout

```
src/knitsim/        the package: dsl/ (parser, AST, ops), interpreter, checker, physical, geometry,
                    pipeline, render/ (chart, schematic, report, viewer), viewer/ (template, app, three.js),
                    server (web app), cli
tests/              pytest suite and small test patterns
src/knitsim/examples/  patterns shipped with the package (the Example menu; `knitsim new`)
docs/               translating.md (PDF -> .knit with an LLM), SOURCES.md, knitdb_factors.md
skills/             knitsim-translate/: optional skill for translating patterns with an LLM
src/knitsim/docs/   format.md, the language reference (also the Help page of the web app)
scripts/            one-off analysis (KnitDB factor table)
patterns/           (ignored by git) your own translations of purchased patterns
out/                (ignored by git) rendered outputs
```

## Tests

```powershell
.venv\Scripts\python -m pytest -q
```

## Known limits

- One gauge per pattern; no cables, lace charts, brioche or Latvian-braid twists; no "to the gap" target
  for heel turns (write the counts out). See the end of [src/knitsim/docs/format.md](src/knitsim/docs/format.md).
- The KnitDB stitch-pattern factors come from machine-knit acrylic swatches measured dry; for hand-knit,
  blocked wool rib they probably exaggerate pull-in. Add a second `gauge:` line for the rib if you know it.
- The 3D shape is a spring model of stitches, not a yarn simulation: fabric thickness, stockinette curl
  and drape are not modelled; the head is a simple cylinder-and-dome proxy; the worn body is a fixed
  fullness (half as thick as wide, so a torso comes out rounder than a real one) and a neckband or a
  shoulder can still show a few stray stitches; the heel of a sock bends less
  than a real one when relaxed. Where one edge of a flat piece grows by an increase every row (a V
  neck), the rows give way sideways instead of the wales leaning, so the opening comes out deeper and
  rounder than knitted (the baby pullover's slit neck renders as a V).
- Translations of purchased patterns are derivatives of copyrighted work: keep them in `patterns/`
  (ignored by git) and do not publish them.

## Licence

[Creative Commons Attribution-NonCommercial 4.0](LICENSE) (CC BY-NC 4.0): use it, change it and share
it with credit, not commercially. The vendored three.js keeps its own MIT licence
(`src/knitsim/viewer/vendor/three-LICENSE.txt`). The patterns shown in the gallery remain their
designers'; only the simulated shapes are published.
