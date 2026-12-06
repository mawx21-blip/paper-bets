"""Line-movement coefficient by book (DraftKings vs ESPN BET) and month, for the season selected by PB_SEASON (default: current).
(close - open) regressed on (model - open), model 7 days stale. Research only.  Usage: [PB_SEASON=2025-26] python3 movesplit.py"""
import os, json, collections, numpy as np
import linemove as L
from common import SEASON
season = SEASON or "current"
for s in ("nfl", "nba", "cfb", "cbb"):
    weeks = L.collect(s, 7); recs = [r for w in weeks for r in w]
    groups = collections.defaultdict(list)
    for r in recs:
        prov = "DK" if "draft" in (r["o"].get("provider") or "").lower() else "ESPNBET"
        groups[(prov, r["g"]["day"].strftime("%Y-%m"))].append(r)
        groups[(prov, "all")].append(r)
    for k in sorted(groups):
        g = groups[k]
        if len(g) < 40: continue
        x = L.reg([r["model_m"] - r["open_m"] for r in g], [r["close_m"] - r["open_m"] for r in g])
        mv = np.mean([abs(r["close_m"] - r["open_m"]) for r in g])
        print(f"{season} {s} {k[0]:7} {k[1]:7} n={len(g):4} move~gap {x['coef']:+.3f} ± {x['se']:.3f}  avg |move| {mv:.2f}")
