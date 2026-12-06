"""Walk-forward backtest vs ESPN/DraftKings CLOSING lines (from the summary 'pickcenter').
For each week: refit ratings on games BEFORE that week only, predict that week, compare with the close, grade 'would-have-bet'.
Caveats (also in model-notes.md): closing prices are the best the market ever offers (harder to beat than what we'd get earlier);
ridge strength (lambda) and sigma come from a full-season CV, a small leak; small samples -> huge error bars."""
import json, os, sys, datetime as dt
import numpy as np
from common import *
from model import *
from edges import *
from logs import grade

BLEND_W = 0.25
START = {"nfl": "2026-10-08", "nba": "2026-11-15", "cfb": "2026-09-27", "cbb": "2026-11-20"}

def run(sport, min_edge=MIN_EDGE, max_edge=MAX_EDGE, w=None):
    """w = weight on the model when blending with the market (0 = just the market line, 1 = pure model)."""
    w = BLEND_W if w is None else w
    games = add_rest(load_games(sport))
    closing = json.load(open(os.path.join(DATA, f"{sport}_closing.json")))
    full = Model(sport).fit(games)
    lam = full.lam
    done = [g for g in games if g["status"] == "STATUS_FINAL"]
    days = sorted({g["day"] for g in done})
    d0 = dt.date.fromisoformat(START[sport]); last = days[-1]
    recs = []
    wk = d0
    while wk <= last:
        wk_end = wk + dt.timedelta(days=7)
        m = Model(sport).fit([g for g in done if g["day"] < wk], lam=lam, keep=full.keep)
        for g in done:
            if not (wk <= g["day"] < wk_end): continue
            cl = closing.get(g["game_id"])
            if not cl or cl == "ERR" or cl.get("spread_home") is None: continue
            p = m.predict(g)
            if p is None: continue
            recs.append((g, cl, p))
        wk = wk_end
    rows = [dict(pm=p[0], pt=p[1], mkt_m=-cl["spread_home"], mkt_t=cl.get("total"),
                 margin=g["home_score"] - g["away_score"], tot=g["home_score"] + g["away_score"]) for g, cl, p in recs]
    # sigma from the MARKET's own errors (what the blended number is anchored to)
    sig_m = float(np.std([r["margin"] - r["mkt_m"] for r in rows]))
    sig_t = float(np.std([r["tot"] - r["mkt_t"] for r in rows if r["mkt_t"] is not None]))
    # moneyline curve: pick the sigma that best maps the market spread to the market's own no-vig moneyline (so ML edges aren't a curve-shape artifact)
    pts = [(-cl["spread_home"], devig(cl["ml_home"], cl["ml_away"])[0]) for g, cl, p in recs if cl.get("ml_home") and cl.get("ml_away")]
    best = min(np.arange(6, 22, 0.25), key=lambda s: sum((ncdf(x / s) - y) ** 2 for x, y in pts))
    sig_ml = float(best)
    bets = []
    for g, cl, p in recs:
        mm = -cl["spread_home"]; tt = cl.get("total")
        pm = mm + w * (p[0] - mm)
        pt = (tt + w * (p[1] - tt)) if tt is not None else p[1]
        mk = dict(spread_home=cl["spread_home"], spread_home_odds=cl.get("spread_home_odds") or -110, spread_away_odds=cl.get("spread_away_odds") or -110,
                  total=tt, over_odds=cl.get("over_odds") or -110, under_odds=cl.get("under_odds") or -110,
                  ml_home=cl.get("ml_home"), ml_away=cl.get("ml_away"))
        cands = evaluate(pm, pt, sig_m, sig_t, mk, g["home"], g["away"], gap_m=p[0] - mm, gap_t=(p[1] - tt) if tt is not None else 0.0, sig_ml=sig_ml)
        good = [c for c in cands if min_edge <= c["edge"] <= max_edge]
        if not good: continue
        b = max(good, key=lambda c: c["edge"]); b["units"] = units_for_edge(b["edge"])
        res, pr = grade(b["bet_type"], b["selection"], b["line"], b["odds"], g["home"], g["away"], g["home_score"], g["away_score"])
        b.update(result=res, profit=pr * b["units"], sport=sport, day=str(g["day"])); bets.append(b)
    full.sigma_mkt = (sig_m, sig_t, sig_ml)
    return rows, bets, full

def report(sport):
    rows, bets, full = run(sport, w=BLEND_W)
    r = {k: np.array([x[k] for x in rows], float) for k in ("pm", "pt", "mkt_m", "mkt_t", "margin", "tot")}
    ok = ~np.isnan(r["mkt_t"])
    out = dict(sport=sport, games_tested=len(rows),
               mae_margin_model=round(float(np.mean(np.abs(r["pm"] - r["margin"]))), 2),
               mae_margin_market=round(float(np.mean(np.abs(r["mkt_m"] - r["margin"]))), 2),
               mae_total_model=round(float(np.mean(np.abs(r["pt"][ok] - r["tot"][ok]))), 2),
               mae_total_market=round(float(np.mean(np.abs(r["mkt_t"][ok] - r["tot"][ok]))), 2),
               model_vs_market_margin_sd=round(float(np.std(r["pm"] - r["mkt_m"])), 2))
    nb = len(bets)
    if nb:
        staked = sum(b["units"] for b in bets); prof = sum(b["profit"] for b in bets)
        w = sum(b["result"] == "W" for b in bets); l = sum(b["result"] == "L" for b in bets)
        clv = None
        by = {}
        for b in bets:
            k = b["bet_type"]; by.setdefault(k, [0, 0.0, 0.0]); by[k][0] += 1; by[k][1] += b["units"]; by[k][2] += b["profit"]
        out.update(bets=nb, record=f"{w}-{l}-{nb-w-l}", units_staked=round(staked, 1), profit_units=round(prof, 2),
                   roi=round(prof / staked, 3), by_type={k: dict(n=v[0], profit=round(v[2], 2), roi=round(v[2] / v[1], 3)) for k, v in by.items()})
    out["sigma_market_margin"] = round(full.sigma_mkt[0], 2); out["sigma_market_total"] = round(full.sigma_mkt[1], 2); out["sigma_ml"] = round(full.sigma_mkt[2], 2)
    return out, rows, bets

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument("sports", nargs="*"); ap.add_argument("--w", type=float, default=None)
    a = ap.parse_args()
    if a.w is not None: BLEND_W = a.w
    allb = []; sig = {}
    for s in (a.sports or SPORTS):
        if not os.path.exists(os.path.join(DATA, f"{s}_closing.json")): continue
        o, rows, bets = report(s); allb += bets; sig[s] = dict(margin=o['sigma_market_margin'], total=o['sigma_market_total'], ml=o['sigma_ml'])
        print(json.dumps(o))
    if a.w is None: json.dump(sig, open(os.path.join(DATA, "sigma.json"), "w"))
    if allb:
        st = sum(b["units"] for b in allb); pr = sum(b["profit"] for b in allb)
        print("ALL:", len(allb), "bets, staked", round(st, 1), "profit", round(pr, 2), "roi", round(pr / st, 3))
