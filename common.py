"""Shared config for Wilem's paper-betting model. PAPER ONLY - no sportsbook is ever contacted."""
import os, json, datetime as dt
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

def ct_now():
    return dt.datetime.now(CT)

def to_ct(iso_z):
    """ESPN '2026-12-06T21:05Z' -> aware datetime in Central time."""
    d = dt.datetime.strptime(iso_z, "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc)
    return d.astimezone(CT)
