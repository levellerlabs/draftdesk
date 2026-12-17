# DraftDesk

Draft advisor and team scouting for competitive League of Legends, built on the
[Cloud9 x JetBrains "Sky's The Limit" 2026](https://stl.cloud9.gg/) hackathon GRID
corpus (STL 2026, category 2: LoL macro scouting and draft management).

Everything runs locally against a local clone of the hackathon data repository.
No data is committed, uploaded or redistributed (see the data license).

## What it does

- **Draft advisor** - champion recommendations for the next pick, conditioned on
  patch (major), side (blue/red) and your min-games floor, ranked by the Wilson
  score lower bound so small-sample flukes never float to the top. Every row
  reports the exact sample it was computed on. Fearless-draft unavailability
  (earlier-series picks and bans) is honoured through the `banned` input.
- **Pick order** - winrate by draft slot 1-10, overall and by side, from the
  ordered pick events of the pro corpus.
- **Scouting** - first-objective (dragon / Herald / Baron / Void Grubs / Elder)
  taker winrates overall, by side and by patch major, plus per-team profiles:
  side record, first-objective record and champion pool.

## Layout

```
stl_data.py      locates the STL data clone (STL_DATA_DIR or ../stl-hackathon-2026-grid-starter)
gridlib.py       streaming feed-derivation (validated against meta/games.csv)
advisor.py       meta-only champion advisor (patch/side conditioning, Wilson LB ranking)
build_tables.py  one corpus pass -> derived/*.json (gitignored)
serve.py         local web UI + JSON API (localhost only)
static/          the UI (plain HTML/CSS/JS, no external dependencies)
selftest.py      end-to-end sanity checks
derived/         build output - NEVER commit (derived from licensed data)
tools/           PyCharm code-style used by the headless format pass
```

## Run it

Requires Python 3.11+ and `zstandard` (`pip install zstandard`). The JetBrains
 PyCharm Community CLI was used for the code-style pass (see `.idea/` and `tools/`).

```bash
python build_tables.py     # full corpus pass (~3 min on a laptop)
python selftest.py         # advisor + feed + table sanity checks
python serve.py            # http://localhost:8765 (binds to localhost only)
```

Point `STL_DATA_DIR` at your local clone of the STL GRID data repository if it is
not next to this project directory.

## Method notes

- Winrate tables count only finished games with both sides and a known winner;
  raw counts sit next to every rate so nothing is silently dropped.
- Feeds derive slightly more games than `meta/games.csv` lists (feed-native
  extra/voided games); draft tables are feed-native and this is documented
  rather than hidden.
- Fearless availability is empirical: the corpus is mixed-format, so the
  advisor treats "unavailable" as caller-supplied input and the corpus-level
  Fearless statistics are reported as data, not assumed as a universal rule.
- First-objective timing buckets are future work (feeds carry wall-clock
  envelope timestamps, not in-game clocks).

## License

MIT for the code. The GRID data remains under its own hackathon-only license
and stays out of this repository.
