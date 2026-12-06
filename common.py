"""Shared config for Wilem's paper-betting model. PAPER ONLY - no sportsbook is ever contacted."""
import os, json, time, contextlib, datetime as dt
from zoneinfo import ZoneInfo

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
CT = ZoneInfo("America/Chicago")
ESPN = "https://site.api.espn.com/apis/site/v2/sports"

# key -> espn path, season start (first day to scan), extra query params, Odds API sport key
SPORTS = {
    "nfl":   dict(path="football/nfl",                   start="2026-09-01", params={},                 odds_key="americanfootball_nfl",   label="NFL"),
    "nba":   dict(path="basketball/nba",                 start="2026-10-20", params={},                 odds_key="basketball_nba",         label="NBA"),
    "cfb":   dict(path="football/college-football",      start="2026-08-25", params={"groups": "80"},   odds_key="americanfootball_ncaaf", label="CFB"),
    "cbb":   dict(path="basketball/mens-college-basketball", start="2026-11-01", params={"groups": "50"}, odds_key="basketball_ncaab",   label="CBB"),
}

# ---- Past seasons (research only) ----
# Set PB_SEASON=2025-26 to point every script at data/seasons/2025-26/ with that season's dates. Unset (the default), the
# scripts work on the current season exactly as before. `end` stops fetch_scores at the season's last games; `bt_start` is
# where the walk-forward backtest starts (same points in the season as the current START dates in backtest.py).
PAST_SEASONS = {
    "2025-26": dict(
        start={"nfl": "2025-09-01", "nba": "2025-10-20", "cfb": "2025-08-20", "cbb": "2025-11-01"},
        end={"nfl": "2026-02-15", "nba": "2026-06-30", "cfb": "2026-01-25", "cbb": "2026-04-10"},
        bt_start={"nfl": "2025-10-09", "nba": "2025-11-16", "cfb": "2025-09-28", "cbb": "2025-11-21"}),
}
SEASON = os.environ.get("PB_SEASON") or None
SEASON_END, BT_START = {}, None
if SEASON:
    if SEASON not in PAST_SEASONS: raise SystemExit(f"unknown PB_SEASON {SEASON!r}; known: {', '.join(PAST_SEASONS)}")
    _cfg = PAST_SEASONS[SEASON]
    DATA = os.path.join(BASE, "data", "seasons", SEASON)
    os.makedirs(DATA, exist_ok=True)
    for _s in SPORTS: SPORTS[_s]["start"] = _cfg["start"][_s]
    SEASON_END = {s: dt.date.fromisoformat(d) for s, d in _cfg["end"].items()}
    BT_START = dict(_cfg["bt_start"])

def ct_now():
    return dt.datetime.now(CT)

def to_ct(iso_z):
    """ESPN '2026-12-06T21:05Z' -> aware datetime in Central time."""
    d = dt.datetime.strptime(iso_z, "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc)
    return d.astimezone(CT)

LOCK = os.path.join(DATA, ".run.lock")

@contextlib.contextmanager
def run_lock(max_age_min=45):
    """Stops two runs (snapshot / daily / settle) writing the same files at once. A lock older than max_age_min is stale."""
    if os.path.exists(LOCK) and time.time() - os.path.getmtime(LOCK) < max_age_min * 60:
        raise SystemExit("another run is in progress (data/.run.lock); try again in a few minutes")
    open(LOCK, "w").write(str(os.getpid()))
    try: yield
    finally:
        try: os.remove(LOCK)
        except FileNotFoundError: pass
