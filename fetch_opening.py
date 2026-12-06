"""Fetch ESPN/DraftKings OPENING lines (plus the close ESPN shows) for completed games into data/<sport>_opening.json.
Source: ESPN's core odds feed, which keeps `open`, `close` and `current` prices. Used only for research (does the model
predict open -> close line movement?). PAPER ONLY: reading a price is not using a sportsbook.
Usage: python3 fetch_opening.py [sport ...]      Re-running only fetches games not stored yet (or stored as ERR)."""
import sys, json, os, time, requests
from concurrent.futures import ThreadPoolExecutor
from common import *

CORE = "https://sports.core.api.espn.com/v2/sports"

def _num(x):
    """'+1.5' -> 1.5, '-110' -> -110.0, 'EVEN'/'PK' -> 0.0 or 100.0 depending on use; None if missing."""
    if x is None: return None
    if isinstance(x, (int, float)): return float(x)
    s = str(x).strip().upper()
    if s in ("PK", "PICK"): return 0.0
    if s == "EVEN": return 100.0
    try: return float(s.replace("+", ""))
    except ValueError: return None

def _spread(x):
    s = str(x).strip().upper() if x is not None else None
    return 0.0 if s in ("PK", "PICK", "EVEN") else _num(x)

def _get(url):
    r = requests.get(url, timeout=30); r.raise_for_status(); return r.json()

def parse(item):
    """Per side: homeTeamOdds/awayTeamOdds.{open,close}.{pointSpread,spread,moneyLine}.american.
    Totals: item-level {open,close}.{total,over,under}.american (checked on the live feed, Dec 6, 2026)."""
    h, a = item.get("homeTeamOdds") or {}, item.get("awayTeamOdds") or {}
    def side(d, when, key):
        return ((d.get(when) or {}).get(key) or {}).get("american")
    out = dict(provider=(item.get("provider") or {}).get("name"))
    for when in ("open", "close"):
        out[f"spread_home_{when}"] = _spread(side(h, when, "pointSpread"))
        out[f"spread_home_odds_{when}"] = _num(side(h, when, "spread"))
        out[f"spread_away_odds_{when}"] = _num(side(a, when, "spread"))
        out[f"ml_home_{when}"] = _num(side(h, when, "moneyLine"))
        out[f"ml_away_{when}"] = _num(side(a, when, "moneyLine"))
        out[f"total_{when}"] = _num(side(item, when, "total"))
        out[f"over_odds_{when}"] = _num(side(item, when, "over"))
        out[f"under_odds_{when}"] = _num(side(item, when, "under"))
    return out

def one(sport, g):
    sp, lg = SPORTS[sport]["path"].split("/")
    url = f"{CORE}/{sp}/leagues/{lg}/events/{g['game_id']}/competitions/{g['game_id']}/odds"
    for attempt in range(3):
        try:
            items = _get(url).get("items") or []
            items = [_get(i["$ref"]) if set(i) == {"$ref"} else i for i in items]
            if not items: return g["game_id"], None
            dk = [i for i in items if "draftkings" in ((i.get("provider") or {}).get("name") or "").lower()]
            return g["game_id"], parse((dk or items)[0])
        except Exception:
            time.sleep(1 + attempt)
    return g["game_id"], "ERR"

def run(sport):
    games = json.load(open(os.path.join(DATA, f"{sport}_games.json")))
    path = os.path.join(DATA, f"{sport}_opening.json")
    store = json.load(open(path)) if os.path.exists(path) else {}
    todo = [g for g in games if g["completed"] and (g["game_id"] not in store or store[g["game_id"]] == "ERR")]
    with ThreadPoolExecutor(10) as ex:
        for gid, res in ex.map(lambda g: one(sport, g), todo):
            store[gid] = res
    json.dump(store, open(path, "w"))
    have = sum(1 for v in store.values() if v and v != "ERR" and v.get("spread_home_open") is not None)
    errs = sum(1 for v in store.values() if v == "ERR")
    print(f"{sport}: {len(store)} looked up, {have} with an opening spread, {errs} errors")

if __name__ == "__main__":
    for s in (sys.argv[1:] or SPORTS): run(s)
