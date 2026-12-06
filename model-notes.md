# Wilem model notes (PAPER ONLY)

## v1 — Dec 6, 2026

### What it is, in plain words
1. **Power ratings.** For each sport I pull this season's final scores from ESPN's public scoreboard and fit one number per team:
   "how many points better or worse than an average team." It is a ridge (shrunk least-squares) regression on scoring margin:
   `home margin = home edge + rating(home) - rating(away)`. Shrinkage (lambda) is picked by 5-fold cross-validation so one blowout can't make a team look like a juggernaut.
   Margins are capped (NFL 28, NBA 30, CFB 35, CBB 30) so a 50-point blowout counts as "very big", not "huge".
2. **Home edge.** Fitted from data but pulled toward a prior (NFL 1.5, NBA 2.0, CFB 2.5, CBB 3.5 pts) because ~180 NFL games is too few to trust the raw number. Neutral-site games get zero.
3. **NBA back-to-backs.** One extra term: playing the second night of a back-to-back (team played the previous calendar day, CT) is worth roughly -1.5 points of margin (fitted, shrunk). Rest is only modelled for the NBA in v1.
4. **Totals (pace / points ratings).** A second ridge model: `total = league average + points-rating(home) + points-rating(away)` (+ small back-to-back effect for NBA). A team's totals rating = how much its games run above/below average (pace and scoring together).
5. **Non-FBS / non-D1 teams.** ESPN's college feeds include FCS and non-D1 schools. They are pooled into one "OTHER" pseudo-team so their games still help rate the real teams, and I never bet games involving them (no rating = no bet).
6. **Probabilities.** Normal curve around the predicted margin / total. Standard deviation comes from data: the *market's own* closing-line errors this season (NFL ~11.5 pts margin / 12.9 total; NBA 12.3 / 18.4; CFB 15.2 / 15.4; CBB 11.7 / 16.8). Whole-number lines allow pushes (money back) and are handled.
   Moneyline probabilities use a separate curve fitted so that the market spread maps to the market's own no-vig moneyline (otherwise "edges" appear that are just curve shape).
7. **Edge.** `edge = my probability - market no-vig probability` (the book's margin removed, both sides). Bet only at edge >= 2.5%.
   Size: 0.5 unit at 2.5%, rising linearly to 2 units at 7.5%+ (quarter-unit steps). One bet per game at most (the biggest edge).
8. **Market blend.** The number I actually price off is `market + 0.25 x (my model - market)`. Reason: in the backtest (below) the raw model is worse than the closing line and adds no information on top of it, so I only trust it a quarter of the way.
9. **Guards (because I can't see injuries, weather or news yet).**
   - Skip a market if my raw number differs from the line by more than half a standard deviation (about 6 pts in the NFL) — that gap is almost always news I can't see.
   - Skip edges above 15% for the same reason.
   - No moneyline longshots above +250 (normal-curve tails are least reliable there).
   - Never bet a game that has already started.

### Why these choices
Simple beats clever until there's data. Ridge ratings are the standard starting point; the guards exist because the first backtest showed the raw model "finds" edge on ~90% of games, which is nonsense — the market knows things I don't.

### Honest backtest (walk-forward vs ESPN/DraftKings CLOSING lines, fitted on earlier games only)
Run `python3 backtest.py`; output saved in `data/backtest_v1.txt`. Games from early/mid October (NFL), mid-Nov (NBA), late Sept (CFB), late Nov (CBB) through Dec 5.
- **Prediction accuracy:** the closing line beat my model in every sport (average miss on margin: market vs model — NFL 9.06 vs 9.68, NBA 9.88 vs 10.03, CFB 11.87 vs 12.68, CBB 9.35 vs 10.31).
- **Does the model add anything to the line?** Regressing real margins on the line plus (model - line): the coefficient on (model - line) was about 0 or negative in every sport (NFL -0.5 ± 0.4, NBA 0.0 ± 0.3, CFB -0.2 ± 0.1, CBB 0.0 ± 0.1). Translation: no evidence that v1 knows anything the market doesn't.
- **Would-have-bet results with the v1 rules (priced at the closing numbers):** 921 bets, -44.3 units on 851.5 staked = **-5.2% return**. By sport: NFL -5.7%, NBA -0.1%, CFB -9.9% (CFB spreads -24.8%), CBB -2.6%. Pure model with no blend (w=1.0): 1,376 bets, -6.3%.
- Caveats: closing lines are the hardest prices to beat (live bets at 10 AM may be better or worse); lambda and sigma were fit on the whole season (small leak); NFL/NBA samples are ~120-140 games so every number has large error bars; ESPN closing odds come from one book (DraftKings).

### Known gaps (planned changes, not done)
- No injury/news input yet (biggest hole). Next: pull ESPN injury reports and adjust for starting QB / star players out.
- No prior-season ratings, so early-season ratings are noisy; no recency weighting.
- NFL key numbers (3, 7) not modelled; rest/bye not modelled outside the NBA.
- Line shopping: v1 prices one book per game. The Odds API (once a key is set) allows best-price shopping across books, which is the most realistic place a small edge could live.
- Odds: `ODDS_API_KEY` not set on Dec 6, 2026. Lines are ESPN's embedded DraftKings numbers, logged as "web line (ESPN/DraftKings)". Reading them is not using a sportsbook; no account exists.

### CLV definition (settle.py)
`clv = closing no-vig win probability for my exact bet (same side/line, using the market's closing line) - the no-vig probability I bet at`. Positive = the market moved toward me.

## v2 (Dec 6, 2026): pricing fixes, no new information

v2 does not make the model smarter. It stops the math from inventing edges and makes the backtest honest. Code: `edges.py`, `daily.py`, `backtest.py`, new `checks.py`.

### What changed and why
1. **Bet bar is expected value at the real odds, not edge over no-vig.** Old bar: my prob − no-vig prob ≥ 2.5%. At −110 that is a 52.5% win chance against a 52.4% break-even, so about +0.2% EV: bets were being taken at roughly zero expected profit even if the model were right. In the v1 backtest 317 of 921 bets were under +2% EV at the price. New bar: EV ≥ +2% (`MIN_EV`). Stake: 0.5u at +2% EV, straight line to 2u at +8% (`FULL_EV`). The 15% max-edge guard stays on edge.
2. **Prices are anchored to the market's own no-vig probability.** `my prob = no-vig prob + (curve(blended) − curve(market))`, for moneylines, spreads and totals alike. Evidence: with the blend weight at 0 (model ignored) v1 still placed 177 backtest bets, 165 of them moneylines and 31 of those favorites shorter than −200. A single normal curve does not match how books price moneylines, and the gap showed up as "edge". Picking the biggest of six candidates per game then selected exactly those gaps. Now the curve only measures how far the model moves the number, so at w = 0 every edge is exactly 0.
3. **Bug fix in `daily.py`.** A game with a moneyline but no spread was priced off the raw model with no blend, and the gap guard was off (gap set to 0). Blending and guards now live inside `evaluate()`, and no spread means no moneyline or spread bet.
4. **Backtest is walk-forward for lambda and sigma too.** v1 tuned lambda on the full season and computed the curve widths from the same games it bet. Now each week re-tunes lambda and recomputes the widths from earlier games' closing errors only (a week is skipped until 40 earlier games have closing lines). Remaining leak: FBS / D1 membership comes from the full season; that is public before the season.
5. **`sigma.json` is now computed on all completed games with a closing line** (whole season), not just the backtest window. NBA margin moved 12.25 → 13.65 because early-season games are now included.
6. **New `checks.py`.** Synthetic markets plus a market-only backtest. Both must show zero bets at w = 0. Run it before trusting any change.

### Backtest (saved in `data/backtest_v2.txt`)
556 bets, −56.47 units on 531.8 staked = **−10.6%**. NFL −18.0% (50 bets), NBA −1.0% (40), CFB −17.6% (181), CBB −6.2% (285). Market-only (w = 0): 0 bets in every sport.

Worse than v1's −5.2%, and more honest. The artifact bets v1 made at w = 0 happened to land +3.6%, which flattered v1. A model with no information should lose about the juice (≈ −4.5%) plus noise; −10.6% on 556 bets is inside that noise. `blendcheck.py` still puts ≈ 0 or negative weight on (model − line) in every sport, and −1.0 ± 0.4 on NBA totals (the totals ratings point the wrong way there). Other weights under v2 rules: w = 1.0 −8.1% (1,047 bets), w = 0.5 −9.1% (1,143).

Reproducibility note: rerunning v1's code on the committed data gives NFL +4.8% (41-33) instead of the saved −5.7% with the same 74-bet count, so the cached data moved slightly after `backtest_v1.txt` was saved. One or two results swing a 74-bet sample by ~10 points. Treat sport-level numbers as noise.

### What v2 means for live paper bets
`BLEND_W` stays 0.25 on purpose. The backtest says the honest weight is 0, which would log no bets and teach nothing. Paper bets cost nothing, and the live log's average CLV is the cleaner test. The graduation bar is unchanged. The 7 bets logged this morning were placed under v1 rules and keep their locked prices. Rerun on the lines cached in the repo, v2 would have taken only 2 of the 7 (Panthers / Vikings and Clippers / Timberwolves) would have been taken, and the Panthers bet would be the moneyline, not the spread.

### Where an edge could actually come from (next)
A model built only from final scores almost never beats the close. Better places to look: line shopping across books with The Odds API, betting early numbers that later move (measured by CLV), and injury / news input. NBA totals ratings should be fixed or switched off before any of that.

## Opening-line study (Dec 6, 2026): research only, betting rules unchanged

Data: DraftKings opening and closing lines from ESPN's core odds feed for every completed game this season (`fetch_opening.py`, 3,409 games with an opening spread). Its closing spreads match the pickcenter closes in `*_closing.json` on all 2,982 games that have both. Output saved in `data/linemove_v1.txt`.

**The line moves toward the model after it opens, in every sport.** Regressing (close − open) on (model − open), walk-forward:

| Sport | Model current | Model 7 days stale | Model 14 days stale |
| --- | --- | --- | --- |
| NFL | 0.66 ± 0.06 | 0.57 ± 0.07 | 0.47 ± 0.07 |
| NBA | 0.27 ± 0.05 | 0.17 ± 0.05 | 0.15 ± 0.04 |
| CFB | 0.31 ± 0.02 | 0.17 ± 0.02 | 0.10 ± 0.02 |
| CBB | 0.15 ± 0.02 | 0.10 ± 0.01 | 0.08 ± 0.01 |

Read 0.57 as: when the model is 4 points off the opener, the close ends up about 2.3 points closer to the model on average. The stale-model runs are there because we don't know when each opener was posted. A look-ahead opener posted before games the model already saw would make the model look smarter than it is. The effect shrinks as the model is held back but stays many standard errors from zero, so the leak isn't the whole story.

Why this can be true when v1 and v2 found nothing against the close: the opener is a noisier number than the close. Any independent estimate, even a plain power rating, points toward where the market will correct it. The close has already absorbed that correction, which is why the model adds nothing there.

Does the gap to the opener predict the actual result (not just the close)? Weakly: CBB 0.16 ± 0.08 (current), 0.13 ± 0.06 (7 days stale); NFL and NBA positive but with wide error bars; CFB ≈ 0.

Bet-at-open simulation (v2 rules, w = 0.25, model 7 days stale): average closing-line value on spreads and totals is +2.2 pts NFL, +1.5 NBA, +1.2 CFB, +0.45 CBB. Win/loss return is noise at these sample sizes (NFL −2.9%, NBA +19.8%, CFB −16.2%, CBB +1.6%). CLV is the number to trust.

Caveats: (1) We don't know what time each opener was posted, or what limits it had. Openers are often low-limit and move fast, so the ESPN open is a best case for what a real early bet could get. (2) CBB totals barely move toward the model (0.03 to 0.05), so the model's CBB totals have no use even at the open. (3) Small NFL and NBA samples.

Next: capture our own lines at known times (as soon as they post, and at the morning run) and log CLV live. Build a bet-the-open variant whose blend weight per sport comes from the walk-forward movement coefficient, with CBB totals switched off.

## Opener strategy, live paper log (Dec 6, 2026)

New: `snapshot.py` (hourly line capture and opener bets), `bets_early.csv`, `data/lines/`, `data/early_weights.json`, `GROK.md`. The v2 morning run (`daily.py`, `bets.csv`) is unchanged and keeps running beside it.

**Rule.** While a game's DraftKings line is still at its opening number, blend the model in by a per-sport weight equal to the walk-forward movement coefficient (lag 7), used only when it is at least 3 standard errors above zero, capped at 0.8. Bet at +2% EV or better at the posted odds, one bet per game. Reasoning: if the close is the efficient number, the best guess at it from the open is `open + c × (model − open)`, where c is how far lines have historically moved toward the model.

**First weights** (`data/early_weights.json`, full season, lag 7): NFL spreads/moneylines 0.567; NBA 0.174; CFB 0.172 and totals 0.251; CBB 0.102. Totals are off in NFL (0.16 ± 0.12), NBA (0.16 ± 0.06, just under the gate) and CBB (0.035 ± 0.016).

**Walk-forward backtest of this exact rule** (weights estimated only from earlier weeks; output in `data/opener_strategy_v1.txt`): 48 bets, +4.9% on units, average +2.1 points of closing-line value on the 30 spread/total bets, 63% of them beat the close, moneyline no-vig CLV +5.6 points. NFL carries it (23 bets, +2.6 pts, 78% beat the close). CBB places no bets: at a 0.10 weight the expected move rarely covers the vig before the gap guard stops it. EV-bar sensitivity, same rule: 0% bar 113 bets / +1.1 pts; 1% bar 72 bets / +1.8 pts; 2% bar 48 bets / +2.1 pts. Kept 2%: more CLV per bet, consistent with v2.

**Caveats.** Small sample (48 bets). The historical open is DraftKings' first number, which may have had low limits and may have been posted before some of the games the model saw (the lag-7 model and weights are the guard against that). The live log is the real test: it records the exact time we saw each line and the price we logged. Judge it on average CLV in `bets_early.csv`, not wins.

**First live run** (Dec 6, 4:42 PM CT): 30 lines captured as baseline (opening times unknown for games already lined), one opener bet logged (Grizzlies moneyline +234 vs Spurs, 1.5u, EV +5.7%, 52 hours before tip).

## Calendar 2026 backtest and last season (Dec 6, 2026): the opener edge is not stable

Added past-season support (`PB_SEASON=2025-26` points every script at `data/seasons/2025-26/`; the default is unchanged), downloaded all 8,892 games of 2025-26 with opening and closing lines from ESPN's core feed (`fetch_opening.py --closing`; in-game "Live Odds" items excluded), and `period_report.py` to backtest any date range across seasons. Output: `data/calendar2026_v1.txt`.

**Calendar 2026 (Jan 1 to Dec 6), $500 bankroll at $5 a unit:**
- Opener strategy: 48 bets, all from this fall, $500 → $513.81 (+4.9% on $281 wagered), +2.1 points average closing-line value. It placed **no bets on last season's 2026 games**, because the walk-forward weights never cleared the gate.
- v2 morning model at the close: 1,601 bets, $500 → $115.15 (−5.2% on $7,354 wagered, worst drop $585). That is roughly the vig: no edge.

**Why the opener strategy sat out last season.** The line moved toward the model far less in 2025-26 (lag 7, close − open on model − open):

| Sport | 2025-26 | 2026-27 so far |
| --- | --- | --- |
| NFL | −0.05 ± 0.05 | 0.57 ± 0.07 |
| NBA | 0.04 ± 0.02 | 0.17 ± 0.05 |
| CFB | 0.04 ± 0.02 (totals 0.18) | 0.17 ± 0.02 |
| CBB | 0.09 ± 0.01 (totals 0.07) | 0.10 ± 0.01 |

By book and month (`movesplit.py`): last season's DraftKings NFL lines (Dec 2025, n = 63) also show nothing (−0.14 ± 0.12), so it is not just ESPN BET vs DraftKings. What differs is the size of the move: this season's NFL lines move 3.2 points open to close on average, last season's 1.2 to 1.6. CFB 2.2 vs 1.4. This season's recorded openers look much earlier and softer, and that is where this season's edge comes from. Only CBB is steady across both seasons (about 0.09, rising late: March 2026 0.32 ± 0.03), and at that size the expected gain rarely covers the vig, so the +2% EV bar correctly takes almost no CBB bets.

**What it means.** The NFL opener edge is real in this season's data, but it is one season, and it depends on catching lines very early. Whether those early numbers can actually be bet, and when they post, is exactly what the hourly snapshot log measures. The 3-SE gate did its job: it kept the strategy out of last season when the effect wasn't there. Don't loosen it.

## Change log
- Dec 6, 2026: v1 created.
- Dec 6, 2026: v2. EV bar (+2%), market-anchored prices, daily.py no-spread fix, walk-forward lambda and sigma in the backtest, checks.py, sigma.json from all games. Backtest −10.6% on 556 bets (`data/backtest_v2.txt`). Evidence and reasons above.
- Dec 6, 2026: added `fetch_opening.py` and `linemove.py` (research only, no change to the betting rules). Opening lines come from ESPN's core odds feed (`open` vs `current` per side), checked by hand on Chargers @ Buccaneers: Bucs opened +1.5, closed −6; total 46.5 → 41.5. Next test: whether (model − open) predicts (close − open).
- Dec 6, 2026: opening-line study (see section above). `fetch_opening.py` parses item-level totals; `linemove.py` adds `--lag` and a result-vs-gap regression. Data in `data/*_opening.json`, output in `data/linemove_v1.txt`.
- Dec 6, 2026: opener strategy and hourly snapshots (`snapshot.py`, `bets_early.csv`, `data/early_weights.json`, `GROK.md`); `settle.py` grades both logs and adds `clv_points` for the opener log; shared run lock in `common.py`; `edges.evaluate` takes a separate totals weight (`w_t`). Evidence in the section above.
- Dec 6, 2026: past-season support (`PB_SEASON`, `common.PAST_SEASONS`), 2025-26 data in `data/seasons/2025-26/`, `fetch_opening.py --closing` and live-odds exclusion, `period_report.py`, `movesplit.py`. Calendar-2026 results above. No betting-rule change.
