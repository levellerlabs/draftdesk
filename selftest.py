#!/usr/bin/env python3
"""selftest.py - end-to-end sanity checks for the DraftDesk build.

Runs (bounded, day-run safe):
  1. advisor validation: per-champion rosters counts vs characters.csv
  2. feed derivation validation on N series vs meta/games.csv
  3. table sanity when derived/ exists: slot coverage, winrate ranges,
     first-objective taker rates within [0, 1], fearless histogram shape

CLI: python selftest.py [N_SERIES]   (default 5)
"""
import json
import sys
from pathlib import Path

from advisor import DraftAdvisor
from gridlib import validate
from stl_data import data_ok

DERIVED = Path(__file__).resolve().parent / "derived"


def check_tables():
    problems = []
    if not DERIVED.exists():
        return problems, "derived/ missing - run build_tables.py first (skipped)"
    picks = json.loads((DERIVED / "pickslots.json").read_text())
    if not picks:
        problems.append("pickslots empty")
    for slot, row in picks.items():
        for label in ("overall", "blue", "red"):
            b = row[label]
            if b["games"] and not (0.0 <= b["winrate"] <= 1.0):
                problems.append(f"pickslot {slot} {label} winrate out of range: {b}")
    obj = json.loads((DERIVED / "objectives.json").read_text())
    for fam, row in obj.items():
        t = row["taker"]
        if t["games"] and not (0.0 <= t["winrate"] <= 1.0):
            problems.append(f"objective {fam} taker winrate out of range: {t}")
    teams = json.loads((DERIVED / "teams.json").read_text())
    if not teams:
        problems.append("teams table empty")
    fearless = json.loads((DERIVED / "fearless.json").read_text())
    if fearless["games"] == 0 or fearless["series"] == 0:
        problems.append("fearless table has no coverage")
    return problems, f"{len(picks)} slots, {len(obj)} families, {len(teams)} teams"


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    if not data_ok():
        print("FAIL: STL data clone not found (set STL_DATA_DIR)")
        return 2
    adv = DraftAdvisor()
    v = adv.validate()
    print("advisor:", json.dumps({k: v[k] for k in
                                  ("games_loaded", "champions_seen", "characters_covered",
                                   "mismatch_count")}))
    ok = v["mismatch_count"] == 0 and v["characters_covered"] == v["champions_in_characters_csv"]
    print("feed validate:", end=" ")
    res = validate(n, verbose=True)
    feed_bad = [r for r in res if r.get("error") or r.get("rows")]
    tprobs, tinfo = check_tables()
    print(f"tables: {tinfo}")
    for p in tprobs:
        print("  TABLE PROBLEM:", p)
    good = ok and not feed_bad and not tprobs
    print("SELFTEST", "PASS" if good else "FAIL")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
