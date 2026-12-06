"""Backtest both strategies over a date range that can span seasons (PAPER ONLY research).
  python3 period_report.py --since 2026-01-01 [--until 2026-12-31] [--bankroll 500]
Each season runs walk-forward on its own (ratings, curve widths and opener weights learned only from earlier games of that
season, from its usual backtest start), and only bets dated inside the range are counted:
  - opener: the opener strategy (linemove.py), priced at the opening line, CLV against the close
  - v2:     the v2 morning rules priced at the closing line (backtest.py)
Seasons: every PB_SEASON in common.PAST_SEASONS plus the current season. Bankroll view: 100 units = the bankroll."""
import argparse, json, os, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))

def emit():
    """Child mode: print every graded backtest bet of the season selected by PB_SEASON as JSON lines."""
    from common import SPORTS, SEASON
    from backtest import run
    import linemove as L
    season = SEASON or "current"
    for s in SPORTS:
        weeks = L.collect(s, L.LAG)
        if weeks:
            for b in L.simulate(weeks, lambda seen: (lambda x: (x["m"], x["t"]))(L.weights_from(seen))):
                print(json.dumps(dict(strategy="opener", season=season, sport=s, day=b["day"], bet_type=b["bet_type"], odds=b["odds"], units=b["units"],
                                      profit=b["profit"], result=b["result"], ev=b["ev"], clv_kind=b["clv_kind"], clv=b["clv"], provider=b.get("provider"))))
        try: rows, bets, full = run(s)
        except FileNotFoundError: continue
        for b in bets:
            print(json.dumps(dict(strategy="v2", season=season, sport=s, day=b["day"], bet_type=b["bet_type"], odds=b["odds"], units=b["units"],
                                  profit=b["profit"], result=b["result"], ev=b["ev"], clv_kind=None, clv=None, provider=None)))

def summarize(bets, unit):
    if not bets: return dict(bets=0)
    bets = sorted(bets, key=lambda b: b["day"])
    st = sum(b["units"] for b in bets); pr = sum(b["profit"] for b in bets)
    cum = np.cumsum([b["profit"] for b in bets]); peak = np.maximum.accumulate(np.concatenate([[0], cum]))[1:]
    pts = [b["clv"] for b in bets if b["clv_kind"] == "pts" and b["clv"] is not None]
    prb = [b["clv"] for b in bets if b["clv_kind"] == "prob" and b["clv"] is not None]
    w = sum(b["result"] == "W" for b in bets); l = sum(b["result"] == "L" for b in bets)
    return dict(bets=len(bets), record=f"{w}-{l}-{len(bets) - w - l}", units_staked=round(st, 1), profit_units=round(pr, 2), roi=round(pr / st, 3),
                wagered_usd=round(st * unit), profit_usd=round(pr * unit, 2), max_drawdown_usd=round(float(np.max(peak - cum)) * unit, 2),
                avg_clv_points=round(float(np.mean(pts)), 2) if pts else None, beat_close_share=round(float(np.mean([v > 0 for v in pts])), 3) if pts else None,
                n_points=len(pts), avg_clv_prob=round(float(np.mean(prb)), 4) if prb else None, n_prob=len(prb))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--since", required=True); ap.add_argument("--until", default="9999-12-31")
    ap.add_argument("--bankroll", type=float, default=500.0); ap.add_argument("--emit", action="store_true"); ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.emit: emit(); return
    sys.path.insert(0, HERE)
    from common import PAST_SEASONS
    seasons = list(PAST_SEASONS) + [None]
    allb = []
    for season in seasons:
        env = dict(os.environ); env.pop("PB_SEASON", None)
        if season: env["PB_SEASON"] = season
        out = subprocess.run([sys.executable, os.path.join(HERE, "period_report.py"), "--since", a.since, "--emit"], env=env, capture_output=True, text=True, cwd=HERE)
        if out.returncode: print(out.stderr, file=sys.stderr); raise SystemExit(f"season {season or 'current'} failed")
        allb += [json.loads(x) for x in out.stdout.splitlines() if x.startswith("{")]
    inr = [b for b in allb if a.since <= b["day"] <= a.until]
    unit = a.bankroll / 100
    rep = dict(range=[a.since, a.until], bankroll=a.bankroll, unit_usd=unit, strategies={})
    for strat in ("opener", "v2"):
        sb = [b for b in inr if b["strategy"] == strat]
        r = dict(all=summarize(sb, unit))
        r["by_sport"] = {s: summarize([b for b in sb if b["sport"] == s], unit) for s in ("nfl", "nba", "cfb", "cbb")}
        r["by_season"] = {s: summarize([b for b in sb if b["season"] == s], unit) for s in sorted({b["season"] for b in sb})}
        r["by_month"] = {m: summarize([b for b in sb if b["day"][:7] == m], unit) for m in sorted({b["day"][:7] for b in sb})}
        r["by_type"] = {t: summarize([b for b in sb if b["bet_type"] == t], unit) for t in ("spread", "total", "moneyline")}
        rep["strategies"][strat] = r
    if a.json: print(json.dumps(rep)); return
    for strat, r in rep["strategies"].items():
        x = r["all"]
        print(f"\n== {strat}: {x.get('bets', 0)} bets", "" if not x.get("bets") else
              f"| {x['record']} | ${a.bankroll:.0f} -> ${a.bankroll + x['profit_usd']:.2f} ({x['profit_usd']:+.2f}, {x['roi']:+.1%} on ${x['wagered_usd']} wagered) | worst drop ${x['max_drawdown_usd']} | CLV pts {x['avg_clv_points']} beat {x['beat_close_share']} | CLV prob {x['avg_clv_prob']}")
        for grp in ("by_sport", "by_season", "by_type", "by_month"):
            for k, y in r[grp].items():
                if y.get("bets"): print(f"   {grp[3:]:6} {k:9} {y['bets']:4} bets {y['record']:>10} {y['roi']:+7.1%} {y['profit_usd']:+9.2f} USD | CLV pts {y['avg_clv_points']} beat {y['beat_close_share']} | prob {y['avg_clv_prob']}")

if __name__ == "__main__":
    main()
