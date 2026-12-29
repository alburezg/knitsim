---
name: knitsim-translate
description: Translate a hand-knitting pattern (PDF, web page, pasted text, chart images) into the knitsim `.knit` pattern language, check it stitch by stitch, and hand back a file that `knitsim serve` or `knitsim render` can show in 3D. Use whenever someone wants to turn a knitting pattern into a `.knit` file, "put a pattern into knitsim", "make a knitsim file", or simulate, preview or check a written knitting pattern with knitsim, even if they only paste the pattern and say "translate this".
---

# Translate a knitting pattern into knitsim's `.knit` language

knitsim (https://github.com/alburezg/knitsim) reads patterns in its own text language and simulates the
knitted piece stitch by stitch. This skill turns a published pattern into that language. The full language
definition is in [format.md](format.md), next to this file: **read it in full before writing anything**.
It is the same file as `src/knitsim/docs/format.md` in the repository.

## What to ask for, if it is missing

- The pattern text. For a PDF, extract the text (for example with `pymupdf` if you can run code) and read
  every page; do not work from the first page or a summary.
- Charts that exist only as images: transcribe each into a grid, one character per cell, row 1 at the
  bottom, and show the grid to the person to check before using it.
- Nothing else is needed. Do not ask for gauge or sizes: they are in the pattern.

## Rules for the translation

1. **Keep every number as written.** Stitch counts, round numbers, repeats and measurements come from the
   pattern, with one value per size in the pattern's order (`cast on 72 (80, 88)`). Never invent a number.
   Inches become cm (× 2.54, one decimal); gauge "per 4 in" is `= 10.16 cm`.
2. **Quote the pattern.** Put the pattern's own wording in a `#` comment next to each line it came from,
   especially wherever you had to interpret it.
3. **Say what you could not express.** Anything the language cannot model (tubular set-up rows, cables as
   crossings, bobbles, picot edges, pom poms, buttonholes) or that you approximated goes into a `note:`
   line, so it shows up in the report.
4. **Structure.** One `piece` per knitted piece (`piece right same as left` for "make two"); sections that
   match the pattern's headings; `hold` / `take` / `pick up` / `seam` for construction; `chart` blocks for
   colourwork; `cast off N sts at beg of next K rows` for stepped shaping; `bind off: gather` for a
   drawn-up top and `bind off: graft` for a Kitchener-stitched toe or mitten tip.
5. **Assert counts.** Add `sts: N` wherever the pattern states a stitch count ("[64 (72) stitches
   remain]"). These are what make the checker useful.
6. **Header.** First line `pattern "Name"`, then a comment with designer, source URL and the date of the
   translation; `sizes:` with short single-word names; `gauge:` (and a second `gauge: … in <stitch>` line
   if the pattern gives one for the rib); `needles:` with names; `yarn:` if given.
7. Work around the known gaps in the section "Known gaps and workarounds" at the end of format.md (heel turns "to the gap" are
   written out with explicit counts; a stitch held from the middle of a round needs three `hold`s).

## Check it

If you can run commands, install knitsim from the repository once
(`pip install git+https://github.com/alburezg/knitsim`) and run

```
knitsim check pattern.knit
```

Fix every error and read every warning, until all sizes check with zero errors. Then compare a size's
computed finished measurements (`knitsim render pattern.knit --size <size> --no-3d` writes a report) with
the finished measurements the pattern states, and say how close they are.

If you cannot run commands, check by hand: for every line, count stitches consumed against stitches
available, and confirm each `sts:` value. Say plainly that the file was not machine-checked.

## Hand it back

- Give the complete `.knit` file, named after the pattern (`classic_cuffed_hat.knit`).
- List the assumptions and approximations in a few bullets.
- Tell the person how to see it: `knitsim serve classic_cuffed_hat.knit` opens it in the local app.
- Remind them once that a translation of a purchased or downloaded pattern stays the designer's work:
  keep it for personal use and do not publish it.
