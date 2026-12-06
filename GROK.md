# Runbook for Grok Bot (scheduled runs)

This repo is **paper only**. Nothing here places a bet, logs into a sportsbook, or moves money, and nothing you run should. Read "Rules for editors" in `README.md` before changing any code. Times are Central (`America/Chicago`).

## Setup (once)

```bash
pip install -r requirements.txt
```

The runs need these hosts reachable: `site.api.espn.com` and `sports.core.api.espn.com`.

## Schedule

| When (CT) | Command | What it does |
| --- | --- | --- |
| Every hour, all day | `python3 snapshot.py --json` | Captures every new or changed DraftKings line from ESPN, records when each game's line first appeared, and logs opener paper bets to `bets_early.csv`. |
| 8:00 AM daily | `python3 settle.py` | Grades yesterday's bets in both logs (`bets.csv`, `bets_early.csv`), closing lines, CLV, `bankroll.json`. |
| 9:00 AM daily | `python3 daily.py` | The v2 morning picks (`bets.csv`). |
| Monday 7:00 AM | `python3 fetch_closing.py && python3 fetch_opening.py && python3 linemove.py --write-weights > data/linemove_latest.txt` | Refreshes closing and opening lines for finished games and re-estimates the opener weights in `data/early_weights.json`. |

Runs share a lock (`data/.run.lock`). If a command exits with "another run is in progress", wait a few minutes and run it again. Do not delete the lock while a run is going.

Hourly is the starting cadence because we don't yet know when lines open. After a week, `python3 snapshot.py --report` shows when lines first appear for each sport (median hours before the game, CT hour of day). Tighten the schedule around those hours then. A first-seen time is only as exact as the run schedule: an hourly run means "opened sometime in the hour before".

## Keep the files (important)

Each run writes to the repo: `data/lines/`, `data/*_games.json`, `bets_early.csv`, `bets.csv`, `games.csv`, `bankroll.json`, and on Mondays the opening/closing caches and `data/early_weights.json`. If your environment does not keep files between runs, commit and push them after every run, or the line history and the first-seen times are lost:

```bash
git add -A data bets.csv bets_early.csv games.csv bankroll.json
git commit -m "snapshot <date> <time> CT" && git push
```

Never commit `.env`, keys, cookies or credentials. `ODDS_API_KEY`, if it is ever used, stays an environment variable.

## Reading `snapshot.py --json`

One JSON object on stdout (progress messages go to stderr):

```json
{
  "run_ct": "2026-12-07 09:00",
  "sports": {
    "nba": {"upcoming": 11, "with_line": 7, "new_openings": [
      {"game": "Spurs @ Grizzlies", "start_ct": "2026-12-08 19:00", "hours_before_start": 34.0, "spread_home": 7.5, "total": 220.5}],
      "lines_moved": 2}
  },
  "early_bets": [
    {"sport": "nba", "game": "Spurs @ Grizzlies", "bet_type": "moneyline", "selection": "Memphis Grizzlies",
     "line": null, "odds_american": 234, "units": 1.5, "ev": 0.057, "hours_to_start": 51.8}
  ],
  "notes": []
}
```

- `new_openings`: games whose line appeared since the last run. That is the "line just opened" signal.
- `early_bets`: opener paper bets logged this run. They are already written to `bets_early.csv`. Don't log them anywhere else.
- `notes`: anything that needs a person (for example, missing `data/early_weights.json`).

## What to tell Mike

Suggested, adjust to taste:
- **Opener bet logged:** sport, game, pick, line, odds, units, EV, hours before start. Make clear it is a paper bet.
- **Morning (after `settle.py`):** the two summary lines it prints (main log and opener log), especially the running record and average CLV.
- **Monday:** the new `data/early_weights.json` weights, and whether any market switched on or off.
- Don't text about every run with nothing new.
- Mike's messaging window is 7 AM to 7 PM CT. Hold anything that comes up later and include it in the next morning's message.

## What the opener strategy does (short)

When a game's line is still at DraftKings' opening number, the model's number is blended in by a per-sport weight equal to how much lines have historically moved toward the model after opening (`data/early_weights.json`, re-estimated weekly, gated at 3 standard errors). A paper bet is logged when expected value at the posted odds is at least +2%, one bet per game, price locked once logged. A weight of 0 means that market is off. The score that matters is average closing-line value in `bets_early.csv` (`clv`, `clv_points`), not the win/loss record. Details and evidence: `model-notes.md`.
