"""Blast swing aggregates and daily trends."""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any, Optional

from db import get_db_connection
from units import BLAST_METRIC_KEYS, metric_select_sql

logger = logging.getLogger(__name__)


def _avg(vals: list[float]) -> Optional[float]:
    if not vals:
        return None
    return round(sum(vals) / len(vals), 2)


def daily_trends(
    player_id: Any,
    player_name: str,
    start: date,
    end: date,
) -> list[dict[str, Any]]:
    """Daily means of display-unit Blast KPIs for a player."""
    conn = get_db_connection()
    try:
        select = metric_select_sql(conn)
        cur = conn.cursor(dictionary=True)
        if player_id is not None:
            where = "player_id = %s"
            key = player_id
        else:
            where = "player_name = %s"
            key = player_name
        sql = f"""
            SELECT
                swing_date AS d,
                AVG(bat_speed_mph) AS bat_speed_mph,
                AVG(attack_angle_deg) AS attack_angle_deg,
                AVG(peak_hand_speed_mph) AS peak_hand_speed_mph,
                AVG(time_to_contact_s) AS time_to_contact_s,
                AVG(rotational_acceleration_g) AS rotational_acceleration_g,
                AVG(on_plane_efficiency_pct) AS on_plane_efficiency_pct,
                AVG(connection_at_impact_deg) AS connection_at_impact_deg,
                AVG(early_connection_deg) AS early_connection_deg,
                COUNT(*) AS swing_count
            FROM (
                SELECT {select}
                FROM blast_swing_metrics_PROD
                WHERE {where}
                  AND created_date BETWEEN %s AND %s
            ) s
            WHERE bat_speed_mph IS NOT NULL OR attack_angle_deg IS NOT NULL
            GROUP BY swing_date
            ORDER BY swing_date
        """
        cur.execute(sql, (key, start, end))
        rows = cur.fetchall() or []
        out = []
        for r in rows:
            point = {
                "date": r["d"].isoformat() if hasattr(r["d"], "isoformat") else str(r["d"])[:10],
                "swing_count": int(r.get("swing_count") or 0),
            }
            for k in BLAST_METRIC_KEYS:
                v = r.get(k)
                point[k] = round(float(v), 2) if v is not None else None
            out.append(point)
        return out
    finally:
        conn.close()


def window_averages(
    start: date,
    end: date,
    q: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Per-player averages over a date window (for coach table / leaderboard)."""
    conn = get_db_connection()
    try:
        select = metric_select_sql(conn)
        cur = conn.cursor(dictionary=True)
        name_filter = ""
        params: list[Any] = [start, end]
        if q:
            name_filter = "AND player_name LIKE %s"
            params.append(f"%{q}%")
        sql = f"""
            SELECT
                player_id,
                player_name,
                AVG(bat_speed_mph) AS bat_speed_mph,
                AVG(attack_angle_deg) AS attack_angle_deg,
                AVG(peak_hand_speed_mph) AS peak_hand_speed_mph,
                AVG(time_to_contact_s) AS time_to_contact_s,
                AVG(rotational_acceleration_g) AS rotational_acceleration_g,
                AVG(on_plane_efficiency_pct) AS on_plane_efficiency_pct,
                AVG(connection_at_impact_deg) AS connection_at_impact_deg,
                AVG(early_connection_deg) AS early_connection_deg,
                COUNT(*) AS swing_count,
                MAX(swing_date) AS last_swing
            FROM (
                SELECT
                    player_id,
                    player_name,
                    {select}
                FROM blast_swing_metrics_PROD
                WHERE created_date BETWEEN %s AND %s
                  AND player_name IS NOT NULL
                  {name_filter}
            ) s
            GROUP BY player_id, player_name
            HAVING COUNT(*) >= 1
        """
        cur.execute(sql, params)
        rows = cur.fetchall() or []
        out = []
        for r in rows:
            item = {
                "player_id": r.get("player_id"),
                "player_name": r["player_name"],
                "swing_count": int(r.get("swing_count") or 0),
                "last_swing": (
                    r["last_swing"].isoformat()
                    if hasattr(r.get("last_swing"), "isoformat")
                    else str(r.get("last_swing") or "")[:10] or None
                ),
            }
            for k in BLAST_METRIC_KEYS:
                v = r.get(k)
                item[k] = round(float(v), 2) if v is not None else None
            out.append(item)
        return out
    finally:
        conn.close()


def period_delta_table(
    start: date,
    end: date,
    q: Optional[str] = None,
) -> list[dict[str, Any]]:
    """
    Current-window averages vs equal-length prior window, with deltas.
    """
    days = (end - start).days + 1
    prior_end = start - timedelta(days=1)
    prior_start = prior_end - timedelta(days=days - 1)

    current = {
        (r.get("player_id"), r["player_name"]): r
        for r in window_averages(start, end, q)
    }
    prior = {
        (r.get("player_id"), r["player_name"]): r
        for r in window_averages(prior_start, prior_end, q)
    }

    keys = set(current) | set(prior)
    rows = []
    for key in keys:
        cur = current.get(key) or {}
        prv = prior.get(key) or {}
        name = cur.get("player_name") or prv.get("player_name")
        pid = cur.get("player_id") if cur else prv.get("player_id")
        row: dict[str, Any] = {
            "player_id": pid,
            "player_name": name,
            "id": str(pid) if pid is not None else name,
            "swing_count": cur.get("swing_count", 0),
            "prior_swing_count": prv.get("swing_count", 0),
            "last_swing": cur.get("last_swing") or prv.get("last_swing"),
        }
        for m in BLAST_METRIC_KEYS:
            cval = cur.get(m)
            pval = prv.get(m)
            row[m] = cval
            row[f"prior_{m}"] = pval
            if cval is not None and pval is not None:
                row[f"delta_{m}"] = round(cval - pval, 2)
            else:
                row[f"delta_{m}"] = None
        rows.append(row)
    rows.sort(key=lambda r: (r.get("player_name") or "").lower())
    return rows


def weekly_bat_speed(
    player_id: Any,
    player_name: str,
    weeks: int = 4,
) -> list[dict[str, Any]]:
    """Weekly mean bat speed for stagnation checks."""
    end = date.today()
    start = end - timedelta(days=weeks * 7)
    daily = daily_trends(player_id, player_name, start, end)
    # bucket by ISO week
    buckets: dict[str, list[float]] = {}
    for p in daily:
        if p.get("bat_speed_mph") is None:
            continue
        d = date.fromisoformat(p["date"])
        iso = f"{d.isocalendar()[0]}-W{d.isocalendar()[1]:02d}"
        buckets.setdefault(iso, []).append(float(p["bat_speed_mph"]))
    return [
        {"week": w, "bat_speed_mph": _avg(vs)}
        for w, vs in sorted(buckets.items())
    ]
