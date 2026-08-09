"""Public leaderboard rankings (Blast + exit velo only)."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Optional

from services import blast, hittrax


PUBLIC_METRICS = (
    "bat_speed_mph",
    "exit_velo_mph",
    "peak_hand_speed_mph",
    "rotational_acceleration_g",
    "most_improved_bat_speed",
    "most_improved_exit_velo",
)


def _window_days(window: str) -> int:
    w = (window or "30d").lower()
    if w.endswith("d"):
        try:
            return max(1, int(w[:-1]))
        except ValueError:
            return 30
    if w in ("week", "7d"):
        return 7
    if w in ("month", "30d"):
        return 30
    if w in ("90d", "quarter"):
        return 90
    return 30


def leaderboard(
    metric: str = "bat_speed_mph",
    window: str = "30d",
    limit: int = 25,
) -> dict[str, Any]:
    days = _window_days(window)
    end = date.today()
    start = end - timedelta(days=days - 1)
    metric = metric if metric in PUBLIC_METRICS else "bat_speed_mph"

    rows: list[dict[str, Any]] = []

    if metric == "exit_velo_mph":
        for r in hittrax.window_exit_velo(start, end):
            if r.get("exit_velo_mph") is None:
                continue
            rows.append(
                {
                    "player_name": r["player_name"],
                    "value": r["exit_velo_mph"],
                    "unit": "mph",
                    "n": r.get("contact_count", 0),
                }
            )
        rows.sort(key=lambda x: x["value"], reverse=True)
    elif metric == "most_improved_bat_speed":
        deltas = blast.period_delta_table(start, end)
        for r in deltas:
            d = r.get("delta_bat_speed_mph")
            if d is None:
                continue
            rows.append(
                {
                    "player_name": r["player_name"],
                    "value": d,
                    "unit": "mph Δ",
                    "current": r.get("bat_speed_mph"),
                    "prior": r.get("prior_bat_speed_mph"),
                    "n": r.get("swing_count", 0),
                }
            )
        rows.sort(key=lambda x: x["value"], reverse=True)
    elif metric == "most_improved_exit_velo":
        ev = hittrax.period_exit_velo_delta(start, end)
        for name, r in ev.items():
            d = r.get("delta_exit_velo_mph")
            if d is None:
                continue
            rows.append(
                {
                    "player_name": name,
                    "value": d,
                    "unit": "mph Δ",
                    "current": r.get("exit_velo_mph"),
                    "prior": r.get("prior_exit_velo_mph"),
                    "n": r.get("contact_count", 0),
                }
            )
        rows.sort(key=lambda x: x["value"], reverse=True)
    else:
        # bat_speed / hand speed / rotational accel
        for r in blast.window_averages(start, end):
            val = r.get(metric)
            if val is None:
                continue
            unit = "mph" if "speed" in metric else ("g" if "acceleration" in metric else "")
            rows.append(
                {
                    "player_name": r["player_name"],
                    "value": val,
                    "unit": unit,
                    "n": r.get("swing_count", 0),
                }
            )
        rows.sort(key=lambda x: x["value"], reverse=True)

    ranked = []
    for i, r in enumerate(rows[:limit], start=1):
        ranked.append({"rank": i, **r})

    return {
        "metric": metric,
        "window": window,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "rows": ranked,
    }


def spotlight(window: str = "30d") -> dict[str, Any]:
    """Top performer + most improved cards for the board."""
    top_bat = leaderboard("bat_speed_mph", window, limit=1)
    top_ev = leaderboard("exit_velo_mph", window, limit=1)
    improved_bat = leaderboard("most_improved_bat_speed", window, limit=1)
    improved_ev = leaderboard("most_improved_exit_velo", window, limit=1)

    def first(payload: dict) -> Optional[dict]:
        rows = payload.get("rows") or []
        return rows[0] if rows else None

    return {
        "window": window,
        "top_bat_speed": first(top_bat),
        "top_exit_velo": first(top_ev),
        "most_improved_bat_speed": first(improved_bat),
        "most_improved_exit_velo": first(improved_ev),
    }
