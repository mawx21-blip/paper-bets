"""Sanity checks for the pricing path (PAPER ONLY). Run after any change to edges.py, backtest.py or daily.py:
    python3 checks.py           # synthetic checks + market-only backtest in every sport
    python3 checks.py --quick   # synthetic checks only
The core rule: with the blend weight at 0 the model is ignored, so the market cannot disagree with itself. Any bet at w = 0
is an artifact of the math (v1 placed 177 of them, almost all moneylines)."""
import sys, random
from edges import evaluate, pick_bet, american_to_dec, MIN_EV

def synthetic(n=20000, seed=11):
    rng = random.Random(seed); worst = 0.0; bad = 0
    for _ in range(n):
        sh = rng.choice([x / 2 for x in range(-60, 61)])          # -30 to +30 in half points, whole numbers included
        tt = rng.choice([x / 2 for x in range(80, 481)])
        j = lambda: rng.choice([-125, -120, -115, -112, -110, -108, -105, 100, 102, -102])
        fav = max(101, int(100 + abs(sh) * rng.uniform(20, 60)))
        ml_h, ml_a = (-fav, int(fav * rng.uniform(0.75, 0.95))) if sh < 0 else (int(fav * rng.uniform(0.75, 0.95)), -fav)
        mk = dict(spread_home=sh, spread_home_odds=j(), spread_away_odds=j(), total=tt, over_odds=j(), under_odds=j(), ml_home=ml_h, ml_away=ml_a)
        model_m = -sh + rng.uniform(-6, 6); model_t = tt + rng.uniform(-8, 8)
        cands = evaluate(model_m, model_t, 0.0, rng.uniform(10, 16), rng.uniform(12, 19), mk, "H", "A", sig_ml=rng.uniform(10, 15))
        for c in cands:
            worst = max(worst, abs(c["edge"]))
            nv_ev = c["novig"] * (american_to_dec(c["odds"]) - 1) - (1 - c["novig"])
            if nv_ev <= 0 and c["ev"] > 1e-9: bad += 1   # at w = 0 and a vigged price, no side can show positive EV
        if pick_bet(cands)[0]: bad += 1
    return worst, bad

def market_only_backtest():
    from backtest import run
    from common import SPORTS
    out = {}
    for s in SPORTS:
        try: out[s] = len(run(s, w=0.0)[1])
        except FileNotFoundError: continue
    return out

if __name__ == "__main__":
    worst, bad = synthetic()
    print(f"synthetic w=0: largest |edge| {worst:.2e}, violations {bad}")
    assert worst < 1e-9 and bad == 0, "market-only pricing disagrees with the market"
    if "--quick" not in sys.argv:
        n = market_only_backtest()
        print("market-only backtest bets per sport:", n)
        assert sum(n.values()) == 0, "market-only backtest placed bets: pricing artifact"
    print("OK")
