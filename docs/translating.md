# Getting a pattern into knitsim

knitsim reads patterns in its own text language (see [format.md](../src/knitsim/docs/format.md)). It does not read PDFs or
web pages itself. The translation from a published pattern into a `.knit` file is done by Claude: that is
the one step of the workflow that uses an AI model, everything else is plain Python running on your machine.

## With the skill (optional)

If you want to, you can use the skill in [skills/knitsim-translate/](../skills/knitsim-translate/): add that
folder to Claude as a skill (in Claude Code, copy it to `~/.claude/skills/`; in the Claude apps, zip the folder
and upload it under Settings > Capabilities > Skills). Then give Claude the pattern and ask it to translate it
for knitsim. The skill carries the language reference and the rules below, and checks the result with
`knitsim check` when it can run commands.

## Recipe, without the skill

1. Get the pattern text. For a PDF, copy the text out (or extract it, for example with
   `python -c "import pymupdf; print(chr(10).join(p.get_text() for p in pymupdf.open('pattern.pdf')))" > pattern.txt`).
   Charts that exist only as images need to be transcribed into grids (one character per cell); Claude can do
   this from the image if you give it the chart picture, but check the result.
2. Start a conversation with Claude (Claude Code or claude.ai) and give it three things:
   - the file `src/knitsim/docs/format.md` (the language definition),
   - the pattern text (and chart images or grids, if any),
   - the instruction below.
3. Save the answer as `patterns/<name>.knit` and run `knitsim check patterns/<name>.knit`. Give Claude the
   messages it prints, until it reports no errors. Then `knitsim serve patterns/<name>.knit` and compare the
   picture with the pattern's photos.

Instruction that works well:

> Translate this knitting pattern into the knitsim language described in format.md. Keep every stitch count,
> round number and measurement from the pattern; do not invent anything. Quote the pattern's own wording in a
> `#` comment next to each line it came from, and put anything you could not express (or had to approximate)
> in a `note:` line. Produce one `piece` per knitted piece, use `hold`/`take`/`pick up`/`seam` for the
> construction, `chart` blocks for colourwork, and `sts:` assertions wherever the pattern states a stitch
> count. Then tell me which parts are assumptions.

## What the translations are, legally

A `.knit` file made from a purchased or downloaded pattern is a derivative of that pattern and stays the
pattern author's copyright. Keep such files private (the repository's `.gitignore` leaves `patterns/` out).
Only patterns you wrote yourself, or that are published under a licence that allows it, belong in `examples/`.

## Things the language cannot say yet

The list of known gaps, with the workaround for each, is at the end of
[format.md](../src/knitsim/docs/format.md#known-gaps-and-workarounds).
