"""Turn model numbers + market prices into fair-vs-market edges. PAPER ONLY."""
import math

MIN_EDGE = 0.025      # bet only when my probability beats the no-vig market probability by >= 2.5 points
GAP_FRAC = 0.5        # skip a market when my raw number differs from the line by more than half a standard deviation (~6 pts NFL): that is news I can't see
MAX_ML_DOG = 250      # no moneyline longshots above +250: the normal-curve tails are least reliable there
MAX_EDGE = 0.15       # bigger "edges" than this almost always mean the model is missing news (injuries, rest) -> flag, don't bet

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

def units_for_edge(edge):
    """0.5u at the 2.5% threshold, rising linearly to 2u at 7.5%+ (rounded to quarter units)."""
    u = 0.5 + (edge - MIN_EDGE) / (0.075 - MIN_EDGE) * 1.5
    return round(min(2.0, max(0.5, u)) * 4) / 4

def _cand(bt, sel, line, odds, other_odds, pw, pp):
    my = pw / (pw + (1 - pw - pp))                 # win prob excluding pushes (money back)
    nv, _ = devig(odds, other_odds)
    dec = american_to_dec(odds)
    ev = pw * (dec - 1) - (1 - pw - pp)
    return dict(bet_type=bt, selection=sel, line=line, odds=odds, my_prob=my, novig=nv, edge=my - nv, ev=ev)

def evaluate(pred_margin, pred_total, sig_m, sig_t, mk, home, away, gap_m=0.0, gap_t=0.0, sig_ml=None):
    """mk: dict(spread_home, spread_home_odds, spread_away_odds, total, over_odds, under_odds, ml_home, ml_away).
    pred_margin = home points minus away points. Returns list of candidate bets (all, not just +edge)."""
    out = []
    ok_m = abs(gap_m) <= GAP_FRAC * sig_m; ok_t = abs(gap_t) <= GAP_FRAC * sig_t
    if mk.get("ml_home") is not None and ok_m and mk.get("ml_away") is not None:
        ph = ncdf(pred_margin / (sig_ml or sig_m))
        out.append(_cand("moneyline", home, None, mk["ml_home"], mk["ml_away"], ph, 0))
        out.append(_cand("moneyline", away, None, mk["ml_away"], mk["ml_home"], 1 - ph, 0))
    if ok_m and mk.get("spread_home") is not None and mk.get("spread_home_odds") is not None and mk.get("spread_away_odds") is not None:
        L = mk["spread_home"]
        pw, pp = cover_probs(pred_margin, L, sig_m)                  # home wins if margin + L > 0
        out.append(_cand("spread", home, L, mk["spread_home_odds"], mk["spread_away_odds"], pw, pp))
        pw2, pp2 = cover_probs(-pred_margin, -L, sig_m)
        out.append(_cand("spread", away, -L, mk["spread_away_odds"], mk["spread_home_odds"], pw2, pp2))
    if ok_t and mk.get("total") is not None and mk.get("over_odds") is not None and mk.get("under_odds") is not None:
        T = mk["total"]
        pw, pp = cover_probs(pred_total, -T, sig_t)                  # over wins if total - T > 0
        out.append(_cand("total", "Over", T, mk["over_odds"], mk["under_odds"], pw, pp))
        pw2, pp2 = cover_probs(-pred_total, T, sig_t)
        out.append(_cand("total", "Under", T, mk["under_odds"], mk["over_odds"], pw2, pp2))
    return [c for c in out if not (c["bet_type"] == "moneyline" and c["odds"] > MAX_ML_DOG)]

def pick_bet(cands):
    """One bet per game max: the largest edge that clears MIN_EDGE. Returns (bet or None, note)."""
    good = [c for c in cands if c["edge"] >= MIN_EDGE]
    if not good: return None, "no edge"
    best = max(good, key=lambda c: c["edge"])
    if best["edge"] > MAX_EDGE:
        return None, f"suspect edge {best['edge']:.1%} on {best['selection']} {best['bet_type']} (model likely missing news) - passed"
    best = dict(best); best["units"] = units_for_edge(best["edge"])
    return best, "bet"
