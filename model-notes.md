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

## Change log
- Dec 6, 2026: v1 created.
