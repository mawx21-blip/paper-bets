"""Pull live odds from The Odds API: ONE request per sport (regions=us, markets=h2h,spreads,totals, oddsFormat=american).
Needs env ODDS_API_KEY (free key from the-odds-api.com). Free tier ~500 requests/month, so run only on game days.
Logs the remaining-requests headers to odds-api-usage.log. Writes data/odds_<sport>.json (normalised, one book per game).
Usage: python3 fetch_odds.py nfl nba ...   (no args = nothing; pick sports with games today)"""
import os, sys, json, datetime as dt, requests
from common import *

API = "https://api.the-odds-api.com/v4/sports/{sport}/odds"
PREFERRED_BOOKS = ["draftkings", "fanduel", "betmgm", "caesars", "espnbet", "bovada", "betrivers"]   # price REFERENCE only; nothing is ever placed
LOG = os.path.join(BASE, "odds-api-usage.log")

def log(line):
    with open(LOG, "a") as f: f.write(line + "\n")

def normalise(ev):
    """Pick one bookmaker (first preferred that has all three markets) and flatten to our market dict."""
    books = {b["key"]: b for b in ev.get("bookmakers", [])}
    order = [b for b in PREFERRED_BOOKS if b in books] + [b for b in books if b not in PREFERRED_BOOKS]
    for key in order:
        mk = {m["key"]: m for m in books[key]["markets"]}
        if not {"h2h", "spreads", "totals"} <= set(mk): continue
        out = dict(book=key, home=ev["home_team"], away=ev["away_team"], commence=ev["commence_time"], id=ev["id"])
        for o in mk["h2h"]["outcomes"]:
            out["ml_home" if o["name"] == ev["home_team"] else "ml_away"] = o["price"]
        for o in mk["spreads"]["outcomes"]:
            k = "home" if o["name"] == ev["home_team"] else "away"
            out[f"spread_{k}_odds"] = o["price"]
            if k == "home": out["spread_home"] = o["point"]
        for o in mk["totals"]["outcomes"]:
            out["over_odds" if o["name"] == "Over" else "under_odds"] = o["price"]; out["total"] = o["point"]
        return out
    return None

def fetch(sport):
    key = os.environ.get("ODDS_API_KEY")
    if not key:
        print("ODDS_API_KEY is not set - skipping The Odds API (use ESPN/DraftKings web lines instead)."); return None
    r = requests.get(API.format(sport=SPORTS[sport]["odds_key"]),
                     params=dict(apiKey=key, regions="us", markets="h2h,spreads,totals", oddsFormat="american", dateFormat="iso"), timeout=30)
    now = ct_now().strftime("%Y-%m-%d %H:%M CT")
    log(f"{now} sport={sport} status={r.status_code} remaining={r.headers.get('x-requests-remaining')} "
        f"used={r.headers.get('x-requests-used')} last_cost={r.headers.get('x-requests-last')}")
    r.raise_for_status()
    games = [g for g in (normalise(e) for e in r.json()) if g]
    json.dump(dict(fetched=now, games=games), open(os.path.join(DATA, f"odds_{sport}.json"), "w"))
    print(f"{sport}: {len(games)} games with odds ({r.headers.get('x-requests-remaining')} requests left)")
    return games

if __name__ == "__main__":
    for s in sys.argv[1:]: fetch(s)
