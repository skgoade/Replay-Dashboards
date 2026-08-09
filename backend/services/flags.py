"""Low-hanging fruit flags for the coach dashboard."""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from benchmarks import bat_speed_band, within_pct_of_lower_bound
from services import blast, hittrax, heat, players, vald

logger = logging.getLogger(__name__)

NEAR_BENCHMARK_PCT = 0.05
STAGNATION_WEEKS = 2
STAGNATION_IMPROVE_PCT = 0.01
STALE_ASSESSMENT_DAYS = 45
SPARSE_VALD_DAYS = 60
ACTIVE_SWING_DAYS = 30


def compute_flags() -> list[dict[str, Any]]:
    """
    Build prioritized development opportunity flags across active players.
    """
    end = date.today()
    start = end - timedelta(days=ACTIVE_SWING_DAYS)
    roster = players.list_players(start=start, end=end)
    heat_last = heat.last_assessment_map()
    vald_last = vald.last_trial_map()

    # Current window averages for near-benchmark
    avgs = {r["player_name"]: r for r in blast.window_averages(start, end)}
    ev_map = {r["player_name"]: r for r in hittrax.window_exit_velo(start, end)}

    # Stagnation windows (last 2 weeks vs prior 2 weeks) — computed once
    w_end = end
    w_start = end - timedelta(days=13)
    prior_end = w_start - timedelta(days=1)
    prior_start = prior_end - timedelta(days=13)
    cur_by_name = {r["player_name"]: r for r in blast.window_averages(w_start, w_end)}
    prv_by_name = {r["player_name"]: r for r in blast.window_averages(prior_start, prior_end)}

    flags: list[dict[str, Any]] = []

    for p in roster:
        name = p["player_name"]
        pid = p.get("player_id")
        cls = p.get("class")
        band = bat_speed_band(cls)
        avg = avgs.get(name) or {}
        bat = avg.get("bat_speed_mph")
        ev = (ev_map.get(name) or {}).get("exit_velo_mph")

        # Near benchmark — bat speed
        if bat is not None and within_pct_of_lower_bound(
            bat, band["bat_speed_low"], NEAR_BENCHMARK_PCT
        ):
            gap = round(band["bat_speed_low"] - bat, 2)
            flags.append(
                {
                    "player_id": pid,
                    "player_name": name,
                    "class": cls,
                    "flag_type": "near_benchmark",
                    "metric": "bat_speed_mph",
                    "severity": "medium",
                    "message": (
                        f"Bat speed {bat} mph is {gap} mph below "
                        f"{band['level']} floor ({band['bat_speed_low']})"
                    ),
                    "value": bat,
                    "threshold": band["bat_speed_low"],
                }
            )

        # Near benchmark — exit velo uses same mph floor as rough proxy
        if ev is not None and within_pct_of_lower_bound(
            ev, band["bat_speed_low"], NEAR_BENCHMARK_PCT
        ):
            gap = round(band["bat_speed_low"] - ev, 2)
            flags.append(
                {
                    "player_id": pid,
                    "player_name": name,
                    "class": cls,
                    "flag_type": "near_benchmark",
                    "metric": "exit_velo_mph",
                    "severity": "medium",
                    "message": (
                        f"Exit velo {ev} mph is {gap} mph below "
                        f"{band['level']} bat-speed floor proxy ({band['bat_speed_low']})"
                    ),
                    "value": ev,
                    "threshold": band["bat_speed_low"],
                }
            )

        # Stagnation
        cur_row = cur_by_name.get(name) or {}
        prv_row = prv_by_name.get(name) or {}
        cur_bat = cur_row.get("bat_speed_mph")
        prv_bat = prv_row.get("bat_speed_mph")
        cur_swings = cur_row.get("swing_count", 0)
        prv_swings = prv_row.get("swing_count", 0)
        if (
            cur_bat is not None
            and prv_bat is not None
            and prv_bat > 0
            and cur_swings >= 5
            and prv_swings >= 5
        ):
            change = (cur_bat - prv_bat) / prv_bat
            if change < STAGNATION_IMPROVE_PCT:
                flags.append(
                    {
                        "player_id": pid,
                        "player_name": name,
                        "class": cls,
                        "flag_type": "stagnation",
                        "metric": "bat_speed_mph",
                        "severity": "high" if change < 0 else "medium",
                        "message": (
                            f"Bat speed {'regressed' if change < 0 else 'flat'} "
                            f"({prv_bat} → {cur_bat} mph over 2 weeks)"
                        ),
                        "value": cur_bat,
                        "prior_value": prv_bat,
                        "delta_pct": round(change * 100, 2),
                    }
                )

        # Stale HEAT assessment
        last_a = heat_last.get(name)
        if p.get("swing_count", 0) >= 5:
            if last_a is None:
                flags.append(
                    {
                        "player_id": pid,
                        "player_name": name,
                        "class": cls,
                        "flag_type": "stale_assessment",
                        "metric": "heat_assessment",
                        "severity": "medium",
                        "message": "Active hitter with no HEAT assessment on record",
                        "value": None,
                        "threshold_days": STALE_ASSESSMENT_DAYS,
                    }
                )
            else:
                age = (end - last_a).days
                if age > STALE_ASSESSMENT_DAYS:
                    flags.append(
                        {
                            "player_id": pid,
                            "player_name": name,
                            "class": cls,
                            "flag_type": "stale_assessment",
                            "metric": "heat_assessment",
                            "severity": "low",
                            "message": f"Last HEAT assessment {age} days ago ({last_a.isoformat()})",
                            "value": last_a.isoformat(),
                            "threshold_days": STALE_ASSESSMENT_DAYS,
                        }
                    )

        # Sparse VALD testing
        last_v = vald_last.get(name)
        if p.get("swing_count", 0) >= 5:
            if last_v is None:
                flags.append(
                    {
                        "player_id": pid,
                        "player_name": name,
                        "class": cls,
                        "flag_type": "sparse_testing",
                        "metric": "vald",
                        "severity": "low",
                        "message": "Active hitter with no VALD ForceDecks trials on record",
                        "value": None,
                        "threshold_days": SPARSE_VALD_DAYS,
                    }
                )
            else:
                age = (end - last_v).days
                if age > SPARSE_VALD_DAYS:
                    flags.append(
                        {
                            "player_id": pid,
                            "player_name": name,
                            "class": cls,
                            "flag_type": "sparse_testing",
                            "metric": "vald",
                            "severity": "low",
                            "message": f"Last VALD trial {age} days ago ({last_v.isoformat()})",
                            "value": last_v.isoformat(),
                            "threshold_days": SPARSE_VALD_DAYS,
                        }
                    )

    priority_order = {"high": 0, "medium": 1, "low": 2}
    flags.sort(
        key=lambda f: (
            priority_order.get(f.get("severity", "low"), 9),
            f.get("player_name") or "",
        )
    )
    return flags
