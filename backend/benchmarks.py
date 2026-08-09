"""Blast performance benchmark bands (from monthly PDF report)."""
from __future__ import annotations

from typing import Optional

# Bat speed mph lower/upper from generate_reports_with_logo benchmarks table.
LEVEL_BANDS: dict[str, dict[str, float]] = {
    "Pro": {"bat_speed_low": 66.0, "bat_speed_high": 78.0},
    "College": {"bat_speed_low": 66.0, "bat_speed_high": 75.0},
    "HS Varsity": {"bat_speed_low": 60.0, "bat_speed_high": 70.0},
    "HS JV": {"bat_speed_low": 55.0, "bat_speed_high": 65.0},
    "Middle School": {"bat_speed_low": 50.0, "bat_speed_high": 60.0},
    "Youth": {"bat_speed_low": 40.0, "bat_speed_high": 55.0},
}

DEFAULT_LEVEL = "HS Varsity"

# Map RBI_Players.Class (graduation year / cohort strings) → benchmark level.
# Unknown classes fall back to DEFAULT_LEVEL.
CLASS_TO_LEVEL: dict[str, str] = {
    "pro": "Pro",
    "college": "College",
    "hs": "HS Varsity",
    "varsity": "HS Varsity",
    "jv": "HS JV",
    "ms": "Middle School",
    "middle": "Middle School",
    "youth": "Youth",
}


def resolve_level(player_class: Optional[str]) -> str:
    if not player_class:
        return DEFAULT_LEVEL
    raw = str(player_class).strip()
    key = raw.lower()
    if key in CLASS_TO_LEVEL:
        return CLASS_TO_LEVEL[key]
    # Graduation year heuristic: 2026–2029 ≈ HS, earlier ≈ college/pro unknown
    try:
        year = int(raw)
        # Relative to ~2026 season
        if year >= 2030:
            return "Middle School"
        if year >= 2027:
            return "HS Varsity"
        if year >= 2025:
            return "HS Varsity"
        if year >= 2020:
            return "College"
    except ValueError:
        pass
    for token, level in CLASS_TO_LEVEL.items():
        if token in key:
            return level
    return DEFAULT_LEVEL


def bat_speed_band(player_class: Optional[str]) -> dict[str, float]:
    level = resolve_level(player_class)
    return {"level": level, **LEVEL_BANDS[level]}


def within_pct_of_lower_bound(value: float, low: float, pct: float = 0.05) -> bool:
    """True when value is below the band low but within `pct` of it (near miss)."""
    if value is None or low <= 0:
        return False
    if value >= low:
        return False
    return value >= low * (1.0 - pct)
