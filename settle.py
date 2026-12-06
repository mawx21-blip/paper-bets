"""Morning settle (PAPER ONLY): refresh scores, fill final scores in games.csv, grade open bets in bets.csv,
record closing lines (ESPN/DraftKings close, from the summary feed) and CLV, update bankroll.json, print a plain summary.
Usage: python3 settle.py [YYYY-MM-DD]   (date = which day's bets to summarise; default yesterday CT)"""
import sys, json, os, datetime as dt
from common import *
import fetch_scores, fetch_closing
from edges import *
from logs import read, write, grade

def closing_for(sport, gid, g):
    r = fetch_closing.one(sport, g)[1]
    return None if r in (None, "ERR") else r

def clv_prob(b, cl, sigma, g):
    """CLV in probability points: the market's closing no-vig win probability for MY exact bet (line and side), minus the
    break-even prob I paid (no-vig market prob when I bet). Positive = the market moved my way = I beat the close."""
    bt, sel = b["bet_type"], b["selection"]
    if bt == "moneyline":
        if cl.get("ml_home") is None or cl.get("ml_away") is None: return None
        ph, pa = devig(cl["ml_home"], cl["ml_away"])
        return (ph if sel == g["home"] else pa)
    if bt == "spread":
        if cl.get("spread_home") is None: return None
        mean = -cl["spread_home"] if sel == g["home"] else cl["spread_home"]    # market's expected margin for my side
        pw, pp = cover_probs(mean, float(b["line"]), sigma["margin"]); return pw / (pw + 1 - pw - pp)
    if cl.get("total") is None: return None
    mean = cl["total"] if sel == "Over" else -cl["total"]
    pw, pp = cover_probs(mean, -float(b["line"]) if sel == "Over" else float(b["line"]), sigma["total"]); return pw / (pw + 1 - pw - pp)

def clv_points(b, cl, g):
    """Points gained vs the closing number on spreads and totals (positive = I got the better number)."""
    if b["bet_type"] == "spread" and cl.get("spread_home") is not None:
        close_line = cl["spread_home"] if b["selection"] == g["home"] else -cl["spread_home"]
        return round(float(b["line"]) - close_line, 2)
    if b["bet_type"] == "total" and cl.get("total") is not None:
        return round((cl["total"] - float(b["line"])) if b["selection"] == "Over" else (float(b["line"]) - cl["total"]), 2)
    return None

def grade_log(name, store, sig):
    """Grade open bets in one log (bets.csv or bets_early.csv): result, profit, closing line and odds, CLV."""
    bets = read(name)
    for b in bets:
        if b["result"]: continue
        sport, gid = b["sport"], b["bet_id"].split("-")[4]
        g = store[sport].get(gid)
        if not g or g["status"] != "STATUS_FINAL": continue
        res, pr = grade(b["bet_type"], b["selection"], b["line"], b["odds_american"], g["home"], g["away"], g["home_score"], g["away_score"])
        b["result"] = res; b["profit_units"] = round(pr * float(b["units"]), 3)
        cl = closing_for(sport, gid, g)
        if cl:
            sg = sig.get(sport, {"margin": 12.0, "total": 15.0})
            if b["bet_type"] == "moneyline": b["closing_line"], b["closing_odds"] = "", cl["ml_home"] if b["selection"] == g["home"] else cl["ml_away"]
            elif b["bet_type"] == "spread":
                sh = cl.get("spread_home"); b["closing_line"] = (sh if b["selection"] == g["home"] else -sh) if sh is not None else ""
                b["closing_odds"] = cl["spread_home_odds"] if b["selection"] == g["home"] else cl["spread_away_odds"]
            else:
                b["closing_line"] = cl.get("total", ""); b["closing_odds"] = cl["over_odds"] if b["selection"] == "Over" else cl["under_odds"]
            c = clv_prob(b, cl, sg, g)
            if c is not None: b["clv"] = round(c - float(b["market_novig_prob"]), 4)
            if name == "early":
                p = clv_points(b, cl, g)
                if p is not None: b["clv_points"] = p
    write(name, bets)
    return bets

def line(label, day, bets):
    d = [b for b in bets if b["date"] == day and b["result"]]
    w = sum(b["result"] == "W" for b in d); l = sum(b["result"] == "L" for b in d); p = len(d) - w - l
    allg = [b for b in bets if b["result"]]; total = sum(float(b["profit_units"]) for b in allg)
    open_n = sum(1 for b in bets if not b["result"])
    clvs = [float(b["clv"]) for b in allg if b.get("clv") not in (None, "")]
    print(f"{label} {day}: {w}-{l}-{p} on {len(d)} bets, {sum(float(b['profit_units']) for b in d):+.2f} units. "
          f"Running: {sum(b['result']=='W' for b in allg)}-{sum(b['result']=='L' for b in allg)}-{sum(b['result']=='P' for b in allg)}, {total:+.2f} units, "
          f"bankroll {100+total:.2f}, avg CLV {('%+.2f%%' % (100 * sum(clvs) / len(clvs))) if clvs else 'n/a'}. Still open: {open_n}.")
    for b in d: print(f"  {b['result']} {b['profit_units']:>6} {b['game']} | {b['selection']} {b['bet_type']} {b['line']} @{b['odds_american']} | clv {b['clv']}"
                      + (f" | clv pts {b['clv_points']}" if b.get("clv_points") not in (None, "") else ""))
    return total

def main():
    with run_lock(): _main()

def _main():
    day = sys.argv[1] if len(sys.argv) > 1 else str(ct_now().date() - dt.timedelta(days=1))
    for s in SPORTS: fetch_scores.run(s)
    sig = json.load(open(os.path.join(DATA, "sigma.json"))) if os.path.exists(os.path.join(DATA, "sigma.json")) else {}
    store = {s: {g["game_id"]: g for g in json.load(open(os.path.join(DATA, f"{s}_games.json")))} for s in SPORTS}
    games = read("games")
    for r in games:
        g = store[r["sport"]].get(r["game_id"])
        if g and g["status"] == "STATUS_FINAL" and not r["final_home"]:
            r["final_away"], r["final_home"] = g["away_score"], g["home_score"]
    write("games", games)
    bets = grade_log("bets", store, sig)
    early = grade_log("early", store, sig)
    total = line("Main log (v2 rules)", day, bets)
    early_total = line("Opener log (snapshot.py)", day, early)
    json.dump(dict(start=100, current=round(100 + total, 3), early_current=round(100 + early_total, 3), unit="units", updated=str(ct_now().date()),
                   note="PAPER bankroll only. current = start + sum(profit_units) in bets.csv; early_current = same for bets_early.csv."),
              open(os.path.join(BASE, "bankroll.json"), "w"), indent=2)

if __name__ == "__main__":
    main()
