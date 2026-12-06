"""CSV log helpers (bets.csv, games.csv) + grading. PAPER ONLY."""
import csv, os
from common import *
from edges import american_to_dec

BET_COLS = "bet_id,date,sport,game,bet_type,selection,line,odds_american,units,my_prob,market_novig_prob,edge,line_source,closing_line,closing_odds,clv,result,profit_units".split(",")
GAME_COLS = "date,sport,game_id,away,home,start_time_ct,spread_home,total,ml_home,ml_away,line_source,model_spread_home,model_total,model_home_prob,bet_taken,final_away,final_home".split(",")
# Opener strategy (snapshot.py): same columns plus when the line was first seen, when the bet was logged, and the weights used.
EARLY_COLS = BET_COLS[:12] + ["ev"] + BET_COLS[12:16] + ["clv_points"] + BET_COLS[16:] + ["line_first_seen_ct", "logged_ct", "hours_to_start", "weight_m", "weight_t"]
PATHS = {"bets": (os.path.join(BASE, "bets.csv"), BET_COLS, "bet_id"), "games": (os.path.join(BASE, "games.csv"), GAME_COLS, "game_id"),
         "early": (os.path.join(BASE, "bets_early.csv"), EARLY_COLS, "bet_id")}

def read(name):
    path, cols, key = PATHS[name]
    if not os.path.exists(path): return []
    with open(path, newline="") as f: return list(csv.DictReader(f))

def write(name, rows):
    path, cols, key = PATHS[name]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore"); w.writeheader()
        for r in rows: w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in cols})

def upsert(name, new_rows, overwrite_fields=None):
    """Insert rows by key. If the key exists, update only 'overwrite_fields' (default: never touch an existing row)."""
    _, cols, key = PATHS[name]
    rows = read(name); by = {r[key]: r for r in rows}
    for n in new_rows:
        k = str(n[key])
        if k in by:
            for f in (overwrite_fields or []): 
                if n.get(f) is not None: by[k][f] = n[f]
        else:
            r = {c: ("" if n.get(c) is None else n.get(c)) for c in cols}; rows.append(r); by[k] = r
    write(name, rows)

def grade(bet_type, selection, line, odds, home, away, hs, as_):
    """Returns (result 'W'/'L'/'P', profit per 1 unit staked)."""
    margin = hs - as_
    if bet_type == "moneyline":
        won = (margin > 0) if selection == home else (margin < 0)
        res = "P" if margin == 0 else ("W" if won else "L")
    elif bet_type == "spread":
        s = (margin if selection == home else -margin) + float(line)
        res = "P" if s == 0 else ("W" if s > 0 else "L")
    else:
        s = (hs + as_ - float(line)) * (1 if selection == "Over" else -1)
        res = "P" if s == 0 else ("W" if s > 0 else "L")
    return res, ({"W": american_to_dec(float(odds)) - 1, "L": -1.0, "P": 0.0})[res]
