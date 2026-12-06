"""Does the model know where the line is going? And the bet-the-opener strategy built on it. (PAPER ONLY research.)
Needs data/<sport>_opening.json (fetch_opening.py) and data/<sport>_closing.json (fetch_closing.py).

For each completed game, ratings are refit walk-forward (games before that week only, minus --lag days), then:
 1. Movement test: regress (close - open) on (model - open). A clearly positive coefficient means the line tends to move toward
    the model after it opens, i.e. betting the open in the model's direction gets a better number than the close.
 2. Accuracy: average miss vs the final result for the open, the close and the model.
 3. Fixed-weight bet-at-open simulation (--w), v2 rules priced at the OPENING line.
 4. Opener strategy (what snapshot.py does live): blend weight per sport and market = the movement coefficient, estimated
    ONLY from earlier weeks, and only used when it clears the gate (>= MIN_N games, coefficient >= GATE_T standard errors).
    Graded on results, plus closing-line value: points gained on spreads/totals, no-vig probability gained on moneylines.

Usage: python3 linemove.py [sport ...] [--w 0.25] [--lag DAYS] [--write-weights]
--lag drops the last DAYS of games from each fit, to check that an opener posted early (a look-ahead line) is not being
"predicted" by a model that saw games the opener did not. Default 7 (the conservative setting the strategy uses).
--write-weights saves the full-season movement weights (lag 7) to data/early_weights.json for snapshot.py."""
import json, os, sys, argparse, datetime as dt
import numpy as np
from common import *
from model import Model, add_rest, load_games
from edges import evaluate, pick_bet, devig
from backtest import market_sigmas, START, MIN_SIGMA_GAMES
from logs import grade

LAG = 7          # days of games dropped from each fit, for the strategy and the saved weights
MIN_N = 60       # games needed before a sport's weight is estimated
GATE_T = 3.0     # weight is used only when coefficient / standard error >= this
W_CAP = 0.8      # never trust the model more than this, even if the line usually moves most of the way

def reg(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    X = np.column_stack([np.ones(len(x)), x]); b, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ b; se = float(np.sqrt(np.linalg.inv(X.T @ X)[1, 1] * res.var(ddof=2)))
    return dict(coef=round(float(b[1]), 3), se=round(se, 3), n=len(x))

def clv(b, cl, home):
    """Closing-line value for a bet placed at the open. Spreads/totals: points gained. Moneyline: no-vig prob gained."""
    if b["bet_type"] == "spread":
        close_line = cl["spread_home"] if b["selection"] == home else -cl["spread_home"]
        return "pts", b["line"] - close_line
    if b["bet_type"] == "total":
        if cl.get("total") is None: return None, None
        return "pts", (cl["total"] - b["line"]) if b["selection"] == "Over" else (b["line"] - cl["total"])
    if cl.get("ml_home") is None or cl.get("ml_away") is None: return None, None
    ch, ca = devig(cl["ml_home"], cl["ml_away"])
    return "prob", (ch if b["selection"] == home else ca) - b["novig"]

def weights_from(recs):
    """Movement weights from (model, open, close) records. 0 for a market that doesn't clear the gate."""
    out = dict(n=len(recs), m=0.0, t=0.0)
    if len(recs) < MIN_N: return out
    gm = reg([r["model_m"] - r["open_m"] for r in recs], [r["close_m"] - r["open_m"] for r in recs])
    rt = [r for r in recs if r["open_t"] is not None and r["close_t"] is not None]
    gt = reg([r["model_t"] - r["open_t"] for r in rt], [r["close_t"] - r["open_t"] for r in rt]) if len(rt) >= MIN_N else dict(coef=0, se=1, n=len(rt))
    out.update(m_coef=gm["coef"], m_se=gm["se"], t_coef=gt["coef"], t_se=gt["se"])
    if gm["coef"] > 0 and gm["coef"] >= GATE_T * gm["se"]: out["m"] = round(min(W_CAP, gm["coef"]), 3)
    if gt["coef"] > 0 and gt["coef"] >= GATE_T * gt["se"]: out["t"] = round(min(W_CAP, gt["coef"]), 3)
    return out

def open_market(o):
    return dict(spread_home=o["spread_home_open"], spread_home_odds=o.get("spread_home_odds_open") or -110,
                spread_away_odds=o.get("spread_away_odds_open") or -110, total=o.get("total_open"),
                over_odds=o.get("over_odds_open") or -110, under_odds=o.get("under_odds_open") or -110,
                ml_home=o.get("ml_home_open"), ml_away=o.get("ml_away_open"))

def collect(sport, lag):
    """Week-by-week records: model (fit on games before the week minus lag days), open, close, result, curve widths."""
    op_p, cl_p = os.path.join(DATA, f"{sport}_opening.json"), os.path.join(DATA, f"{sport}_closing.json")
    if not (os.path.exists(op_p) and os.path.exists(cl_p)): return None
    opening, closing = json.load(open(op_p)), json.load(open(cl_p))
    games = add_rest(load_games(sport)); full = Model(sport).fit(games)
    done = [g for g in games if g["status"] == "STATUS_FINAL"]
    ok = lambda d: d and d != "ERR"
    pairs = [(g, opening.get(g["game_id"]), closing.get(g["game_id"])) for g in done]
    pairs = [(g, o, c) for g, o, c in pairs if ok(o) and ok(c) and o.get("spread_home_open") is not None and c.get("spread_home") is not None]
    pairs = [(g, o, c) for g, o, c in pairs if "live" not in (o.get("provider") or "").lower()]   # in-game prices are not openers
    with_cl = [(g, c) for g, o, c in pairs]
    weeks = []
    wk, last = dt.date.fromisoformat(START[sport]), max(g["day"] for g in done)
    while wk <= last:
        wk_end = wk + dt.timedelta(days=7)
        prior = [(g, c) for g, c in with_cl if g["day"] < wk]
        recs = []
        if len(prior) >= MIN_SIGMA_GAMES:
            sig = market_sigmas(prior)
            m = Model(sport).fit([g for g in done if g["day"] < wk - dt.timedelta(days=lag)], keep=full.keep)
            for g, o, c in pairs:
                if not (wk <= g["day"] < wk_end): continue
                p = m.predict(g)
                if p is None: continue
                recs.append(dict(g=g, o=o, c=c, sig=sig, model_m=p[0], model_t=p[1], open_m=-o["spread_home_open"], close_m=-c["spread_home"],
                                 open_t=o.get("total_open"), close_t=c.get("total"),
                                 margin=g["home_score"] - g["away_score"], tot=g["home_score"] + g["away_score"]))
        weeks.append(recs)
        wk = wk_end
    return weeks

def simulate(weeks, weight_fn):
    """Bet at the open with weights from weight_fn(earlier_records) -> (w_margin, w_total). Returns graded bets."""
    bets, seen = [], []
    for recs in weeks:
        wm, wt = weight_fn(seen)
        for r in recs:
            g, (sig_m, sig_t, sig_ml) = r["g"], r["sig"]
            if wm == 0 and wt == 0: continue
            b, _ = pick_bet(evaluate(r["model_m"], r["model_t"], wm, sig_m, sig_t or sig_m, open_market(r["o"]), g["home"], g["away"], sig_ml=sig_ml, w_t=wt))
            if not b: continue
            res, pr = grade(b["bet_type"], b["selection"], b["line"], b["odds"], g["home"], g["away"], g["home_score"], g["away_score"])
            kind, val = clv(b, r["c"], g["home"])
            b.update(result=res, profit=pr * b["units"], clv_kind=kind, clv=val, wm=wm, wt=wt, day=str(g["day"]), provider=r["o"].get("provider")); bets.append(b)
        seen += recs
    return bets

def bet_summary(bets):
    if not bets: return dict(bets=0)
    st = sum(b["units"] for b in bets); pr = sum(b["profit"] for b in bets)
    pts = [b["clv"] for b in bets if b["clv_kind"] == "pts"]; prb = [b["clv"] for b in bets if b["clv_kind"] == "prob"]
    by = {}
    for b in bets: by[b["bet_type"]] = by.get(b["bet_type"], 0) + 1
    return dict(bets=len(bets), by_type=by, staked=round(st, 1), profit=round(pr, 2), roi=round(pr / st, 3),
                avg_clv_points=round(float(np.mean(pts)), 2) if pts else None, n_points=len(pts),
                beat_close_share=round(float(np.mean([v > 0 for v in pts])), 3) if pts else None,
                avg_clv_prob=round(float(np.mean(prb)), 4) if prb else None, n_prob=len(prb))

def study(sport, w, lag=LAG):
    weeks = collect(sport, lag)
    if weeks is None: return None
    rows = [r for wk in weeks for r in wk]
    if not rows: return dict(sport=sport, games=0)
    R = {k: np.array([r[k] if r[k] is not None else np.nan for r in rows], float)
         for k in ("model_m", "model_t", "open_m", "close_m", "open_t", "close_t", "margin", "tot")}
    t_ok = ~np.isnan(R["open_t"]) & ~np.isnan(R["close_t"])
    out = dict(sport=sport, games=len(rows), lag_days=lag,
               avg_abs_move_spread=round(float(np.mean(np.abs(R["close_m"] - R["open_m"]))), 2),
               move_vs_model_gap_margin=reg(R["model_m"] - R["open_m"], R["close_m"] - R["open_m"]),
               move_vs_model_gap_total=reg((R["model_t"] - R["open_t"])[t_ok], (R["close_t"] - R["open_t"])[t_ok]),
               result_vs_model_gap_margin=reg(R["model_m"] - R["open_m"], R["margin"] - R["open_m"]),
               mae_margin=dict(open=round(float(np.mean(np.abs(R["open_m"] - R["margin"]))), 2),
                               close=round(float(np.mean(np.abs(R["close_m"] - R["margin"]))), 2),
                               model=round(float(np.mean(np.abs(R["model_m"] - R["margin"]))), 2)))
    out[f"bet_at_open_fixed_w{w}"] = bet_summary(simulate(weeks, lambda seen: (w, w)))
    def wf(seen):
        x = weights_from(seen); return x["m"], x["t"]
    out["opener_strategy_walkforward"] = bet_summary(simulate(weeks, wf))
    out["weights_full_season"] = weights_from(rows)
    return out

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("sports", nargs="*"); ap.add_argument("--w", type=float, default=0.25)
    ap.add_argument("--lag", type=int, default=LAG); ap.add_argument("--write-weights", action="store_true")
    a = ap.parse_args()
    saved = {}
    for s in (a.sports or SPORTS):
        o = study(s, a.w, a.lag)
        print(json.dumps(o) if o else f'{{"sport": "{s}", "note": "no opening or closing file yet"}}')
        if o and o.get("games"):
            saved[s] = {k: o["weights_full_season"].get(k) for k in ("m", "t", "n", "m_coef", "m_se", "t_coef", "t_se")}
    if a.write_weights:
        if a.lag != LAG: sys.exit(f"--write-weights needs --lag {LAG}")
        json.dump(dict(updated=str(ct_now().date()), lag_days=LAG, gate=f"coef >= {GATE_T} SE, n >= {MIN_N}, cap {W_CAP}",
                       note="m = blend weight for spreads and moneylines at the opener, t = totals. 0 = market off.", sports=saved),
                  open(os.path.join(DATA, "early_weights.json"), "w"), indent=2)
        print("wrote data/early_weights.json")
