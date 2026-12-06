"""Write STATUS.md (and data/status.json): one page that says where the paper logs stand. PAPER ONLY. No network.
Run after every scheduled job (the GitHub Actions workflow does this). Grok Bot, or anyone, reads it on request at
https://raw.githubusercontent.com/mawx21-blip/paper-bets/main/STATUS.md
Usage: python3 status.py [--job NAME]"""
import json, os, sys, datetime as dt
from common import *
from logs import read

def log_stats(rows):
    g = [r for r in rows if r.get("result")]
    st = sum(float(r["units"]) for r in g); pr = sum(float(r["profit_units"]) for r in g)
    clv = [float(r["clv"]) for r in g if r.get("clv") not in (None, "")]
    pts = [float(r["clv_points"]) for r in g if r.get("clv_points") not in (None, "")]
    return dict(graded=len(g), open=len(rows) - len(g), record=f"{sum(r['result']=='W' for r in g)}-{sum(r['result']=='L' for r in g)}-{sum(r['result']=='P' for r in g)}",
                units_staked=round(st, 2), profit_units=round(pr, 2), roi=round(pr / st, 3) if st else None, bankroll=round(100 + pr, 2),
                avg_clv_prob=round(sum(clv) / len(clv), 4) if clv else None, avg_clv_points=round(sum(pts) / len(pts), 2) if pts else None)

def pct(x): return "n/a" if x is None else f"{x:+.1%}"

def bet_line(r):
    ln = f" {r['line']}" if r.get("line") not in (None, "") else ""
    return f"{r['date']} {r['sport'].upper()} {r['game']}: {r['selection']} {r['bet_type']}{ln} @{int(float(r['odds_american'])):+d}, {r['units']}u"

def main():
    job = sys.argv[sys.argv.index("--job") + 1] if "--job" in sys.argv else "manual"
    now = ct_now()
    state_p = os.path.join(DATA, "lines", "state.json")
    st = json.load(open(state_p)) if os.path.exists(state_p) else {"games": {}, "initialized": {}}
    weights = json.load(open(os.path.join(DATA, "early_weights.json"))) if os.path.exists(os.path.join(DATA, "early_weights.json")) else {}
    last_snap = None
    sp = os.path.join(DATA, "latest_snapshot.json")
    if os.path.exists(sp): last_snap = json.load(open(sp))
    main_rows, early_rows = read("bets"), read("early")
    since = now - dt.timedelta(hours=24)
    opened = sorted([g for g in st["games"].values() if not g["baseline"] and dt.datetime.strptime(g["first_seen_ct"], "%Y-%m-%d %H:%M").replace(tzinfo=CT) >= since],
                    key=lambda g: g["first_seen_ct"], reverse=True)
    recent_early = sorted([r for r in early_rows if r.get("logged_ct") and dt.datetime.strptime(r["logged_ct"], "%Y-%m-%d %H:%M").replace(tzinfo=CT) >= since],
                          key=lambda r: r["logged_ct"], reverse=True)
    S = dict(updated_ct=now.strftime("%Y-%m-%d %H:%M"), last_job=job, last_snapshot_ct=(last_snap or {}).get("run_ct"),
             opener_log=log_stats(early_rows), main_log=log_stats(main_rows),
             lines_opened_last_24h=len(opened), early_bets_last_24h=len(recent_early),
             weights=(weights.get("sports") or {}), weights_updated=weights.get("updated"))
    json.dump(S, open(os.path.join(DATA, "status.json"), "w"), indent=2)

    o, m = S["opener_log"], S["main_log"]
    L = [f"# Paper bets status (PAPER ONLY, no real money)", "",
         f"Updated {S['updated_ct']} CT by `{job}`. Last line snapshot: {S['last_snapshot_ct'] or 'none yet'} CT.", "",
         "## Logs", "",
         "| Log | Graded | Open | Record | Units | Return | Bankroll | Avg CLV | Avg CLV (pts) |",
         "| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |",
         f"| Opener (`bets_early.csv`) | {o['graded']} | {o['open']} | {o['record']} | {o['profit_units']:+.2f} | {pct(o['roi'])} | {o['bankroll']} | {pct(o['avg_clv_prob'])} | {o['avg_clv_points'] if o['avg_clv_points'] is not None else 'n/a'} |",
         f"| Main v2 (`bets.csv`) | {m['graded']} | {m['open']} | {m['record']} | {m['profit_units']:+.2f} | {pct(m['roi'])} | {m['bankroll']} | {pct(m['avg_clv_prob'])} | n/a |", "",
         "Average CLV (closing-line value) is the score that matters: positive means our prices beat the close. Win/loss is mostly noise until hundreds of bets.", "",
         f"## Opener bets logged in the last 24 hours ({len(recent_early)})", ""]
    L += [f"- {bet_line(r)}, EV {float(r['ev']):+.1%}, logged {r['logged_ct']} CT, {r['hours_to_start']}h before start" for r in recent_early] or ["- none"]
    L += ["", f"## Lines that opened in the last 24 hours ({len(opened)})", ""]
    L += [f"- {g['sport'].upper()} {g['game']} (starts {g['start_ct']}): first seen {g['first_seen_ct']} CT, {g['hours_before_start']}h before start" for g in opened[:40]] or ["- none"]
    if len(opened) > 40: L.append(f"- ...and {len(opened) - 40} more (see `data/lines/state.json`)")
    L += ["", "## Open opener bets", ""]
    L += [f"- {bet_line(r)}" for r in early_rows if not r.get("result")] or ["- none"]
    L += ["", "## Open main bets", ""]
    L += [f"- {bet_line(r)}" for r in main_rows if not r.get("result")] or ["- none"]
    L += ["", f"## Opener weights (updated {S['weights_updated'] or 'never'})", "",
          "| Sport | Spreads / moneylines | Totals |", "| --- | ---: | ---: |"]
    L += [f"| {s.upper()} | {w.get('m', 0) or 'off'} | {w.get('t', 0) or 'off'} |" for s, w in S["weights"].items()]
    L += ["", "When lines open, by sport: `python3 snapshot.py --report`. How it all works: `GROK.md`, `README.md`, `model-notes.md`.", ""]
    open(os.path.join(BASE, "STATUS.md"), "w").write("\n".join(L))
    print("wrote STATUS.md")

if __name__ == "__main__":
    main()
