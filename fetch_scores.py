"""Pull this season's games from ESPN's public scoreboard and store them in data/<sport>_games.json.
Usage: python3 fetch_scores.py [sport ...] [--full]
Incremental: completed days already stored are not refetched; the last 3 days and all future days are refreshed.
Scheduled games also carry ESPN's embedded DraftKings odds (spread/total/moneyline) which we log as a 'web line'."""
import sys, json, os, time, datetime as dt, requests
from concurrent.futures import ThreadPoolExecutor
from common import *

def num(x):
    try: return float(str(x).replace("o","").replace("u","").replace("+","")) if x not in (None, "") else None
    except ValueError: return None

def parse_odds(c):
    o = (c.get("odds") or [None])[0]
    if not o: return {}
    def close(side, key, sub=None):
        try:
            d = o[key][side]["close"]; return d
        except Exception: return {}
    out = dict(odds_provider=o.get("provider", {}).get("name"),
               total=o.get("overUnder"),
               spread_home=num(close("home", "pointSpread").get("line")),
               spread_home_odds=num(close("home", "pointSpread").get("odds")),
               spread_away_odds=num(close("away", "pointSpread").get("odds")),
               over_odds=num(close("over", "total").get("odds")),
               under_odds=num(close("under", "total").get("odds")),
               ml_home=num(close("home", "moneyline").get("odds")),
               ml_away=num(close("away", "moneyline").get("odds")))
    out["total_line_ou"] = num(close("over", "total").get("line"))
    # open lines (for reference)
    try:
        out["spread_home_open"] = num(o["pointSpread"]["home"]["open"]["line"])
        out["total_open"] = num(o["total"]["over"]["open"]["line"])
    except Exception: pass
    return out

def parse_event(e):
    c = e["competitions"][0]
    comp = {x["homeAway"]: x for x in c["competitors"]}
    if "home" not in comp or "away" not in comp: return None
    st = e["status"]["type"]
    def sc(x):
        try: return int(x["score"])
        except Exception: return None
    row = dict(game_id=e["id"], date_utc=e["date"], status=st["name"], completed=bool(st["completed"]),
               state=st["state"], neutral=bool(c.get("neutralSite")), season_type=e.get("season", {}).get("type"),
               away=comp["away"]["team"]["displayName"], home=comp["home"]["team"]["displayName"],
               away_abbr=comp["away"]["team"].get("abbreviation"), home_abbr=comp["home"]["team"].get("abbreviation"),
               away_id=comp["away"]["team"]["id"], home_id=comp["home"]["team"]["id"],
               away_score=sc(comp["away"]), home_score=sc(comp["home"]),
               away_rank=(comp["away"].get("curatedRank") or {}).get("current"),
               home_rank=(comp["home"].get("curatedRank") or {}).get("current"),
               conf_game=bool(c.get("conferenceCompetition")))
    if not row["completed"]:
        row.update(parse_odds(c))
    return row

def fetch_day(sport, day):
    cfg = SPORTS[sport]
    params = dict(cfg["params"], dates=day.strftime("%Y%m%d"), limit=500)
    for attempt in range(4):
        try:
            r = requests.get(f"{ESPN}/{cfg['path']}/scoreboard", params=params, timeout=30)
            r.raise_for_status()
            evs = r.json().get("events", [])
            return day, [p for p in (parse_event(e) for e in evs) if p]
        except Exception as ex:
            time.sleep(1.5 * (attempt + 1))
    print(f"  !! failed {sport} {day}", file=sys.stderr)
    return day, None

def run(sport, full=False, horizon_days=2):
    path = os.path.join(DATA, f"{sport}_games.json")
    store = {}
    if os.path.exists(path) and not full:
        for g in json.load(open(path)): store[g["game_id"]] = g
    start = dt.date.fromisoformat(SPORTS[sport]["start"])
    today = ct_now().date()
    days, d = [], start
    last_day = today + dt.timedelta(days=horizon_days)
    if sport in SEASON_END: last_day = min(last_day, SEASON_END[sport])   # past season: stop at its end
    while d <= last_day:
        days.append(d); d += dt.timedelta(days=1)
    have_final_days = {to_ct(g["date_utc"]).date() for g in store.values() if g["completed"]}
    todo = [d for d in days if d >= today - dt.timedelta(days=3) or d not in have_final_days]
    with ThreadPoolExecutor(8) as ex:
        for day, rows in ex.map(lambda d: fetch_day(sport, d), todo):
            if rows is None: continue
            for r in rows: store[r["game_id"]] = r
    games = sorted(store.values(), key=lambda g: g["date_utc"])
    json.dump(games, open(path, "w"))
    done = sum(g["completed"] for g in games)
    print(f"{sport}: {len(games)} games stored, {done} completed ({len(todo)} days fetched)")

def fetch_cbb_teams():
    """List of Division I men's basketball team ids (ESPN's score feed also carries non-D1 schools)."""
    r = requests.get(f"{ESPN}/basketball/mens-college-basketball/teams", params={"groups": "50", "limit": 500}, timeout=30)
    ts = r.json()["sports"][0]["leagues"][0]["teams"]
    ids = sorted(t["team"]["id"] for t in ts)
    json.dump(ids, open(os.path.join(DATA, "cbb_d1_teams.json"), "w"))
    print(f"cbb D1 teams: {len(ids)}")

if __name__ == "__main__":
    os.makedirs(DATA, exist_ok=True)
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    for s in (args or SPORTS): run(s, full="--full" in sys.argv)
    if not args or "cbb" in args: fetch_cbb_teams()
