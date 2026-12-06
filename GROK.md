# Runbook for Grok Bot

This repo is **paper only**. Nothing here places a bet, logs into a sportsbook, or moves money, and nothing you do should. Read "Rules for editors" in `README.md` before changing any code. Times are Central (`America/Chicago`).

## Who does what

- **GitHub Actions runs everything on a schedule** (`.github/workflows/paper-bets.yml`). You don't need to run any code.
- **You read the results when Mike asks** and tell him what matters.

| When (CT, winter) | Job | What it does |
| --- | --- | --- |
| Every hour at :07 | `snapshot` | Captures every new or changed DraftKings line from ESPN, records when each game's line first appeared, logs opener paper bets to `bets_early.csv`. |
| 8:17 AM daily | `settle` | Grades both logs (`bets.csv`, `bets_early.csv`), closing lines, CLV, `bankroll.json`. |
| 9:27 AM daily | `daily` | The v2 morning picks (`bets.csv`). |
| Monday 7:37 AM | `weekly` | Refreshes opening and closing lines for finished games and re-estimates the opener weights (`data/early_weights.json`). |

Every job rewrites `STATUS.md` and commits it with its results. Times move an hour later in CT when daylight saving starts (the schedule is in UTC).

## When Mike asks "how are the paper bets doing?" (or similar)

Read this one page first. It is plain text, public, no login:

**https://raw.githubusercontent.com/mawx21-blip/paper-bets/main/STATUS.md**

It has: when it was last updated, both logs (record, units, return, bankroll, average CLV), opener bets logged in the last 24 hours, lines that opened in the last 24 hours, every open bet, and the current opener weights. GitHub can cache that address for a few minutes.

Tell Mike, in this order:
1. Any opener bets logged since he last asked: sport, game, pick, line, odds, units, EV, how long before the game. Say they are paper bets.
2. The opener log and main log lines: record, units, and **average CLV**. CLV (did our price beat the closing line?) is the score that matters. Wins and losses are mostly noise until a few hundred bets.
3. Lines that opened recently, only if he asks or if there are notable ones.

**Check freshness.** If "Updated" in `STATUS.md` is more than 3 hours old, the hourly job has stopped. Tell Mike, and point him to the Actions tab: https://github.com/mawx21-blip/paper-bets/actions

## More detail, if asked

Same raw address pattern: `https://raw.githubusercontent.com/mawx21-blip/paper-bets/main/<file>`

| Question | File |
| --- | --- |
| Machine-readable version of STATUS.md | `data/status.json` |
| Every opener bet with full detail | `bets_early.csv` |
| Every v2 morning bet | `bets.csv` |
| What the last hourly run saw | `data/latest_snapshot.json` |
| Every line change, per sport | `data/lines/nfl.csv`, `nba.csv`, `cfb.csv`, `cbb.csv` |
| When each game's line first appeared | `data/lines/state.json` (`baseline: true` = already up on the first run, real opening time unknown) |
| Current opener weights | `data/early_weights.json` |
| Why the model works the way it does | `model-notes.md` |

## Running a job on demand

Mike can run any job now from https://github.com/mawx21-blip/paper-bets/actions/workflows/paper-bets.yml: "Run workflow", then pick `snapshot`, `settle`, `daily` or `weekly`. If you have a GitHub token with Actions access, the same thing is a `workflow_dispatch` on that workflow with input `job`.

## Notes for Mike's messages

- Keep it short. Don't report runs where nothing new happened.
- Mike's messaging window is 7 AM to 7 PM CT. Anything outside it waits for the morning.

## What the opener strategy does (short)

When a game's line is still at DraftKings' opening number, the model's number is blended in by a per-sport weight equal to how much lines have historically moved toward the model after opening (`data/early_weights.json`, re-estimated weekly, gated at 3 standard errors). A paper bet is logged when expected value at the posted odds is at least +2%, one bet per game, price locked once logged. A weight of 0 means that market is off. Details and evidence: `model-notes.md`.

## Running it by hand (only if Actions is unavailable)

```bash
pip install -r requirements.txt
python3 snapshot.py && python3 status.py --job snapshot     # hourly
python3 settle.py   && python3 status.py --job settle       # 8 AM
python3 daily.py    && python3 status.py --job daily        # 9 AM
```

Needs `site.api.espn.com` and `sports.core.api.espn.com` reachable. Runs share a lock (`data/.run.lock`). If a command says another run is in progress, wait a few minutes. Commit and push the changed files afterwards, or the line history is lost. Never commit `.env`, keys or credentials.
