"""Daily picks run (PAPER ONLY). Refreshes scores, refits ratings, grabs lines, logs every upcoming game to games.csv and any
bets with edge >= 2.5% to bets.csv.  Usage: python3 daily.py [--days 1] [--sports nfl nba] [--dry]
Lines: The Odds API if data/odds_<sport>.json is fresh (see fetch_odds.py, needs ODDS_API_KEY), otherwise ESPN's embedded
DraftKings numbers, logged as 'web line (ESPN/DraftKings)'. No sportsbook is ever contacted or used."""
import argparse, json, os, difflib, re, datetime as dt
from common import *
import fetch_scores, model as M
from edges import *
from logs import upsert, read

BLEND_W = 0.25   # weight on my model vs the market line (0 = market only). Backtest says the market is better than raw ratings.

def sigmas(sport, m):
    p = os.path.join(DATA, "sigma.json")
    if os.path.exists(p):
        s = json.load(open(p)).get(sport)
        if s: return s["margin"], s["total"], s["ml"]
    return m.sigma_m, m.sigma_t, None

def norm(s): return re.sub(r"[^a-z0-9 ]", "", s.lower().replace("&", "and")).strip()

def odds_api_lines(sport):
    p = os.path.join(DATA, f"odds_{sport}.json")
    if not os.path.exists(p): return []
    d = json.load(open(p))
    try:
        f = dt.datetime.strptime(d["fetched"], "%Y-%m-%d %H:%M CT").replace(tzinfo=CT)
    except Exception: return []
    return d["games"] if (ct_now() - f).total_seconds() < 12 * 3600 else []

def find_odds_api(g, lines):
    best, bs = None, 0
    for l in lines:
        s = difflib.SequenceMatcher(None, norm(l["home"]), norm(g["home"])).ratio() + difflib.SequenceMatcher(None, norm(l["away"]), norm(g["away"])).ratio()
        if s > bs: best, bs = l, s
    return best if bs > 1.7 else None

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--days", type=int, default=1); ap.add_argument("--sports", nargs="*"); ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    sports = a.sports or list(SPORTS)
    for s in sports: fetch_scores.run(s)
    if "cbb" in sports: fetch_scores.fetch_cbb_teams()
    now = ct_now(); today = now.date()
    report, game_rows, bet_rows = [], [], []
    for s in sports:
        games = M.add_rest(M.load_games(s))
        m = M.Model(s).fit(games)
        sig_m, sig_t, sig_ml = sigmas(s, m)
        api = odds_api_lines(s)
        for g in games:
            if g["state"] != "pre" or g["ct"] <= now: continue
            if not (today <= g["day"] < today + dt.timedelta(days=a.days)): continue
            mk, src = None, None
            ol = find_odds_api(g, api) if api else None
            if ol:
                mk, src = ol, f"the-odds-api:{ol['book']}"
            elif g.get("spread_home") is not None or g.get("ml_home") is not None:
                mk, src = g, "web line (ESPN/DraftKings)"
            pred = m.predict(g)
            row = dict(date=str(g["day"]), sport=s, game_id=g["game_id"], away=g["away"], home=g["home"],
                       start_time_ct=g["ct"].strftime("%Y-%m-%d %H:%M"), line_source=src or "none")
            bet, note = None, "no line yet" if not mk else ""
            if mk:
                row.update(spread_home=mk.get("spread_home"), total=mk.get("total"), ml_home=mk.get("ml_home"), ml_away=mk.get("ml_away"))
            if pred:
                row.update(model_spread_home=round(-pred[0], 1), model_total=round(pred[1], 1), model_home_prob=round(ncdf(pred[0] / sig_m), 3))
            elif not note: note = "team not rated (non-D1/FCS)"
            if pred and mk:
                mm = -mk["spread_home"] if mk.get("spread_home") is not None else None
                tt = mk.get("total")
                pm = pred[0] if mm is None else mm + BLEND_W * (pred[0] - mm)
                pt = pred[1] if tt is None else tt + BLEND_W * (pred[1] - tt)
                cands = evaluate(pm, pt, sig_m, sig_t, mk, g["home"], g["away"], gap_m=pred[0] - (mm if mm is not None else pred[0]), gap_t=pred[1] - (tt if tt is not None else pred[1]), sig_ml=sig_ml)
                bet, note = pick_bet(cands)
                if bet:
                    bet.update(bet_id=f"{g['day']}-{s}-{g['game_id']}-{bet['bet_type']}", date=str(g["day"]), sport=s, game=f"{g['away']} @ {g['home']}", line_source=src)
                    row["bet_taken"] = "Y"; bet_rows.append(bet)
                else:
                    row["bet_taken"] = "N"
            game_rows.append(row)
            tag = f"BET {bet['units']}u {bet['selection']} {bet['bet_type']} {bet['line'] if bet['line'] is not None else ''} @{bet['odds']:+.0f} edge {bet['edge']:.1%}" if bet else f"pass ({note})"
            line = f"{s.upper():3} {g['ct'].strftime('%a %I:%M %p')} {g['away']} @ {g['home']} | mkt spread(home) {row.get('spread_home')} tot {row.get('total')} | model {row.get('model_spread_home')} / {row.get('model_total')} | {tag}"
            report.append(line)
    print("\n".join(report) or "No upcoming games found.")
    if a.dry: return
    upsert("games", game_rows, overwrite_fields=["spread_home", "total", "ml_home", "ml_away", "line_source", "model_spread_home", "model_total", "model_home_prob", "bet_taken", "start_time_ct"])
    out = []
    for b in bet_rows:
        out.append(dict(bet_id=b["bet_id"], date=b["date"], sport=b["sport"], game=b["game"], bet_type=b["bet_type"], selection=b["selection"],
                        line=b["line"], odds_american=int(b["odds"]), units=b["units"], my_prob=round(b["my_prob"], 4), market_novig_prob=round(b["novig"], 4),
                        edge=round(b["edge"], 4), line_source=b["line_source"]))
    upsert("bets", out)   # never overwrites an existing bet (price was locked when first logged)
    print(f"\nlogged {len(game_rows)} games, {len(out)} paper bets")

if __name__ == "__main__":
    main()
