"""How much does the model add on top of the closing line? Regress actual margin/total on market and (model - market)."""
import numpy as np, sys, json
from backtest import run
from common import *
for s in (sys.argv[1:] or SPORTS):
    try: rows, bets, full = run(s)
    except FileNotFoundError: continue
    r = lambda k: np.array([x[k] for x in rows], float)
    out = {"sport": s, "n": len(rows)}
    for nm, a, b, y in (("margin", "pm", "mkt_m", "margin"), ("total", "pt", "mkt_t", "tot")):
        pm, mk, yy = r(a), r(b), r(y); ok = ~np.isnan(mk)
        pm, mk, yy = pm[ok], mk[ok], yy[ok]
        X = np.column_stack([np.ones(len(yy)), mk, pm - mk])
        beta, *_ = np.linalg.lstsq(X, yy, rcond=None)
        res = yy - X @ beta; cov = np.linalg.inv(X.T @ X) * res.var(ddof=3)
        out[nm] = dict(w_on_market=round(beta[1], 2), w_on_model_minus_market=round(beta[2], 2), se=round(float(np.sqrt(cov[2, 2])), 2))
        for w in (0, 0.15, 0.25, 0.35, 0.5, 1.0):
            out[nm][f"mae_w{w}"] = round(float(np.mean(np.abs(mk + w * (pm - mk) - yy))), 2)
    print(json.dumps(out))
