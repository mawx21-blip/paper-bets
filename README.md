# Paper bets (Wilem v1)

This is a **paper** sports-betting model. The bankroll is **100 pretend units**. Nothing here places a bet, logs into a sportsbook, or moves money. Lines are read so the model can be scored against them. A unit is a counting chip in `bankroll.json` and `bets.csv`, not a dollar at a book.

It covers four sports: **NFL**, **NBA**, **college football (FBS)**, and **men's college basketball (Division I)**. It looks at three markets: **moneyline**, **spread**, and **total**. It logs a paper bet only when the **expected value at the actual odds is at least +2%** of the stake. Stake size is **0.5 to 2 units** (quarter-unit steps). At most one bet per game. (v1 used a 2.5% edge over the no-vig probability instead; see v2 below.)

The season in this repo is **2026–27**. Dates, ESPN caches, and the season-start days in `common.py` belong to that season. Leave those years alone.

## How the model works

`model.py` fits two ridge regressions on this season's final scores (ESPN's public scoreboard, cached under `data/`).

**Power ratings (margins).** One number per team: points better or worse than average.

`home margin = home edge + rating(home) − rating(away)`

Margins are capped before the fit so one blowout cannot dominate: NFL 28, NBA 30, college football 35, college basketball 30. Shrinkage (`lambda`) is chosen by 5-fold cross-validation from 0.5, 1, 2, 4, 8, 16, 32, 64, 128. College football teams with fewer than 6 games, and non-Division I basketball teams, are pooled into one pseudo-team called `OTHER`. Games that include `OTHER` still inform the real ratings. Those games are never bet, because an unrated team has no number.

**Home edge, shrunk.** The fit is pulled toward a prior because a short season cannot pin home advantage on its own. Priors (points) are NFL 1.5, NBA 2.0, college football 2.5, men's college basketball 3.5, each with 60 "games" of pull. Neutral-site games get zero home edge.

**NBA back-to-back.** NBA only, in v1. A team that played the previous Central Time calendar day gets a back-to-back term. It is fitted and mildly shrunk, and is worth roughly **−1.5 points** of margin. The same flag has a small effect on the total. Other sports do not model rest.

**Totals ratings.** A second ridge model:

`total = league average + points-rating(home) + points-rating(away)`

A team's totals rating is how far its games sit above or below the league scoring level (pace and scoring together). NBA adds the back-to-back term on the total as well.

**Probabilities (anchored to the market, v2).** Every win probability starts from the market's own no-vig probability for that side (proportional de-vig). The model only moves it:

`my prob = market no-vig prob + (curve prob at the blended number − curve prob at the market number)`

The curve is a normal curve around the margin or total. Its standard deviations in `data/sigma.json` are the market's own closing-line errors this season (all completed games with a closing line), not the model's raw residuals:

| Sport | Margin | Total | Moneyline curve |
| --- | ---: | ---: | ---: |
| NFL | 11.75 | 13.11 | 11.25 |
| NBA | 13.65 | 18.14 | 13.50 |
| College football | 14.93 | 15.00 | 14.75 |
| Men's college basketball | 11.75 | 16.75 | 12.00 |

Because only the *difference* between two points on the curve is used, the curve's shape cannot create an edge on its own: with the model at zero weight, every edge is exactly zero (`checks.py` enforces this). Whole-number lines can push (stake returned). Half-point lines cannot. Moneylines and spreads need the market spread as their anchor, so a game with no spread gets no margin bet.

**25% blend.** The number that is priced is not the raw model. It is the market number, moved a quarter of the way toward the model:

`price = market + 0.25 × (model − market)`

v1's backtest (below) showed the closing line beats the raw ratings, and that the model adds nothing on top of the line. The quarter-weight is the deliberate response. `BLEND_W = 0.25` lives in `daily.py` and `backtest.py`.

**Guards** (`edges.py`). The model cannot see injuries, weather, or news.

- Skip a market when the raw model differs from the line by more than half a standard deviation (about 6 points in the NFL). That gap is treated as news.
- Skip a computed edge above 15%. An edge that large is treated as a broken comparison.
- No moneyline price longer than +250. The tails of the normal curve are the least trustworthy part.
- One bet per game: the highest expected value that still clears +2%.
- Never bet a game that has already started (Central Time).

**Expected value and stake.** `EV = P(win) × (decimal odds − 1) − P(loss)` per unit staked, at the odds actually logged (the juice is paid, so it counts). Bet at EV ≥ +2%. Stake is 0.5 units at +2% EV, rising in a straight line to 2 units at +8% and above, rounded to the nearest 0.25.

Edge is still logged: `my win probability (pushes removed) − the market's no-vig probability` for that same side. At −110, a 2.5% edge is only about +0.2% EV, which is why v2 bets on EV instead.

## Daily flow

Times are Central (`America/Chicago`).

**Morning — picks.** `python3 daily.py`

1. Refreshes ESPN scores (`fetch_scores.py`) and, when basketball is included, the Division I team list.
2. Refits ratings on completed games only.
3. Reads a line. If `data/odds_<sport>.json` was written by `fetch_odds.py` in the last 12 hours, that file is the line and the source is logged as `the-odds-api:<book>`. Otherwise the line is ESPN's embedded DraftKings number, logged as `web line (ESPN/DraftKings)`. `daily.py` does not call The Odds API itself.
4. Writes every upcoming game in the window to `games.csv`.
5. Appends any bet at +2% EV or better to `bets.csv`. An existing `bet_id` is left untouched, so the price stays the price that was logged first.

Useful flags: `--days 1` (default window), `--sports nfl nba`, `--dry` (print only, write nothing).

**Optional line refresh, only when a key is in the environment.**

```bash
export ODDS_API_KEY=...   # this shell only; never a file in the repo
python3 fetch_odds.py nfl nba cfb cbb
```

One request per sport (`regions=us`, moneylines, spreads, totals, American odds). The free tier is about 500 requests a month, so this is a game-day call. Remaining-request headers go to `odds-api-usage.log`. If `ODDS_API_KEY` is unset, the script skips the call and the morning run keeps using the ESPN/DraftKings web line. The key is a price reference. No bet is sent.

**All day: line snapshots and opener bets.** `python3 snapshot.py` (hourly, run by GitHub Actions; see `GROK.md`)

1. Refreshes ESPN games out to 9 days (football) or 3 days (basketball).
2. Appends each new or changed DraftKings line to `data/lines/<sport>.csv` and records when each game's line was first seen (`data/lines/state.json`). `python3 snapshot.py --report` summarises when lines open.
3. Opener strategy: while a game's line is still at DraftKings' opening number, prices it with the per-sport weights in `data/early_weights.json` and logs a paper bet to `bets_early.csv` at +2% EV or better. One bet per game, price locked.

`--json` prints one machine-readable summary (new openings, early bets) for a bot. `--no-bets` captures lines only.

**Next morning — grade.** `python3 settle.py` (or `python3 settle.py YYYY-MM-DD` to summarise a specific Central date; the default is yesterday).

1. Refreshes scores and fills `final_away` / `final_home` on completed games.
2. Grades each still-open bet in `bets.csv` and `bets_early.csv` `W`, `L`, or `P` and writes `profit_units` at the American odds that were logged.
3. Pulls the ESPN/DraftKings **closing** line (`fetch_closing.py`) and stores `closing_line`, `closing_odds`, and **CLV**.
4. Rewrites `bankroll.json`: `current = 100 + sum of profit_units` on graded bets in `bets.csv`, `early_current` the same for `bets_early.csv`.
5. Prints that day's record and the running record.

**CLV** (closing line value), from `settle.py`:

`clv = closing no-vig win probability of my exact bet (same side and line) − the no-vig probability I logged when I bet`

Positive CLV means the market moved toward the bet. Average CLV is the cleanest check that the logged prices were better than the close.

**Backtest, when you change the model.** First `python3 checks.py`: with the model at zero weight it must place zero bets. Then `python3 backtest.py` walks forward week by week, refitting the ratings, lambda and the curve widths on games before that week only, and grades would-have-bet results against the closing line. With no `--w` flag it also rewrites `data/sigma.json`. `python3 blendcheck.py` regresses the actual margin and total on the closing line plus (model − line). Read both before trusting a new weight or a new feature. Closing lines are the hardest prices; a morning line can differ.

## Graduation bar

The paper log graduates only when **all** of these are true, measured on bets in `bets.csv` at the odds that were logged (not on the backtest, and not at a later reprice):

- **300 or more graded bets** (`result` filled in).
- Those bets span **8 or more weeks**.
- **Return of at least 3%** on units staked (`sum of profit_units / sum of units`).
- **Positive average CLV**.
- **Worst drawdown under 20 units** (largest peak-to-trough drop in cumulative `profit_units`).

Neither v1 nor v2 has cleared this. The live log seeded here is 7 open bets on 2026-12-06, logged under the v1 rules (their prices stay locked), nothing graded, bankroll still 100. Both historical backtests below are negative. Clearing the bar is evidence about the paper log. It is not a license to add real-money betting, a sportsbook account, or credentials to this repo.

## Honest v2 backtest (current rules)

Saved output: `data/backtest_v2.txt`. Same windows and closing lines as v1, but fully walk-forward (ratings, lambda and curve widths from earlier games only), anchored prices, and the +2% EV bar.

| Sport | Bets | Record | Staked | Profit (units) | Return |
| --- | ---: | --- | ---: | ---: | ---: |
| NFL | 50 | 20-29-1 | 52.2 | −9.38 | −18.0% |
| NBA | 40 | 17-23-0 | 41.8 | −0.43 | −1.0% |
| College football | 181 | 71-109-1 | 171.8 | −30.25 | −17.6% |
| Men's college basketball | 285 | 125-160-0 | 266.0 | −16.40 | −6.2% |
| **All** | **556** |  | **531.8** | **−56.47** | **−10.6%** |

This is worse than v1's −5.2%, and it is the more honest number. v1's figure was helped by bets the math manufactured: at zero model weight v1 still placed 177 bets (165 moneylines), and they happened to land +3.6%. A model with no information should lose about the juice (roughly −4.5%) plus noise. −10.6% on 556 bets is within that noise. The market-only check now places 0 bets.

The model still adds nothing on top of the close (`blendcheck.py`, weight on model − line): NFL −0.2 ± 0.5, NBA 0.0 ± 0.3, college football −0.2 ± 0.1, college basketball 0.0 ± 0.1 on margin. On NBA totals it is −1.0 ± 0.4, meaning the totals ratings point the wrong way there. Other weights, same rules: pure model (1.0) −8.1% on 1,047 bets; 0.5 is −9.1% on 1,143 bets.

## Honest v1 backtest (kept for the record)

Saved output: `data/backtest_v1.txt`. Walk-forward versus ESPN/DraftKings **closing** lines, model fit only on earlier games, then priced with the 25% blend and the v1 guards. Windows start early/mid October (NFL), mid-November (NBA), late September (college football), and late November (college basketball), through December 5, 2026.

The closing line beat the model on margin in every sport (average absolute miss, market vs model): NFL 9.06 vs 9.68, NBA 9.88 vs 10.03, college football 11.87 vs 12.68, men's college basketball 9.35 vs 10.31.

Regressing the real margin on the line plus (model − line) put a coefficient of about 0 or negative on (model − line) in every sport (NFL −0.5 ± 0.4, NBA 0.0 ± 0.3, college football −0.2 ± 0.1, college basketball 0.0 ± 0.1). v1 does not show that it knows something the market does not.

Would-have-bet results at the closing numbers, v1 rules:

| Sport | Games | Bets | Record | Staked | Profit (units) | Return |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| NFL | 118 | 74 | 38-36-0 | 69.5 | −3.94 | −5.7% |
| NBA | 141 | 69 | 34-35-0 | 59.2 | −0.06 | −0.1% |
| College football | 547 | 323 | 148-173-2 | 293.8 | −29.22 | −9.9% |
| Men's college basketball | 782 | 455 | 238-217-0 | 429.0 | −11.04 | −2.6% |
| **All** |  | **921** |  | **851.5** | **−44.26** | **−5.2%** |

College football spreads were −24.8% inside that sample. A pure model with no blend (weight 1.0) was 1,376 bets at −6.3%.

Caveats, also in `model-notes.md`: the close is the hardest price; lambda and sigma were fit on the whole season (a small leak); NFL and NBA samples are about 120–140 games, so the error bars are wide; the close is one book (DraftKings).

## Files

Scripts expect this flat layout. `common.py` sets `BASE` to its own directory and reads `data/` next to itself. Do not move the scripts into a package folder.

| File | Role |
| --- | --- |
| `common.py` | Root path, `data/` path, Central timezone, ESPN base URL, sport map (ESPN path, season start, Odds API key name, label). |
| `fetch_scores.py` | ESPN scoreboard → `data/<sport>_games.json`. Skips completed days already stored; refreshes the last 3 days and the future. Also stores embedded DraftKings numbers on games that have not finished. |
| `fetch_odds.py` | The Odds API → `data/odds_<sport>.json`, one preferred book per game. Reads `ODDS_API_KEY` from the environment. Appends `odds-api-usage.log`. |
| `fetch_closing.py` | ESPN summary `pickcenter` closing lines for completed games → `data/<sport>_closing.json`. Used by the backtest and by `settle.py` for CLV. |
| `model.py` | Ridge margin ratings, shrunk home edge, NBA back-to-back, totals ratings, cross-validated lambda. |
| `edges.py` | De-vig, market-anchored win/push probabilities, edge, expected value, stake size, guards, one bet per game. |
| `daily.py` | Morning paper run. Blend, line choice, `games.csv`, `bets.csv`. |
| `settle.py` | Next-morning grading, closing line, CLV, `bankroll.json`. |
| `backtest.py` | Walk-forward backtest vs the close (ratings, lambda and curve widths from earlier games only). Rewrites `data/sigma.json` when run without `--w`. |
| `blendcheck.py` | Does the model add anything once the closing line is known? |
| `fetch_opening.py` | ESPN core odds feed (DraftKings `open` and latest price per side) for completed games → `data/<sport>_opening.json`. Research only. Needs `sports.core.api.espn.com` reachable. |
| `linemove.py` | Research: does the line move toward the model after it opens? Walk-forward regression of (close − open) on (model − open), open/close/model accuracy, and the v2 rules priced at the open with closing-line value. |
| `snapshot.py` | Hourly line capture (`data/lines/`), first-seen times, opener paper bets (`bets_early.csv`), `--json` summary, `--report` on when lines open. |
| `GROK.md` | Runbook for Grok Bot: where the results live and what to report. The schedule itself runs in GitHub Actions. |
| `.github/workflows/paper-bets.yml` | GitHub Actions schedule: hourly `snapshot`, daily `settle` and `daily`, Monday `weekly` refresh. Commits results and `STATUS.md` after each run. Can also be run by hand ("Run workflow"). |
| `status.py` | Writes `STATUS.md` and `data/status.json`: both logs, recent opener bets, recently opened lines, open bets, weights. No network. |
| `STATUS.md` | One-page status, rewritten by every scheduled run. Public raw link: `https://raw.githubusercontent.com/mawx21-blip/paper-bets/main/STATUS.md`. |
| `data/latest_snapshot.json` | The last `snapshot.py` run summary (what `--json` prints). |
| `bets_early.csv` | Opener-strategy paper bets. Same columns as `bets.csv` plus `ev`, `clv_points`, `line_first_seen_ct`, `logged_ct`, `hours_to_start`, `weight_m`, `weight_t`. Price locked once logged. |
| `data/lines/<sport>.csv` | Every new or changed line seen by `snapshot.py`, with ESPN's opening spread and total for reference. Append-only. |
| `data/lines/state.json` | Per game: when its line was first seen, first and latest price, number of changes, and whether it was already up on the first run (baseline). |
| `data/early_weights.json` | Opener blend weights per sport (`m` spreads/moneylines, `t` totals) from `linemove.py --write-weights`. 0 = market off. |
| `data/opener_strategy_v1.txt` | `linemove.py` output (lag 7) behind the first weights, Dec 6, 2026. |
| `checks.py` | Sanity checks: at zero model weight the market cannot disagree with itself (synthetic cases plus a market-only backtest). Run before trusting any change. |
| `logs.py` | CSV read, write, upsert, and grading math. |
| `model-notes.md` | Why the model is built this way, the known gaps, and the change log. |
| `bets.csv` | Paper bets. Price is locked once the row exists. |
| `games.csv` | Every upcoming game the morning run considered. |
| `friend-picks.csv` | Separate paper log (header only as seeded). No script reads or writes it. |
| `bankroll.json` | Pretend bankroll. Start 100. |
| `odds-api-usage.log` | Odds API response headers (remaining requests). Empty until `fetch_odds.py` runs with a key. |
| `data/sigma.json` | Market closing-error standard deviations used for live probabilities. |
| `data/cbb_d1_teams.json` | ESPN Division I men's basketball team ids. |
| `data/<sport>_games.json` | Cached ESPN games. |
| `data/<sport>_closing.json` | Cached closing lines. |
| `data/backtest_v1.txt` | The v1 backtest numbers quoted above. Keep this file. New runs do not replace it unless someone does that on purpose and writes the reason in `model-notes.md`. |
| `data/<sport>_opening.json` | Cached DraftKings opening and closing lines from ESPN's core odds feed (`fetch_opening.py`). |
| `data/linemove_v1.txt` | Opening-line study output (Dec 6, 2026). See `model-notes.md`. |
| `data/backtest_v2.txt` | The v2 backtest numbers quoted above (Dec 6, 2026). Same keep rule. |
| `data/fetch_closing.out` | Console note from the closing-line fetch (counts only). |

`data/odds_<sport>.json` is created locally by `fetch_odds.py` and is not part of the seed. It holds prices, not the API key.

## CSV and bankroll schemas

Empty cells mean "not known yet." `logs.py` is the writer for `bets.csv` and `games.csv`.

**`bets.csv`**

| Column | Meaning |
| --- | --- |
| `bet_id` | `{YYYY-MM-DD}-{sport}-{espn_game_id}-{bet_type}`. Primary key. |
| `date` | Game date, Central, `YYYY-MM-DD`. |
| `sport` | `nfl`, `nba`, `cfb`, or `cbb`. |
| `game` | `Away @ Home`. |
| `bet_type` | `moneyline`, `spread`, or `total`. |
| `selection` | Team display name, or `Over` / `Under`. |
| `line` | Spread or total for that selection. Empty on a moneyline. |
| `odds_american` | American odds logged for the selection. Integer. |
| `units` | Stake, 0.5–2.0 in steps of 0.25. |
| `my_prob` | Model win probability with pushes removed. |
| `market_novig_prob` | No-vig market probability for that side at log time. |
| `edge` | `my_prob − market_novig_prob`. |
| `line_source` | `the-odds-api:<book>` or `web line (ESPN/DraftKings)`. |
| `closing_line` | Closing spread or total for this selection. Filled by `settle.py`. |
| `closing_odds` | Closing American odds for this selection. |
| `clv` | Closing no-vig win probability minus `market_novig_prob`. |
| `result` | `W`, `L`, or `P` after grading. Empty while open. |
| `profit_units` | Profit on the stake at the logged odds. A win pays `(decimal odds − 1) × units`, a loss is `−units`, a push is 0. |

**`games.csv`**

| Column | Meaning |
| --- | --- |
| `date` | Game date, Central. |
| `sport` | `nfl`, `nba`, `cfb`, or `cbb`. |
| `game_id` | ESPN event id. Primary key. |
| `away`, `home` | Team display names. |
| `start_time_ct` | `YYYY-MM-DD HH:MM`, Central. |
| `spread_home` | Market spread for the home team (negative means home is favored). |
| `total` | Market total. |
| `ml_home`, `ml_away` | American moneylines. |
| `line_source` | Same vocabulary as bets, or `none`. |
| `model_spread_home` | Model's home spread, i.e. `−predicted home margin`, before the blend. |
| `model_total` | Model total, before the blend. |
| `model_home_prob` | Normal-curve home win probability from the raw margin and the margin sigma. |
| `bet_taken` | `Y` or `N`. |
| `final_away`, `final_home` | Final score once `settle.py` sees `STATUS_FINAL`. |

**`friend-picks.csv`** (not used by the model): `date`, `sport`, `game`, `pick`, `odds`, `units`, `result`, `profit_units`.

**`bankroll.json`:** `start` (100), `current`, `early_current` (opener log), `unit` (`"units"`), `updated` (Central date), `note`.

## Setup

Python 3.9 or newer (`zoneinfo`). From this directory:

```bash
pip install -r requirements.txt
python3 daily.py --dry
```

Third-party imports are only `numpy` and `requests`.

## Rules for editors

This includes people and other coding tools.

- This repo stays paper-only. Never add real-money betting, bet placement, deposits, withdrawals, or a sportsbook account.
- Never add sportsbook credentials, cookies, session tokens, or API keys. Never commit `.env` or `.env.*`. `ODDS_API_KEY` is read from the environment inside `fetch_odds.py` and nowhere else. The Odds API is a price reference.
- Keep the flat layout. Scripts find each other and `data/` relative to `common.py`.
- Record every model change and why in `model-notes.md` (date, what changed, why, and the backtest or live-log evidence). That includes blend weight, edge threshold, stake curve, caps, priors, sigmas, sports, markets, and guards. A code change without that note is incomplete.
- Do not overwrite a logged price. `upsert` on `bets.csv` does not update an existing bet on purpose.
- Do not delete or silently replace `data/backtest_v1.txt`. Newer backtests get their own note in `model-notes.md`.
- The v1 backtest lost to the close. Treat a large edge as a bug to explain, not as a finding to loosen the guards for.

The design reasons and the planned gaps (no injuries, no prior-season ratings, no NFL key numbers, no rest outside the NBA) live in `model-notes.md`.
