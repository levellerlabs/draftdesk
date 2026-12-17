#!/usr/bin/env python3
"""gridlib: streaming feed-derivation library for the STL GRID LoL corpus.

Reads per-series GRID event feeds (jsonl.zst envelopes with inner event lists) and
derives per-game records: winner, team sides, kill scores, ordered draft actions,
objective aggregates and an ordered objective log (for first-objective scouting).
No full-state materialisation; single streaming pass.

CLI:
    python gridlib.py validate [N_SERIES]   validate derived vs meta/games.csv
    python gridlib.py derive SERIES_ID      print derived record for one series
"""
import csv
import io
import json
import sys
from collections import Counter
from pathlib import Path

import zstandard

from stl_data import feed_dir, meta_dir

FEED_DIR = None  # set lazily via stl_data (kept for backwards-compatible imports)
META = None

DRAFT_TYPES = {"team-picked-character": "pick", "team-banned-character": "ban"}
OBJECTIVE_TYPES = (
    "player-destroyed-tower",
    "player-completed-destroyTower",
    "player-completed-slayMountainDrake",
    "player-completed-slayInfernalDrake",
    "player-completed-slayOceanDrake",
    "player-completed-slayCloudDrake",
    "player-completed-slayChemtechDrake",
    "player-completed-slayHextechDrake",
    "player-completed-slayElderDrake",
    "player-completed-slayVoidGrub",
    "player-completed-slayRiftHerald",
    "player-completed-slayBaron",
    "player-killed-STierNPC",
    "player-killed-ATierNPC",
    "player-killed-BTierNPC",
)

DRAKE_TYPES = {
    "player-completed-slayMountainDrake",
    "player-completed-slayInfernalDrake",
    "player-completed-slayOceanDrake",
    "player-completed-slayCloudDrake",
    "player-completed-slayChemtechDrake",
    "player-completed-slayHextechDrake",
}


def _feed_dir():
    global FEED_DIR
    if FEED_DIR is None:
        FEED_DIR = feed_dir()
    return FEED_DIR


def _meta_dir():
    global META
    if META is None:
        META = meta_dir()
    return META


def iter_events(path):
    """Yield (occurred_at, sequence_number, inner_event) for every inner event."""
    with open(path, "rb") as fh:
        d = zstandard.ZstdDecompressor(max_window_size=2 ** 31)
        text = io.TextIOWrapper(d.stream_reader(fh), encoding="utf-8")
        for line in text:
            line = line.strip()
            if not line:
                continue
            env = json.loads(line)
            occurred = env.get("occurredAt")
            seq = env.get("sequenceNumber")
            for ev in env.get("events", []):
                yield occurred, seq, ev


def _character_name(ev):
    tgt = ev.get("target") or {}
    st = tgt.get("state") or {}
    return st.get("name") or st.get("type") or tgt.get("id")


def derive_series(path):
    """Stream one series feed into a per-game derived record list.

    Game identity: games are keyed by GRID game_id. Draft (pick/ban) events arrive
    BEFORE their game's series-started-game marker and carry their own game id in
    seriesStateDelta.games[].id, so they create the record early. Side observations
    are attributed to the game being drafted when current_gid is unset, and to the
    live game otherwise. Side state NEVER leaks across games.

    objective_log: ordered [{"type", "team"}] entries for first-objective scouting.
    """
    order = []  # game ids in first-seen order
    by_gid = {}  # game_id -> record
    current_gid = None
    roster = {}  # player_id -> team_id (live game only)

    def record_for(gid):
        if gid is None:
            return None
        if gid not in by_gid:
            by_gid[gid] = {
                "game_id": gid,
                "game_index": None,  # set at the end from order
                "winner_team_id": None,
                "sides": {},
                "kills": Counter(),
                "draft": {"pick": [], "ban": []},
                "objectives": Counter(),
                "objective_log": [],
                "start_at": None,
            }
            order.append(gid)
        return by_gid[gid]

    def draft_event_gid(ev):
        delta = ev.get("seriesStateDelta") or {}
        gid = None
        for g in delta.get("games", []):
            gid = g.get("id")
        return gid

    for occurred, seq, ev in iter_events(path):
        t = ev.get("type", "")
        actor = ev.get("actor") or {}
        actor_type = actor.get("type")
        actor_id = actor.get("id")

        if t == "series-started-game":
            delta = actor.get("stateDelta") or {}
            gid = None
            for g in delta.get("games", []):
                if g.get("started"):
                    gid = g.get("id")
            current_gid = gid
            rec = record_for(gid)
            roster = {}
            if rec:
                for g in delta.get("games", []):
                    if g.get("startedAt"):
                        rec["start_at"] = g.get("startedAt")
            st = actor.get("state") or {}
            for team in st.get("teams", []):
                tid = team.get("id")
                for pl in team.get("players", []):
                    roster[pl.get("id")] = tid

        elif t == "series-ended-game":
            current_gid = None
            roster = {}

        if actor_type == "team":
            st = actor.get("state") or {}
            side = st.get("side")
            if side:
                gid = current_gid if current_gid is not None else draft_event_gid(ev)
                rec = record_for(gid)
                if rec is not None:
                    rec["sides"][actor_id] = side

        if t == "team-won-game":
            rec = record_for(current_gid)
            if rec is not None:
                rec["winner_team_id"] = actor_id

        elif t == "player-killed-player" and current_gid is not None:
            tid = roster.get(actor_id)
            rec = record_for(current_gid)
            if rec is not None and tid:
                rec["kills"][tid] += 1

        elif t in DRAFT_TYPES:
            gid = draft_event_gid(ev) or current_gid
            rec = record_for(gid)
            if rec is not None and actor_type == "team":
                kind = DRAFT_TYPES[t]
                rec["draft"][kind].append(
                    {"team_id": actor_id, "character": _character_name(ev),
                     "occurred_at": occurred, "seq": seq,
                     "action": (ev.get("action") or kind)}
                )

        elif t in OBJECTIVE_TYPES and current_gid is not None:
            tid = roster.get(actor_id)
            rec = record_for(current_gid)
            if rec is not None:
                rec["objectives"][t] += 1
                rec["objectives"][f"{t}::team:{tid}"] += 1
                rec["objective_log"].append({"type": t, "team": tid})

    games = [by_gid[g] for g in order]
    for i, g in enumerate(games):
        g["game_index"] = i + 1
    return games


def first_objectives(game):
    """First taker per objective family from the ordered log.

    Returns dict: family -> team_id (or None). Families: drake_any, elder,
    rift_herald, baron, void_grubs. 'First' = first log entry of that family.
    """
    fams = {"drake_any": DRAKE_TYPES,
            "elder": {"player-completed-slayElderDrake"},
            "rift_herald": {"player-completed-slayRiftHerald"},
            "baron": {"player-completed-slayBaron"},
            "void_grubs": {"player-completed-slayVoidGrub"}}
    out = {}
    for fam, types in fams.items():
        for entry in game.get("objective_log", []):
            if entry["type"] in types:
                out[fam] = entry["team"]
                break
        else:
            out[fam] = None
    return out


def load_games_csv():
    rows = {}
    with open(_meta_dir() / "games.csv", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("title") != "lol":
                continue
            rows.setdefault(int(row["series_id"]), []).append(row)
    for sid in rows:
        rows[sid].sort(key=lambda r: int(r["game_number"]))
    return rows


def validate(n_series=10, verbose=True):
    csv_rows = load_games_csv()
    series_ids = list(csv_rows.keys())[:n_series]
    results = []
    for sid in series_ids:
        feed = _feed_dir() / f"events_{sid}_grid.jsonl.zst"
        if not feed.exists():
            results.append({"series_id": sid, "error": "feed missing"})
            continue
        derived = derive_series(feed)
        expected = csv_rows[sid]
        checks = {"games": 0, "winner_ok": 0, "sides_ok": 0, "kills_ok": 0, "rows": []}
        for i, row in enumerate(expected):
            d = derived[i] if i < len(derived) else None
            if d is None:
                checks["rows"].append({"game": row["game_number"], "missing": True})
                continue
            checks["games"] += 1
            finished = row.get("finished") == "True"
            ok_w = finished and d["winner_team_id"] == row["winner_team_id"]
            ok_s = (
                    d["sides"].get(row["team1_id"]) == row["team1_side"]
                    and d["sides"].get(row["team2_id"]) == row["team2_side"]
            )
            ok_k = (
                    str(d["kills"].get(row["team1_id"], 0)) == row["team1_score"]
                    and str(d["kills"].get(row["team2_id"], 0)) == row["team2_score"]
            )
            checks["winner_ok"] += ok_w
            checks["sides_ok"] += ok_s
            checks["kills_ok"] += ok_k
            if not (ok_w and ok_s and ok_k):
                checks["rows"].append({
                    "game": row["game_number"],
                    "winner": {"derived": d["winner_team_id"], "csv": row["winner_team_id"]},
                    "sides": {"derived": d["sides"], "csv": [row["team1_side"], row["team2_side"]]},
                    "kills": {"derived": dict(d["kills"]),
                              "csv": [row["team1_score"], row["team2_score"]]},
                })
        results.append({"series_id": sid, **checks})
    if verbose:
        total_games = sum(r.get("games", 0) for r in results)
        total_rows = sum(len(csv_rows[s]) for s in series_ids if s in csv_rows)
        w = sum(r.get("winner_ok", 0) for r in results)
        s_ok = sum(r.get("sides_ok", 0) for r in results)
        k_ok = sum(r.get("kills_ok", 0) for r in results)
        print(f"series={len(series_ids)} rows={total_rows} derived_games={total_games} "
              f"winner_ok={w}/{total_rows} sides_ok={s_ok}/{total_rows} kills_ok={k_ok}/{total_rows}")
        for r in results:
            if r.get("error") or r.get("rows"):
                print(json.dumps(r)[:600])
    return results


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "validate":
        validate(int(sys.argv[2]) if len(sys.argv) > 2 else 10)
    elif len(sys.argv) > 2 and sys.argv[1] == "derive":
        print(json.dumps(derive_series(_feed_dir() / f"events_{sys.argv[2]}_grid.jsonl.zst"),
                         indent=1, default=str))
    else:
        print(__doc__)
