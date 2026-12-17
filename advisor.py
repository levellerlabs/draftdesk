#!/usr/bin/env python3
"""advisor.py - champion-level draft advisor for competitive LoL drafts.

Built from GRID meta CSVs only (games.csv: patch/side/winner; rosters.csv:
per-game champion assignments). Feeds are NOT needed for champion-level stats;
they are only needed for pick ORDER analysis (see build_tables.py, feed-based).

Design notes:
- Stats are conditioned on patch major (e.g. "15") and side (blue/red), falling
  back patch major -> patch full -> global as sample size allows.
- Recommendations are explainable: each row reports the sample it was computed on.
- Ranking uses the Wilson score lower bound so 1-game 100% samples cannot float
  to the top; champions below the min-games floor are excluded and counted.
- Everything is deterministic and stdlib-only.
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

from stl_data import meta_dir


def patch_major(patch):
    return patch.split(".")[0] if patch else None


def wilson_lower(wins, games, z=1.96):
    """Wilson score lower bound - ranks 3-0 at 3 games below 12-2 at 14 games."""
    if games == 0:
        return 0.0
    p = wins / games
    denom = 1 + z * z / games
    centre = p + z * z / (2 * games)
    margin = z * ((p * (1 - p) + z * z / (4 * games)) / games) ** 0.5
    return (centre - margin) / denom


class DraftAdvisor:
    def __init__(self, meta_dir_override=None):
        grid = Path(meta_dir_override) if meta_dir_override else meta_dir()
        self.games = {}  # game_id -> game row dict
        self.series_games = defaultdict(list)
        with open(grid / "games.csv", newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row.get("title") != "lol":
                    continue
                row["game_number"] = int(row["game_number"])
                self.games[row["game_id"]] = row
                self.series_games[row["series_id"]].append(row)
        for sid in self.series_games:
            self.series_games[sid].sort(key=lambda r: r["game_number"])
        # champion -> (patch_major, side) -> [games, wins]
        self.champ = defaultdict(lambda: defaultdict(lambda: [0, 0]))
        # team -> stat buckets
        self.team_side = defaultdict(lambda: defaultdict(lambda: [0, 0]))  # side -> [g, w]
        self.team_champ = defaultdict(lambda: defaultdict(lambda: [0, 0]))  # champ -> [g, w]
        self._load_rosters(grid)
        self.n_games = len(self.games)

    def _load_rosters(self, grid):
        with open(grid / "rosters.csv", newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row.get("title") != "lol":
                    continue
                g = self.games.get(row["game_id"])
                if g is None or row.get("participation_status") != "active":
                    continue
                side = row["side"]
                champ = row["character_name"]
                team_id = row["team_id"]
                won = (g["winner_team_id"] == team_id)
                pmaj = patch_major(g["patch"])
                for key in ((pmaj, side), (pmaj, "both"), ("all", side), ("all", "both")):
                    b = self.champ[champ][key]
                    b[0] += 1
                    b[1] += int(won)
                b = self.team_side[team_id][side]
                b[0] += 1
                b[1] += int(won)
                b = self.team_champ[team_id][champ]
                b[0] += 1
                b[1] += int(won)

    # ---- advisor ----
    def champ_stats(self, champ, patch=None, side=None, min_games=20):
        """Highest-sample stat bucket for champ honouring min_games strictly.

        Returns None when no bucket meets the floor (a sub-floor result would
        poison ranking with 1-game 100% samples)."""
        pmaj = patch_major(patch) if patch else None
        for key in ((pmaj, side), (pmaj, "both"), ("all", side), ("all", "both")):
            b = self.champ.get(champ, {}).get(key)
            if b and b[0] >= min_games:
                return {"bucket": f"patch={key[0]} side={key[1]}", "games": b[0],
                        "wins": b[1], "winrate": round(b[1] / b[0], 4),
                        "wilson_lb": round(wilson_lower(b[1], b[0]), 4)}
        return None

    def recommend(self, patch, side, own=(), enemy=(), banned=(), min_games=20, top=8):
        """Rank available champions for the next pick.

        own/enemy: champion names already locked in this draft. banned: champions
        unavailable (picked earlier in the series under Fearless, or banned).
        Ranking = Wilson lower bound on winrate in the highest-sample bucket
        honouring patch/side, so small-sample flukes do not float to the top.
        Champions with no bucket meeting the floor are excluded (reported count).
        """
        taken = set(own) | set(enemy) | set(banned)
        rows, excluded_low_sample = [], 0
        for champ, buckets in self.champ.items():
            if champ in taken:
                continue
            st = self.champ_stats(champ, patch=patch, side=side, min_games=min_games)
            if not st:
                excluded_low_sample += 1
                continue
            rows.append({"champion": champ, **st})
        rows.sort(key=lambda r: (-r["wilson_lb"], -r["games"]))
        return rows[:top], excluded_low_sample

    # ---- scouting ----
    def team_report(self, team_id, patch=None, top=6):
        pmaj = patch_major(patch) if patch else None
        rep = {"team_id": team_id}
        sides = {}
        for side, b in self.team_side.get(team_id, {}).items():
            sides[side] = {"games": b[0], "wins": b[1],
                           "winrate": round(b[1] / b[0], 4) if b[0] else None}
        rep["by_side"] = sides
        champs = []
        for champ, b in self.team_champ.get(team_id, {}).items():
            st = self.champ_stats(champ, patch=patch, min_games=0)
            champs.append({"champion": champ, "games": b[0], "wins": b[1],
                           "winrate": round(b[1] / b[0], 4) if b[0] else None})
        champs.sort(key=lambda r: (-r["games"], -(r["winrate"] or 0)))
        rep["champion_pool_top"] = champs[:top]
        return rep

    # ---- validation ----
    def validate(self):
        """('all','both') per-champion counts must equal characters.csv games_played."""
        all_both = {c: b[("all", "both")][0] for c, b in self.champ.items() if ("all", "both") in b}
        char_csv = {}
        with open(meta_dir() / "characters.csv", newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row.get("title") != "lol":
                    continue
                char_csv[row["name"]] = int(row["games_played"])
        mismatches = []
        for champ, n in all_both.items():
            expected = char_csv.get(champ)
            if expected is not None and expected != n:
                mismatches.append({"champion": champ, "rosters": n, "characters_csv": expected})
        covered = sum(1 for c in char_csv if c in all_both)
        return {
            "games_loaded": self.n_games,
            "champions_seen": len(all_both),
            "champions_in_characters_csv": len(char_csv),
            "characters_covered": covered,
            "games_played_mismatches": mismatches[:10],
            "mismatch_count": len(mismatches),
        }


if __name__ == "__main__":
    adv = DraftAdvisor()
    if len(sys.argv) > 1 and sys.argv[1] == "validate":
        print(json.dumps(adv.validate(), indent=1))
    elif len(sys.argv) > 1 and sys.argv[1] == "demo":
        # worked example: latest patch major, blue side, two picks locked per side
        patches = sorted({g["patch"] for g in adv.games.values()})
        latest = patches[-1]
        pmaj = patch_major(latest)
        print("latest patch:", latest, "| conditioning on major:", pmaj)
        rows, excluded = adv.recommend(pmaj, "blue", own=["K'Sante", "Sejuani"],
                                       enemy=["Varus"], banned=["Yone"], min_games=25, top=6)
        print(f"(champions excluded below the {25}-game floor: {excluded})")
        for row in rows:
            print(json.dumps(row))
        print("---- team report (first team id) ----")
        tid = sorted(adv.team_side.keys())[0]
        print(json.dumps(adv.team_report(tid), indent=1)[:900])
    else:
        print(__doc__)
