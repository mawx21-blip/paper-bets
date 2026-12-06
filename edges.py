"""Turn model numbers + market prices into fair-vs-market edges. PAPER ONLY.

v2 (Dec 6, 2026): every probability is anchored to the market's own no-vig number, and the betting bar is expected value
at the actual price. See model-notes.md for the why."""
import math

MIN_EV = 0.02         # bet only when expected profit at the actual odds is >= 2% of the stake (v1 used a 2.5% no-vig edge, ~0.2% EV at -110)
FULL_EV = 0.08        # stake reaches its 2-unit cap at 8% EV
GAP_FRAC = 0.5        # skip a market when my raw number differs from the line by more than half a standard deviation (~6 pts NFL): that is news I can't see
MAX_ML_DOG = 250      # no moneyline longshots above +250
MAX_EDGE = 0.15       # bigger "edges" than this almost always mean the model is missing news (injuries, rest) -> flag, don't bet
P_FLOOR = 0.01        # anchored probabilities are kept inside [1%, 99%]

def ncdf(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))

def american_to_dec(a): return 1 + (a / 100 if a > 0 else 100 / -a)
def implied(a): return 1 / american_to_dec(a)
def devig(a1, a2):
    """Remove the book's margin (proportional method). Returns fair probs for side 1 and side 2."""
    p1, p2 = implied(a1), implied(a2)
    return p1 / (p1 + p2), p2 / (p1 + p2)

def cover_probs(mean, line, sigma):
    """P(win), P(push) for a bet that wins if X + line > 0 where X ~ Normal(mean, sigma) on integer-valued scores.
    Half-point lines can't push; whole-number lines push when X + line == 0 (continuity-corrected)."""
    x = mean + line
    if abs(line - round(line)) < 1e-9:
        pw = 1 - ncdf((0.5 - x) / sigma)
        pl = ncdf((-0.5 - x) / sigma)
        return pw, 1 - pw - pl
    pw = 1 - ncdf((0 - x) / sigma)
    return pw, 0.0

def _nopush(pw, pp): return pw / (1 - pp) if pp < 1 else 0.5

def units_for_ev(ev):
    """0.5u at the 2% EV bar, rising linearly to 2u at 8%+ EV (rounded to quarter units)."""
    u = 0.5 + (ev - MIN_EV) / (FULL_EV - MIN_EV) * 1.5
    return round(min(2.0, max(0.5, u)) * 4) / 4

def _cand(bt, sel, line, odds, other_odds, my, pp):
    """my = my win probability with pushes removed; pp = push probability. EV is per 1 unit staked at these odds."""
    nv, _ = devig(odds, other_odds)
    my = min(1 - P_FLOOR, max(P_FLOOR, my))
    pw, pl = my * (1 - pp), (1 - my) * (1 - pp)
    ev = pw * (american_to_dec(odds) - 1) - pl
    return dict(bet_type=bt, selection=sel, line=line, odds=odds, my_prob=my, novig=nv, edge=my - nv, ev=ev)

def evaluate(model_m, model_t, w, sig_m, sig_t, mk, home, away, sig_ml=None, w_t=None):
    """model_m / model_t: the RAW model margin (home minus away) and total. w: weight on the model (0 = market only).
    w_t: separate weight for totals (defaults to w). The opener strategy uses a different weight per market.
    mk: dict(spread_home, spread_home_odds, spread_away_odds, total, over_odds, under_odds, ml_home, ml_away).

    Anchoring: my probability = market no-vig probability + (curve prob at the blended number - curve prob at the market number).
    At w = 0 the shift is exactly zero, so the market can never disagree with itself (v1 found 177 'edges' at w = 0).
    Moneylines and spreads need the market spread as the anchor: no spread, no margin bets. No total, no total bets.
    Returns all candidates (not only +EV)."""
    out = []
    sh, tt = mk.get("spread_home"), mk.get("total")
    if model_m is not None and sh is not None:
        mm = -sh; pm = mm + w * (model_m - mm)
        if abs(model_m - mm) <= GAP_FRAC * sig_m:
            if mk.get("ml_home") is not None and mk.get("ml_away") is not None:
                s = sig_ml or sig_m
                d = ncdf(pm / s) - ncdf(mm / s)
                nh, na = devig(mk["ml_home"], mk["ml_away"])
                out.append(_cand("moneyline", home, None, mk["ml_home"], mk["ml_away"], nh + d, 0.0))
                out.append(_cand("moneyline", away, None, mk["ml_away"], mk["ml_home"], na - d, 0.0))
            if mk.get("spread_home_odds") is not None and mk.get("spread_away_odds") is not None:
                nh, na = devig(mk["spread_home_odds"], mk["spread_away_odds"])
                pw, pp = cover_probs(pm, sh, sig_m); pw0, pp0 = cover_probs(mm, sh, sig_m)
                out.append(_cand("spread", home, sh, mk["spread_home_odds"], mk["spread_away_odds"], nh + _nopush(pw, pp) - _nopush(pw0, pp0), pp))
                pw, pp = cover_probs(-pm, -sh, sig_m); pw0, pp0 = cover_probs(-mm, -sh, sig_m)
                out.append(_cand("spread", away, -sh, mk["spread_away_odds"], mk["spread_home_odds"], na + _nopush(pw, pp) - _nopush(pw0, pp0), pp))
    if model_t is not None and tt is not None and abs(model_t - tt) <= GAP_FRAC * sig_t \
            and mk.get("over_odds") is not None and mk.get("under_odds") is not None:
        pt = tt + (w if w_t is None else w_t) * (model_t - tt)
        no, nu = devig(mk["over_odds"], mk["under_odds"])
        pw, pp = cover_probs(pt, -tt, sig_t); pw0, pp0 = cover_probs(tt, -tt, sig_t)
        out.append(_cand("total", "Over", tt, mk["over_odds"], mk["under_odds"], no + _nopush(pw, pp) - _nopush(pw0, pp0), pp))
        pw, pp = cover_probs(-pt, tt, sig_t); pw0, pp0 = cover_probs(-tt, tt, sig_t)
        out.append(_cand("total", "Under", tt, mk["under_odds"], mk["over_odds"], nu + _nopush(pw, pp) - _nopush(pw0, pp0), pp))
    return [c for c in out if not (c["bet_type"] == "moneyline" and c["odds"] > MAX_ML_DOG)]

def pick_bet(cands):
    """One bet per game max: the highest-EV candidate that clears MIN_EV. Returns (bet or None, note)."""
    good = [c for c in cands if c["ev"] >= MIN_EV]
    if not good: return None, "no edge"
    best = max(good, key=lambda c: c["ev"])
    if best["edge"] > MAX_EDGE:
        return None, f"suspect edge {best['edge']:.1%} on {best['selection']} {best['bet_type']} (model likely missing news) - passed"
    best = dict(best); best["units"] = units_for_ev(best["ev"])
    return best, "bet"
