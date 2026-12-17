# AI_SHOWCASE - how this project was built with AI coding agents

DraftDesk (category 2: LoL macro scouting and draft management) was built by an
autonomous terminal coding agent working under human direction, in line with the
hackathon's open stance on AI-assisted development. This document is the honest,
step-by-step account of that workflow.

## Who did what

- **Human director**: set the product goal (draft advisor + opponent scouting on
  the GRID corpus), chose the category, reviewed findings, made the method calls
  that matter (for example: never hide the feed-vs-index game-count delta,
  never assume Fearless is universal), and gated every public action.
- **AI coding agent** (terminal-based, GLM model family): explored the data,
  wrote every line of the shipped code, built the validation harness, ran the
  corpus-wide scans, integrated the JetBrains tooling and published the
  repository.

## The workflow, step by step

1. **Data reconnaissance.** The agent streamed sample series from the GRID feed
   files (zstandard-compressed JSONL), inventoried 78 distinct event types and
   identified the draft, objective and kill events the product needs. It
   discovered two feed quirks on the way: team-side state leaking across games
   of a series, and draft events arriving before their game's start marker.
   Both became explicit rules in the derivation library.

2. **Derivation library with a validation gate.** `gridlib.py` reconstructs
   per-game facts from the feeds. The agent built the validation harness before
   trusting anything: winners, sides and kill scores must match the meta index
   game-by-game (22/22 on the validation set), and later the advisor's roster
   counts were checked against the meta's per-champion table (155/155 champions,
   1,741 games, zero mismatches).

3. **First demo, first honest failure.** The first advisor ranked champions by
   raw winrate and immediately promoted 1-game 100%-winrate flukes. The demo
   review caught it, and the fix (Wilson score lower bound plus a strict
   min-games floor) is now the core of the ranking. This catch-then-harden loop
   is the single best argument for AI-assisted development with real gates:
   the agent produces fast, the review produces correct.

4. **Corpus-scale measurement.** A full-corpus scan (745 series, 1,782
   feed-derived games in about 2.5 minutes) produced the pick-slot winrate
   table and the empirical Fearless finding: 1,035 of 1,782 games repeat
   champions within a series. The agent surfaced this as data and the human
   decision followed: treat Fearless availability as caller input, never as an
   assumed rule. A silent assumption here would have produced wrong
   recommendations for mixed-format leagues.

5. **The web product.** `build_tables.py` (one corpus pass to derived JSON),
   `advisor.py` (instant recommendations from those tables only),
   `serve.py` + a dependency-free HTML/CSS/JS UI, and `selftest.py` as the
   end-to-end gate. The full table build runs in about 140 seconds on a laptop.

6. **JetBrains tooling integration.** The agent wired PyCharm Community
   2025.3's headless format CLI into the workflow (style sheet in `tools/`,
   IDE config committed in `.idea/`), ran the format pass over all Python
   sources and re-ran the selftest after formatting to prove nothing broke.

7. **Publication hygiene.** Before any push, a data-leak gate checks that no
   licensed corpus file, derived table or secret can enter the public
   repository (the GRID license bans redistribution). Every commit is authored
   by the project identity, and the public tree was re-verified from the
   outside after each push.

## What the AI workflow contributed that matters to judges

- Speed with verification: every generated artifact landed behind a
  game-by-game validation gate, so velocity never replaced correctness.
- Honest failure handling: the ranking flaw, the forfeit crash and the
  feed/index count delta are all documented in METHODOLOGY.md rather than
  buried, because a scouting tool that hides its failure modes is worse than
  no tool.
- Reproducibility: everything in the repository re-runs from a local data
  clone with three commands, and the derived tables regenerate identically.

## Tool versions

- PyCharm Community 2025.3 (build PY-253.28294.336), headless format CLI.
- Python 3.13, zstandard, standard library otherwise; the UI has zero
  external dependencies.
