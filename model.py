"""Wilem v1 model: ridge power ratings from scoring margins (+ totals ratings), home edge, NBA back-to-back.
PAPER ONLY. See model-notes.md for the why."""
import json, os, math, datetime as dt
import numpy as np
from common import *

# ---- per-sport settings (hand-set starting points; lambda is tuned by cross-validation) ----
CFG = {
    "nfl": dict(clip=28, min_games=0, rest=False),
    "nba": dict(clip=30, min_games=0, rest=True),
    "cfb": dict(clip=35, min_games=6, rest=False),   # drops FCS teams (few games vs FBS)
    "cbb": dict(clip=30, min_games=3, rest=False),   # drops non-D1 teams that ESPN lists
}
LAMBDAS = [0.5, 1, 2, 4, 8, 16, 32, 64, 128]
# Home-edge prior (points) and how hard we pull toward it (in "games" of evidence). Pure-data HFA is noisy in a ~180-game NFL sample.
HFA_PRIOR = {"nfl": (1.5, 60), "nba": (2.0, 60), "cfb": (2.5, 60), "cbb": (3.5, 60)}

def load_games(sport):
    g = json.load(open(os.path.join(DATA, f"{sport}_games.json")))
    for x in g:
        x["ct"] = to_ct(x["date_utc"])
        x["day"] = x["ct"].date()
    return g

def add_rest(games):
    """Days since each team's previous game (CT calendar days). 1 = back-to-back. None = first game seen."""
    last = {}
    for g in sorted(games, key=lambda x: x["date_utc"]):
        if g["status"] in ("STATUS_POSTPONED", "STATUS_CANCELED"):
            g["h_rest"] = g["a_rest"] = None; continue
        for side in ("home", "away"):
            tid = g[side + "_id"]
            g[side[0] + "_rest"] = (g["day"] - last[tid]).days if tid in last else None
        last[g["home_id"]] = last[g["away_id"]] = g["day"]
    return games

def b2b(r):
    return 1.0 if r == 1 else 0.0

def ridge(X, y, pen, w=None):
    w = np.ones(len(y)) if w is None else w
    A = X.T @ (X * w[:, None]) + np.diag(pen)
    return np.linalg.solve(A, X.T @ (y * w))

class Model:
    def __init__(self, sport):
        self.sport = sport
        self.cfg = CFG[sport]

    # -- design matrices --
    def _rows(self, games):
        T = len(self.teams); n = len(games)
        Xm = np.zeros((n, T + 1 + (1 if self.cfg["rest"] else 0)))     # teams | home | b2b diff
        Xt = np.zeros((n, T + 1 + (1 if self.cfg["rest"] else 0)))     # teams | const | b2b sum
        for i, g in enumerate(games):
            h, a = self.idx[g["home_id"]], self.idx[g["away_id"]]
            Xm[i, h], Xm[i, a] = 1, -1
            Xm[i, T] = 0.0 if g["neutral"] else 1.0
            Xt[i, h], Xt[i, a] = 1, 1
            Xt[i, T] = 1.0
            if self.cfg["rest"]:
                Xm[i, T + 1] = b2b(g.get("h_rest")) - b2b(g.get("a_rest"))
                Xt[i, T + 1] = b2b(g.get("h_rest")) + b2b(g.get("a_rest"))
        return Xm, Xt

    def _pen(self, lam, T):
        pm = np.full(T + 1 + (1 if self.cfg["rest"] else 0), lam, dtype=float)
        pm[T] = HFA_PRIOR[self.sport][1]   # home edge: shrunk toward the prior (we regress on the deviation from it)
        if self.cfg["rest"]: pm[T + 1] = 20.0   # b2b effect: mild shrink, few observations
        return pm

    def fit(self, games, lam=None, keep=None):
        games = [g for g in games if g["completed"] and g["home_score"] is not None and g["status"] == "STATUS_FINAL"]
        cnt = {}
        for g in games:
            for s in ("home_id", "away_id"): cnt[g[s]] = cnt.get(g[s], 0) + 1
        keep_arg = keep
        keep = {t for t, c in cnt.items() if c >= self.cfg["min_games"]}
        p = os.path.join(DATA, "cbb_d1_teams.json")
        if self.sport == "cbb" and os.path.exists(p):
            keep = set(json.load(open(p)))
        if keep_arg is not None: keep = set(keep_arg)
        self.keep = keep
        # teams outside the set (FCS / non-D1) are pooled into one pseudo-team "OTHER" so their games still inform the ratings
        pooled = []
        for g in games:
            g = dict(g)
            for s in ("home", "away"):
                if g[s + "_id"] not in keep: g[s + "_id"] = "OTHER"
            pooled.append(g)
        games = pooled
        used = {g[s] for g in games for s in ("home_id", "away_id")}
        self.teams = sorted(used); self.idx = {t: i for i, t in enumerate(self.teams)}
        self.names = {"OTHER": "(non-D1/FCS pool)"}
        for g in games:
            for s in ("home", "away"):
                if g[s + "_id"] != "OTHER": self.names[g[s + "_id"]] = g[s]
        T = len(self.teams)
        Xm, Xt = self._rows(games)
        ym = np.array([g["home_score"] - g["away_score"] for g in games], float)
        yt = np.array([g["home_score"] + g["away_score"] for g in games], float)
        self.hfa0 = HFA_PRIOR[self.sport][0]
        home_flag = Xm[:, T]
        ymc = np.clip(ym, -self.cfg["clip"], self.cfg["clip"]) - self.hfa0 * home_flag   # fit deviation from prior home edge
        self.n = len(games)
        if lam is None:
            lam = self.tune(Xm, Xt, ymc, ym, yt, T)
        self.lam = lam
        bm = ridge(Xm, ymc, self._pen(lam["m"], T))
        pt = self._pen(lam["t"], T); pt[T] = 1e-6
        if self.cfg["rest"]: pt[T + 1] = 20.0
        bt = ridge(Xt, yt, pt)
        self.rating = bm[:T]; self.hfa = bm[T] + self.hfa0; self.rest_m = bm[T + 1] if self.cfg["rest"] else 0.0
        self.pace = bt[:T]; self.mu = bt[T]; self.rest_t = bt[T + 1] if self.cfg["rest"] else 0.0
        return self

    def tune(self, Xm, Xt, ymc, ym, yt, T, folds=5, seed=7):
        rng = np.random.default_rng(seed)
        n = len(ym); fold = rng.integers(0, folds, n)
        res = {}
        for kind, X, y_fit, y_true in (("m", Xm, ymc, ym), ("t", Xt, yt, yt)):
            best = None
            for lam in LAMBDAS:
                pen = self._pen(lam, T)
                if kind == "t":
                    pen[T] = 1e-6
                    if self.cfg["rest"]: pen[T + 1] = 20.0
                oof = np.zeros(n)
                for f in range(folds):
                    tr, te = fold != f, fold == f
                    b = ridge(X[tr], y_fit[tr], pen)
                    oof[te] = X[te] @ b
                if kind == "m": oof = oof  # (prior added back below)
                off = self.hfa0 * Xm[:, T] if kind == "m" else 0.0
                mse = np.mean((oof + off - y_true) ** 2)
                if best is None or mse < best[0]: best = (mse, lam, oof)
            res[kind] = best[1]
            off = self.hfa0 * Xm[:, T] if kind == "m" else 0.0
            setattr(self, "sigma_" + kind, float(np.std(best[2] + off - y_true, ddof=0)))
            setattr(self, "oof_mae_" + kind, float(np.mean(np.abs(best[2] + off - y_true))))
        return res

    # -- prediction --
    def rated(self, tid): return tid in self.idx

    def predict(self, g):
        """Returns (pred_margin_home, pred_total) or None if a team is unrated."""
        if not (self.rated(g["home_id"]) and self.rated(g["away_id"])): return None
        h, a = self.idx[g["home_id"]], self.idx[g["away_id"]]
        m = (0.0 if g["neutral"] else self.hfa) + self.rating[h] - self.rating[a]
        t = self.mu + self.pace[h] + self.pace[a]
        if self.cfg["rest"]:
            hb, ab = b2b(g.get("h_rest")), b2b(g.get("a_rest"))
            m += self.rest_m * (hb - ab); t += self.rest_t * (hb + ab)
        return m, t

    def top(self, k=10):
        order = np.argsort(-self.rating)
        return [(self.names[self.teams[i]], round(float(self.rating[i]), 1)) for i in order[:k]], \
               [(self.names[self.teams[i]], round(float(self.rating[i]), 1)) for i in order[::-1][:k]]

    def summary(self):
        return dict(sport=self.sport, games=self.n, teams=len(self.teams), lam_margin=self.lam["m"], lam_total=self.lam["t"],
                    home_edge=round(float(self.hfa), 2), mean_total=round(float(self.mu), 1),
                    sigma_margin=round(self.sigma_m, 2), sigma_total=round(self.sigma_t, 2),
                    oof_mae_margin=round(self.oof_mae_m, 2), oof_mae_total=round(self.oof_mae_t, 2),
                    b2b_margin=round(float(self.rest_m), 2), b2b_total=round(float(self.rest_t), 2))

def fit_all(sports=None):
    out = {}
    for s in (sports or SPORTS):
        games = add_rest(load_games(s))
        out[s] = (Model(s).fit(games), games)
    return out

if __name__ == "__main__":
    for s, (m, games) in fit_all().items():
        print(json.dumps(m.summary()))
        t, b = m.top(8)
        print("  top:", t); print("  bottom:", b)
