# DraftDesk methodology write-up

Category 2 entry (LoL macro scouting and draft management) for the
Cloud9 x JetBrains "Sky's The Limit" Hackathon 2026. This document explains how
DraftDesk was built, what the data allows, which method decisions were made and
why, and how everything was validated.

## 1. Problem

Competitive League of Legends teams make two kinds of decisions that a data
product can genuinely help with:

1. **Draft decisions** - which champion to pick next, given the patch, the side,
   the champions already taken, and (in Fearless formats) everything this team
   has already used in the series.
2. **Opponent scouting** - what a specific opponent does around objectives and
   the draft: first-objective tendencies, side preferences, draft-slot habits,
   champion pool.

DraftDesk answers both from the hackathon GRID corpus (2025-2026 professional
play: 745 series, 1,741 feed-derived games), as a local web application with a
JSON API underneath.

## 2. Data handling and licensing constraints

The GRID corpus is licensed for hackathon use only, with redistribution banned.
That constraint drove the architecture:

- The data lives in a **local clone of the starter repository**, located via
  `STL_DATA_DIR` (or the sibling default). Nothing derived from it is committed:
  `derived/` is gitignored and every build regenerates it from the clone.
- The public repository contains **code only**. Anyone with hackathon data
  access can reproduce every table with one command.
- No upload, mirror or model-training reuse of the data anywhere.

This is why there is no hosted demo: a public deployment of the real corpus
would itself be redistribution. The demo runs on localhost and is shown in the
demo video.

## 3. Pipeline

```
feeds (.zst, streamed)  ->  gridlib.py  ->  validation vs meta/games.csv
meta/*.csv (index data) ->      |        ->  derived/*.json tables
                                |        ->  advisor.py (draft recommendations)
                                |        ->  serve.py + static UI
```

- **gridlib.py** streams the compressed feed files record by record (no full
  decompress-to-disk step) and reconstructs per-game facts: ordered draft picks
  and bans with team attribution, sides, winners, kill scores, and first-taker
  events for dragon, Rift Herald, Baron, Void Grubs and Elder.
- **build_tables.py** makes one corpus pass and writes the derived JSON tables:
  pick-slot winrates, champion win matrices by patch major and side, first-
  objective taker rates, and per-team profiles (side record, objective record,
  champion pool, Fearless history).
- **advisor.py** reads only the derived tables plus the meta index - it never
  touches the raw feeds at query time, so recommendations are instant.
- **serve.py** binds to localhost only and serves the three-tab UI (Advisor,
  Pick order, Scouting) plus the JSON endpoints the UI calls.

## 4. Method decisions and why

**Wilson score lower bound, not raw winrate.** The first advisor demo ranked
champions by raw winrate and immediately floated champions with 1-3 games at
100%. The fix is the Wilson lower bound with a strict min-games floor: a
champion must prove itself with real sample size before it can rank, and every
row shows the exact games count it was computed on. Nothing is silently
aggregated away.

**Patch-major and side conditioning.** Meta shifts across patches are large in
this corpus, and side asymmetry is measurable. The advisor conditions on the
patch major and the picking side by default; the scouting tables report the
same splits so a scout can see both the overall and the conditioned picture.

**Fearless availability is caller-supplied input.** A corpus-level check found
that 1,035 of 1,782 feed-derived games repeat champions within a series: the
corpus mixes league formats, so "Fearless is always on" would be factually
wrong as a universal rule. DraftDesk therefore treats unavailable champions as
explicit input (`banned=` on the advisor call), while the Fearless statistics
are reported as data per series. A tool that silently assumes a format the
scout's league does not use would produce wrong recommendations.

**Feed-native draft tables, documented delta.** The feeds derive slightly more
games than `meta/games.csv` lists (feed-native extra and voided games). Draft
tables are feed-native and the difference is documented in the README rather
than hidden, because a scout comparing against another tool should know which
denominator is in use.

**Counts always sit next to rates.** Every winrate table carries raw games
counts so a reader can judge reliability directly.

**Forfeits and odd formats.** 87 shape anomalies (forfeits, double-ban formats,
partial drafts) occur in the corpus. One-sided forfeits crashed the first
loser-determination attempt; the winner now comes from the meta index row, and
anomalies are reported per game rather than crashing the build.

## 5. Validation

- **Feed derivation**: on a 10-series validation set, every game's winner
  (22/22), side assignment (22/22) and kill score (22/22) matches
  `meta/games.csv`.
- **Advisor grounding**: per-champion roster counts produced by the advisor
  match `characters.csv` for all 155 champions with games played, zero
  mismatches, across 1,741 games.
- **Full-corpus builds**: the complete 745-series table build runs in about
  140 seconds on a laptop; the Fearless re-derivation on the full corpus
  reproduces the research-pass numbers exactly (1,035/1,782 games; 576/745
  series).
- **Pick-order sanity**: draft-slot winrates over the full corpus behave as
  expected (first pick and last pick deviate from middle slots in the known
  direction), reported with counts.
- **selftest.py** bundles advisor, feed and table sanity checks and exits
  non-zero on any failure.

## 6. Tooling (JetBrains requirement)

The codebase is formatted with the **PyCharm Community 2025.3 headless format
CLI** (`bin/format -s tools/pycharm-style.xml`) over all Python sources, with
the run exit code and a post-format selftest as evidence. The IDE
configuration is committed (`.idea/`), so opening the project in PyCharm
reproduces the same style. The committed style sheet and the format invocation
are in `tools/`.

## 7. Reproduction

```bash
pip install zstandard
python build_tables.py   # one corpus pass over the local data clone
python selftest.py       # advisor + feed + table sanity checks
python serve.py          # http://localhost:8765 (localhost only)
```

Point `STL_DATA_DIR` at the local clone of the STL GRID starter repository.
The full corpus pass takes about 3 minutes on a laptop.

## 8. Limitations and next steps

- Feeds carry wall-clock envelope timestamps rather than in-game clocks, so
  first-objective timing buckets are future work; current scouting covers
  identity (who took it), side and patch splits.
- The advisor is meta-only by design (counting tables); hero-to-hero synergy
  and counter matrices are the natural next layer and fit the same derived-
  table pattern.
- Draft-phase state input (pick/ban sequence so far) is passed as explicit
  input today; wiring the live draft sequence from a clipboard or export is
  the next interaction step.
