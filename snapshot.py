"""Line snapshot + opener paper bets (PAPER ONLY). Built to be run on a schedule (e.g. hourly by Grok Bot). See GROK.md.

Each run:
 1. Refreshes ESPN games (scores and the embedded DraftKings line) out to 9 days for football, 3 for basketball.
 2. Appends every NEW or CHANGED line to data/lines/<sport>.csv, so the repo builds its own line history.
 3. Records when each game's line was FIRST SEEN (data/lines/state.json). That is how we learn when lines open.
    The time is "first seen by a run", so it is only as exact as the run schedule. Games that already had a line on the
    first-ever run for a sport are marked baseline (their real opening time is unknown).
 4. Opener strategy: if a game's line is still at DraftKings' opening number (ESPN's `open`), price it with the per-sport
    weights in data/early_weights.json (linemove.py --write-weights) and log a paper bet to bets_early.csv when it clears
    the v2 bar (+2% EV). One early bet per game, price locked once logged. Spreads/moneylines need the spread still at the
    opener; totals need the total still at the opener. A weight of 0 means that market is off.

Usage:
  python3 snapshot.py                 run all sports, print a short summary
  python3 snapshot.py --json          same, but print one JSON object on stdout (logs go to stderr) for a bot to read
  python3 snapshot.py --no-bets       capture lines only
  python3 snapshot.py --report        when do lines open? (from runs so far; no network)
  python3 snapshot.py --sports nba cbb
No sportsbook is contacted. Reading a price is not betting."""
import argparse, contextlib, csv, json, os, sys, time, statistics, datetime as dt
from common import *
import fetch_scores, model as M
from edges import evaluate, pick_bet
from logs import upsert, read

LINES = os.path.join(DATA, "lines")
STATE = os.path.join(LINES, "state.json")
WEIGHTS = os.path.join(DATA, "early_weights.json")
HORIZON = {"nfl": 9, "cfb": 9, "nba": 3, "cbb": 3}
LINE_COLS = ["snap_ct", "game_id", "start_ct", "away", "home", "spread_home", "spread_home_odds", "spread_away_odds",
             "total", "over_odds", "under_odds", "ml_home", "ml_away", "spread_home_open", "total_open"]
PRICE_KEYS = LINE_COLS[5:13]

def has_line(g): return any(g.get(k) is not None for k in ("spread_home", "total", "ml_home"))
def price(g): return {k: g.get(k) for k in PRICE_KEYS}
def same(a, b):
    return a is not None and b is not None and abs(float(a) - float(b)) < 1e-9

def load_state():
    return json.load(open(STATE)) if os.path.exists(STATE) else {"initialized": {}, "games": {}}

def append_lines(sport, rows):
    if not rows: return
    os.makedirs(LINES, exist_ok=True)
    p = os.path.join(LINES, f"{sport}.csv"); new = not os.path.exists(p)
    with open(p, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LINE_COLS, extrasaction="ignore")
        if new: w.writeheader()
        for r in rows: w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in LINE_COLS})

def sigmas(sport, m):
    p = os.path.join(DATA, "sigma.json")
    s = json.load(open(p)).get(sport) if os.path.exists(p) else None
    return (s["margin"], s["total"], s["ml"]) if s else (m.sigma_m, m.sigma_t, None)

def run(sports, place_bets=True):
    now = ct_now(); stamp = now.strftime("%Y-%m-%d %H:%M")
    st = load_state()
    weights = json.load(open(WEIGHTS))["sports"] if os.path.exists(WEIGHTS) else {}
    early_games = {r["bet_id"].split("-")[4] for r in read("early")}
    summary = dict(run_ct=stamp, sports={}, early_bets=[], notes=[])
    if place_bets and not weights: summary["notes"].append("no data/early_weights.json: run `python3 linemove.py --write-weights` (lines still captured)")
    bet_rows = []
    for s in sports:
        with contextlib.redirect_stdout(sys.stderr):
            fetch_scores.run(s, horizon_days=HORIZON[s])
        games = M.add_rest(M.load_games(s))
        first_run = not st["initialized"].get(s)
        upcoming = [g for g in games if g["state"] == "pre" and g["ct"] > now]
        changed, opened, moved = [], [], []
        for g in upcoming:
            if not has_line(g): continue
            rec = st["games"].get(g["game_id"])
            row = dict(price(g), snap_ct=stamp, game_id=g["game_id"], start_ct=g["ct"].strftime("%Y-%m-%d %H:%M"), away=g["away"], home=g["home"],
                       spread_home_open=g.get("spread_home_open"), total_open=g.get("total_open"))
            hrs = round((g["ct"] - now).total_seconds() / 3600, 1)
            if rec is None:
                st["games"][g["game_id"]] = dict(sport=s, game=f"{g['away']} @ {g['home']}", start_ct=row["start_ct"], first_seen_ct=stamp,
                                                 hours_before_start=hrs, baseline=first_run, first=price(g), last=price(g), changes=0)
                changed.append(row)
                if not first_run: opened.append(dict(game=f"{g['away']} @ {g['home']}", start_ct=row["start_ct"], hours_before_start=hrs,
                                                     spread_home=g.get("spread_home"), total=g.get("total")))
            elif rec["last"] != price(g):
                rec["last"] = price(g); rec["changes"] += 1; changed.append(row)
                moved.append(dict(game=rec["game"], spread_home=g.get("spread_home"), total=g.get("total")))
        append_lines(s, changed)
        st["initialized"][s] = st["initialized"].get(s) or stamp
        out = dict(upcoming=len(upcoming), with_line=sum(has_line(g) for g in upcoming), new_openings=opened, lines_moved=len(moved))
        if first_run: out["note"] = "first run for this sport: lines already up are baseline (opening time unknown)"
        # ---- opener strategy ----
        wt = weights.get(s) or {}
        if place_bets and (wt.get("m") or wt.get("t")):
            m = M.Model(s).fit(games); sig_m, sig_t, sig_ml = sigmas(s, m)
            for g in upcoming:
                if not has_line(g) or g["game_id"] in early_games: continue
                pred = m.predict(g)
                if pred is None: continue
                rec = st["games"][g["game_id"]]
                fresh = rec["first_seen_ct"] == stamp and not rec["baseline"]
                at_open_m = same(g.get("spread_home"), g.get("spread_home_open")) or (fresh and g.get("spread_home") is not None)
                at_open_t = same(g.get("total"), g.get("total_open")) or (fresh and g.get("total") is not None)
                wm = wt.get("m", 0) if at_open_m else 0.0; wtt = wt.get("t", 0) if at_open_t else 0.0
                if wm == 0 and wtt == 0: continue
                b, note = pick_bet(evaluate(pred[0], pred[1], wm, sig_m, sig_t, g, g["home"], g["away"], sig_ml=sig_ml, w_t=wtt))
                if not b: continue
                row = dict(bet_id=f"{g['day']}-{s}-{g['game_id']}-{b['bet_type']}", date=str(g["day"]), sport=s, game=f"{g['away']} @ {g['home']}",
                           bet_type=b["bet_type"], selection=b["selection"], line=b["line"], odds_american=int(b["odds"]), units=b["units"],
                           my_prob=round(b["my_prob"], 4), market_novig_prob=round(b["novig"], 4), edge=round(b["edge"], 4), ev=round(b["ev"], 4),
                           line_source="web line (ESPN/DraftKings) at opener", line_first_seen_ct=rec["first_seen_ct"], logged_ct=stamp,
                           hours_to_start=round((g["ct"] - now).total_seconds() / 3600, 1), weight_m=wm, weight_t=wtt)
                bet_rows.append(row); early_games.add(g["game_id"])
                summary["early_bets"].append({k: row[k] for k in ("sport", "game", "bet_type", "selection", "line", "odds_american", "units", "ev", "hours_to_start")})
        summary["sports"][s] = out
    os.makedirs(LINES, exist_ok=True)
    json.dump(st, open(STATE, "w"))
    if bet_rows: upsert("early", bet_rows)   # never overwrites an existing bet
    return summary

def report():
    st = load_state(); out = {}
    for s in SPORTS:
        rows = [r for r in st["games"].values() if r["sport"] == s and not r["baseline"]]
        if not rows: out[s] = dict(games=0); continue
        hrs = sorted(r["hours_before_start"] for r in rows)
        by_hour = {}
        for r in rows:
            h = r["first_seen_ct"][11:13]; by_hour[h] = by_hour.get(h, 0) + 1
        out[s] = dict(games=len(rows), median_hours_before_start=statistics.median(hrs), earliest_hours=hrs[-1], latest_hours=hrs[0],
                      first_seen_by_ct_hour=dict(sorted(by_hour.items())), avg_changes_after_open=round(statistics.mean(r["changes"] for r in rows), 2))
    return dict(note="first-seen times are only as exact as the run schedule; baseline games excluded", sports=out)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--sports", nargs="*"); ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-bets", action="store_true"); ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.report: print(json.dumps(report(), indent=2)); return
    sports = a.sports or list(SPORTS)
    with run_lock():
        summ = run(sports, place_bets=not a.no_bets)
        json.dump(summ, open(os.path.join(DATA, "latest_snapshot.json"), "w"), indent=2)   # read by status.py
    if a.json: print(json.dumps(summ)); return
    print(f"snapshot {summ['run_ct']} CT")
    for s, o in summ["sports"].items():
        print(f"  {s.upper()}: {o['with_line']}/{o['upcoming']} upcoming games have a line, {len(o['new_openings'])} newly opened, {o['lines_moved']} moved" + (f" ({o['note']})" if o.get("note") else ""))
        for x in o["new_openings"]: print(f"     opened: {x['game']} (starts {x['start_ct']}, {x['hours_before_start']}h out) spread(home) {x['spread_home']} total {x['total']}")
    for b in summ["early_bets"]:
        print(f"  EARLY BET {b['units']}u {b['sport'].upper()} {b['game']}: {b['selection']} {b['bet_type']} {b['line'] if b['line'] is not None else ''} @{b['odds_american']:+d} EV {b['ev']:+.1%} ({b['hours_to_start']}h before start)")
    for n in summ["notes"]: print("  note:", n)

if __name__ == "__main__":
    main()
