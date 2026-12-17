#!/usr/bin/env python3
"""build_tables.py - one streaming pass over the STL GRID LoL corpus producing
the JSON tables the DraftDesk UI reads.

Outputs (written to derived/, which is gitignored - never commit these):
  derived/pickslots.json   pick-slot 1..10 winrates, overall + by side
  derived/objectives.json  first-objective (drake/herald/baron/grubs/elder)
                           taker winrates, overall + by side + by patch major
  derived/teams.json       per-team profile: side record + first-objective
                           record + drake-type slay profile
  derived/fearless.json    Fearless-draft availability stats across the corpus
  derived/summary.json     corpus coverage + build provenance

Only finished games with a known winner contribute to winrate tables; raw
counts are reported alongside so nothing is silently dropped.

CLI: python build_tables.py [MAX_SERIES]   (default: all series)
"""
import csv
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from gridlib import DRAKE_TYPES, derive_series, first_objectives, load_games_csv
from stl_data import feed_dir, meta_dir

PROJECT = Path(__file__).resolve().parent
DERIVED = PROJECT / "derived"

FAMILIES = ("drake_any", "elder", "rift_herald", "baron", "void_grubs")


def side_of_team(row, team_id):
    if team_id == row["team1_id"]:
        return row["team1_side"]
    if team_id == row["team2_id"]:
        return row["team2_side"]
    return None


def bump(bucket, won):
    bucket[0] += 1
    bucket[1] += int(won)


def wr(bucket):
    return round(bucket[1] / bucket[0], 4) if bucket[0] else None


def main(max_series=None):
    t0 = time.time()
    DERIVED.mkdir(exist_ok=True)
    csv_rows = load_games_csv()
    game_meta = {}
    for sid, rows in csv_rows.items():
        for r in rows:
            game_meta[r["game_id"]] = r
    series_ids = sorted(csv_rows.keys())
    if max_series:
        series_ids = series_ids[: int(max_series)]

    # aggregate buckets
    pickslots = defaultdict(lambda: [0, 0])
    pickslots_side = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    obj_all = {f: [0, 0] for f in FAMILIES}
    obj_side = {f: defaultdict(lambda: [0, 0]) for f in FAMILIES}
    obj_patch = {f: defaultdict(lambda: [0, 0]) for f in FAMILIES}
    obj_games_seen = {f: 0 for f in FAMILIES}
    teams = defaultdict(lambda: {
        "games": [0, 0],
        "by_side": defaultdict(lambda: [0, 0]),
        "first": {f: {"taken": 0, "opponent_first": 0, "neither": 0} for f in FAMILIES},
        "drake_slays": defaultdict(int),
    })
    fearless = {
        "series": 0, "games": 0, "games_with_repeats": 0,
        "unavailable_before_by_game_index": defaultdict(list),
        "series_with_repeats": 0,
    }
    feed_games = 0
    feed_missing = 0

    for sid in series_ids:
        feed = feed_dir() / f"events_{sid}_grid.jsonl.zst"
        if not feed.exists():
            feed_missing += 1
            continue
        games = derive_series(feed)
        fearless["series"] += 1
        used_in_series = set()
        series_had_repeats = False
        for g in games:
            feed_games += 1
            meta = game_meta.get(g["game_id"])
            finished = bool(meta and meta.get("finished") == "True")
            winner = g["winner_team_id"] or (meta["winner_team_id"] if meta else None)
            known_winner = finished and winner in g["sides"]
            pmaj = meta["patch"].split(".")[0] if meta and meta.get("patch") else None

            # --- draft: pick slots ---
            picks = g["draft"]["pick"]
            if len(picks) == 10:
                for i, p in enumerate(picks):
                    slot = i + 1
                    side = g["sides"].get(p["team_id"])
                    if side is None:
                        continue
                    if known_winner:
                        bump(pickslots[slot], p["team_id"] == winner)
                        bump(pickslots_side[slot][side], p["team_id"] == winner)

            # --- fearless tracking (order = game_index within the series) ---
            gi = g["game_index"]
            fearless["games"] += 1
            fearless["unavailable_before_by_game_index"][gi].append(len(used_in_series))
            taken_now = {p["character"] for p in picks} | {b["character"] for b in
                                                           g["draft"]["ban"]}
            repeats = taken_now & used_in_series
            if repeats:
                fearless["games_with_repeats"] += 1
                series_had_repeats = True
            used_in_series |= taken_now

            # --- first objectives + team profiles (finished games only) ---
            if not known_winner:
                continue
            t1, t2 = meta["team1_id"], meta["team2_id"]
            loser = t2 if winner == t1 else t1
            firsts = first_objectives(g)
            for fam, taker in firsts.items():
                obj_games_seen[fam] += 1
                if taker is None:
                    for t in (winner, loser):
                        teams[t]["first"][fam]["neither"] += 1
                    continue
                bump(obj_all[fam], taker == winner)
                side = g["sides"].get(taker)
                if side:
                    bump(obj_side[fam][side], taker == winner)
                if pmaj:
                    bump(obj_patch[fam][pmaj], taker == winner)
                opponent = loser if taker == winner else winner
                teams[taker]["first"][fam]["taken"] += 1
                teams[opponent]["first"][fam]["opponent_first"] += 1

            for t, won in ((winner, True), (loser, False)):
                bump(teams[t]["games"], won)
                side = g["sides"].get(t)
                if side:
                    bump(teams[t]["by_side"][side], won)
            for entry in g["objective_log"]:
                if entry["type"] in DRAKE_TYPES and entry["team"] in teams:
                    teams[entry["team"]]["drake_slays"][entry["type"]] += 1

        if series_had_repeats:
            fearless["series_with_repeats"] += 1

    def pack_bucket(b):
        return {"games": b[0], "wins": b[1], "winrate": wr(b)}

    pickslots_out = {}
    for slot in sorted(pickslots):
        pickslots_out[str(slot)] = {
            "overall": pack_bucket(pickslots[slot]),
            "blue": pack_bucket(pickslots_side[slot]["blue"]),
            "red": pack_bucket(pickslots_side[slot]["red"]),
        }

    objectives_out = {}
    for fam in FAMILIES:
        by_patch = {p: pack_bucket(b) for p, b in sorted(obj_patch[fam].items())}
        objectives_out[fam] = {
            "games_counted": obj_games_seen[fam],
            "taker": pack_bucket(obj_all[fam]),
            "by_taker_side": {s: pack_bucket(b) for s, b in sorted(obj_side[fam].items())},
            "by_patch_major": by_patch,
        }

    teams_out = {}
    for tid, prof in teams.items():
        teams_out[tid] = {
            "games": pack_bucket(prof["games"]),
            "by_side": {s: pack_bucket(b) for s, b in sorted(prof["by_side"].items())},
            "first": prof["first"],
            "drake_slays": dict(sorted(prof["drake_slays"].items(),
                                       key=lambda kv: -kv[1])),
        }

    unavail_hist = {str(k): {"games": len(v), "mean": round(sum(v) / len(v), 2),
                             "max": max(v)} for k, v in
                    sorted(fearless["unavailable_before_by_game_index"].items())}

    summary = {
        "built_at": datetime.now(timezone.utc).isoformat(),
        "series_in_csv": len(csv_rows),
        "series_scanned": fearless["series"],
        "series_feed_missing": feed_missing,
        "games_csv": len(game_meta),
        "games_scanned_feed": feed_games,
        "fearless": {
            "series_with_repeats": fearless["series_with_repeats"],
            "games_with_repeats": fearless["games_with_repeats"],
        },
        "note": "winrate tables count finished games with both sides and a known "
                "winner only; feed-native game count may differ from games.csv "
                "(extra/voided feed-native games) - documented, not an error.",
    }

    DERIVED.joinpath("pickslots.json").write_text(json.dumps(pickslots_out, indent=1))
    DERIVED.joinpath("objectives.json").write_text(json.dumps(objectives_out, indent=1))
    DERIVED.joinpath("teams.json").write_text(json.dumps(teams_out, indent=1))
    DERIVED.joinpath("fearless.json").write_text(json.dumps({
        "series": fearless["series"], "games": fearless["games"],
        "series_with_repeats": fearless["series_with_repeats"],
        "games_with_repeats": fearless["games_with_repeats"],
        "unavailable_before_by_game_index": unavail_hist}, indent=1))
    DERIVED.joinpath("summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    print(f"done in {time.time() - t0:.1f}s -> {DERIVED}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
