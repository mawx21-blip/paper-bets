"""Fetch ESPN/DraftKings closing lines for COMPLETED games (summary endpoint 'pickcenter') into data/<sport>_closing.json.
Used only for backtesting and for closing-line (CLV) grading. Usage: python3 fetch_closing.py [sport ...]"""
import sys, json, os, re, time, requests
from concurrent.futures import ThreadPoolExecutor
from common import *

def parse_pick(pc, g):
    if not pc: return None
    o = pc[0]
    det = (o.get("details") or "").strip()
    spread_home = None
    if det.upper() in ("EVEN", "PK", "PICK"): spread_home = 0.0
    else:
        m = re.match(r"^(\S+)\s+([+-]?\d+(\.\d+)?)$", det)
        if m:
            fav, val = m.group(1), float(m.group(2))
            if fav == g["home_abbr"]: spread_home = val
            elif fav == g["away_abbr"]: spread_home = -val
    def g2(side, k):
        return (o.get(side) or {}).get(k)
    return dict(provider=o.get("provider", {}).get("name"), spread_home=spread_home, total=o.get("overUnder"),
                over_odds=o.get("overOdds"), under_odds=o.get("underOdds"),
                spread_home_odds=g2("homeTeamOdds", "spreadOdds"), spread_away_odds=g2("awayTeamOdds", "spreadOdds"),
                ml_home=g2("homeTeamOdds", "moneyLine"), ml_away=g2("awayTeamOdds", "moneyLine"))

def one(sport, g):
    for attempt in range(3):
        try:
            r = requests.get(f"{ESPN}/{SPORTS[sport]['path']}/summary", params={"event": g["game_id"]}, timeout=30)
            r.raise_for_status()
            return g["game_id"], parse_pick(r.json().get("pickcenter"), g)
        except Exception:
            time.sleep(1 + attempt)
    return g["game_id"], "ERR"

def run(sport):
    games = json.load(open(os.path.join(DATA, f"{sport}_games.json")))
    path = os.path.join(DATA, f"{sport}_closing.json")
    store = json.load(open(path)) if os.path.exists(path) else {}
    todo = [g for g in games if g["completed"] and (g["game_id"] not in store or store[g["game_id"]] == "ERR")]
    with ThreadPoolExecutor(10) as ex:
        for gid, res in ex.map(lambda g: one(sport, g), todo):
            store[gid] = res
    json.dump(store, open(path, "w"))
    have = sum(1 for v in store.values() if v and v != "ERR" and v.get("spread_home") is not None)
    print(f"{sport}: {len(store)} looked up, {have} with a usable closing spread")

if __name__ == "__main__":
    for s in (sys.argv[1:] or SPORTS): run(s)
