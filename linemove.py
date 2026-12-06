"""Does the model know where the line is going? (PAPER ONLY research.)
Needs data/<sport>_opening.json (fetch_opening.py) and data/<sport>_closing.json (fetch_closing.py).

For each completed game, ratings are refit walk-forward (games before that week only), then:
 1. Movement test: regress (close - open) on (model - open). A clearly positive coefficient means the line tends to move toward
    the model after it opens, i.e. betting the open in the model's direction gets a better number than the close.
 2. Accuracy: average miss vs the final result for the open, the close and the model.
 3. Bet-at-open simulation: the v2 rules (edges.evaluate / pick_bet) priced at the OPENING line, graded on the result,
    plus closing-line value: points gained on spreads/totals and no-vig probability gained on moneylines.
Usage: python3 linemove.py [sport ...] [--w 0.25] [--lag DAYS]
--lag drops the last DAYS of games from each fit, to check that an opener posted early (a look-ahead line) is not being
"predicted" by a model that saw games the opener did not."""
import json, os, sys, argparse, datetime as dt
import numpy as np
from common import *
from model import Model, add_rest, load_games
from edges import evaluate, pick_bet, devig
from backtest import market_sigmas, START, MIN_SIGMA_GAMES
from logs import grade

def reg(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    X = np.column_stack([np.ones(len(x)), x]); b, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ b; se = float(np.sqrt(np.linalg.inv(X.T @ X)[1, 1] * res.var(ddof=2)))
    return dict(coef=round(float(b[1]), 3), se=round(se, 3), n=len(x))

def clv(b, op, cl, home):
    """Closing-line value for a bet placed at the open. Spreads/totals: points gained. Moneyline: no-vig prob gained."""
    if b["bet_type"] == "spread":
        my_line = b["line"]; close_line = cl["spread_home"] if b["selection"] == home else -cl["spread_home"]
        return "pts", my_line - close_line
    if b["bet_type"] == "total":
        return "pts", (cl["total"] - b["line"]) if b["selection"] == "Over" else (b["line"] - cl["total"])
    if cl.get("ml_home") is None or cl.get("ml_away") is None: return None, None
    ch, ca = devig(cl["ml_home"], cl["ml_away"])
    return "prob", (ch if b["selection"] == home else ca) - b["novig"]

def study(sport, w, lag=0):
    op_p, cl_p = os.path.join(DATA, f"{sport}_opening.json"), os.path.join(DATA, f"{sport}_closing.json")
    if not (os.path.exists(op_p) and os.path.exists(cl_p)): return None
    opening, closing = json.load(open(op_p)), json.load(open(cl_p))
    games = add_rest(load_games(sport)); full = Model(sport).fit(games)
    done = [g for g in games if g["status"] == "STATUS_FINAL"]
    ok = lambda d: d and d != "ERR"
    pairs = [(g, opening.get(g["game_id"]), closing.get(g["game_id"])) for g in done]
    pairs = [(g, o, c) for g, o, c in pairs if ok(o) and ok(c) and o.get("spread_home_open") is not None and c.get("spread_home") is not None]
    with_cl = [(g, c) for g, o, c in pairs]
    rows, bets = [], []
    wk, last = dt.date.fromisoformat(START[sport]), max(g["day"] for g in done)
    while wk <= last:
        wk_end = wk + dt.timedelta(days=7)
        prior = [(g, c) for g, c in with_cl if g["day"] < wk]
        if len(prior) >= MIN_SIGMA_GAMES:
            sig_m, sig_t, sig_ml = market_sigmas(prior)
            m = Model(sport).fit([g for g in done if g["day"] < wk - dt.timedelta(days=lag)], keep=full.keep)
            for g, o, c in pairs:
                if not (wk <= g["day"] < wk_end): continue
                p = m.predict(g)
                if p is None: continue
                rows.append(dict(model_m=p[0], model_t=p[1], open_m=-o["spread_home_open"], close_m=-c["spread_home"],
                                 open_t=o.get("total_open"), close_t=c.get("total"),
                                 margin=g["home_score"] - g["away_score"], tot=g["home_score"] + g["away_score"]))
                mk = dict(spread_home=o["spread_home_open"], spread_home_odds=o.get("spread_home_odds_open") or -110,
                          spread_away_odds=o.get("spread_away_odds_open") or -110, total=o.get("total_open"),
                          over_odds=o.get("over_odds_open") or -110, under_odds=o.get("under_odds_open") or -110,
                          ml_home=o.get("ml_home_open"), ml_away=o.get("ml_away_open"))
                b, _ = pick_bet(evaluate(p[0], p[1], w, sig_m, sig_t or sig_m, mk, g["home"], g["away"], sig_ml=sig_ml))
                if not b: continue
                res, pr = grade(b["bet_type"], b["selection"], b["line"], b["odds"], g["home"], g["away"], g["home_score"], g["away_score"])
                kind, val = clv(b, o, c, g["home"])
                b.update(result=res, profit=pr * b["units"], clv_kind=kind, clv=val); bets.append(b)
        wk = wk_end
    if not rows: return dict(sport=sport, games=0)
    R = {k: np.array([r[k] if r[k] is not None else np.nan for r in rows], float) for k in rows[0]}
    t_ok = ~np.isnan(R["open_t"]) & ~np.isnan(R["close_t"])
    out = dict(sport=sport, games=len(rows),
               avg_abs_move_spread=round(float(np.mean(np.abs(R["close_m"] - R["open_m"]))), 2),
               move_vs_model_gap_margin=reg(R["model_m"] - R["open_m"], R["close_m"] - R["open_m"]),
               move_vs_model_gap_total=reg((R["model_t"] - R["open_t"])[t_ok], (R["close_t"] - R["open_t"])[t_ok]),
               result_vs_model_gap_margin=reg(R["model_m"] - R["open_m"], R["margin"] - R["open_m"]),
               mae_margin=dict(open=round(float(np.mean(np.abs(R["open_m"] - R["margin"]))), 2),
                               close=round(float(np.mean(np.abs(R["close_m"] - R["margin"]))), 2),
                               model=round(float(np.mean(np.abs(R["model_m"] - R["margin"]))), 2)))
    if bets:
        st = sum(b["units"] for b in bets); pr = sum(b["profit"] for b in bets)
        pts = [b["clv"] for b in bets if b["clv_kind"] == "pts"]; prb = [b["clv"] for b in bets if b["clv_kind"] == "prob"]
        out["bet_at_open"] = dict(bets=len(bets), staked=round(st, 1), profit=round(pr, 2), roi=round(pr / st, 3),
                                  avg_clv_points=round(float(np.mean(pts)), 2) if pts else None, n_points=len(pts),
                                  beat_close_share=round(float(np.mean([v > 0 for v in pts])), 3) if pts else None,
                                  avg_clv_prob=round(float(np.mean(prb)), 4) if prb else None, n_prob=len(prb))
    return out

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("sports", nargs="*"); ap.add_argument("--w", type=float, default=0.25); ap.add_argument("--lag", type=int, default=0)
    a = ap.parse_args()
    for s in (a.sports or SPORTS):
        o = study(s, a.w, a.lag)
        print(json.dumps(o) if o else f'{{"sport": "{s}", "note": "no opening or closing file yet"}}')
