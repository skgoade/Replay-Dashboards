"""HitTrax exit velocity aggregates and daily trends."""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any, Optional

from db import get_db_connection

logger = logging.getLogger(__name__)

MPS_TO_MPH = 2.23694


def _day_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    return (
        datetime.combine(start, time.min),
        datetime.combine(end, time(23, 59, 59)),
    )


def daily_exit_velo(player_name: str, start: date, end: date) -> list[dict[str, Any]]:
    """Daily mean exit velo (mph) for a player by name."""
    conn = get_db_connection()
    start_ts, end_ts = _day_bounds(start, end)
    queries = [
        f"""
        SELECT DATE(p.TS) AS d,
               AVG(p.Velo * {MPS_TO_MPH}) AS exit_velo_mph,
               COUNT(*) AS contact_count
        FROM hittrax_plays p
        INNER JOIN hittrax_session s
          ON p.SnId = s.Id AND p.SnUId = s.UId
        WHERE s.UserName = %s
          AND p.TS BETWEEN %s AND %s
          AND p.Velo > 0
        GROUP BY DATE(p.TS)
        ORDER BY d
        """,
        """
        SELECT DATE(TS) AS d,
               AVG(Velo) AS exit_velo_mph,
               COUNT(*) AS contact_count
        FROM HitTraxSwingSilver
        WHERE UserName = %s AND TS BETWEEN %s AND %s AND Velo > 0
        GROUP BY DATE(TS)
        ORDER BY d
        """,
        """
        SELECT DATE(TS) AS d,
               AVG(Velo) AS exit_velo_mph,
               COUNT(*) AS contact_count
        FROM RBI_HitTraxSwingSilver
        WHERE UserName = %s AND TS BETWEEN %s AND %s AND Velo > 0
        GROUP BY DATE(TS)
        ORDER BY d
        """,
    ]
    try:
        for sql in queries:
            try:
                cur = conn.cursor(dictionary=True)
                cur.execute(sql, (player_name, start_ts, end_ts))
                rows = cur.fetchall() or []
                cur.close()
                if rows:
                    return [
                        {
                            "date": (
                                r["d"].isoformat()
                                if hasattr(r["d"], "isoformat")
                                else str(r["d"])[:10]
                            ),
                            "exit_velo_mph": round(float(r["exit_velo_mph"]), 2)
                            if r.get("exit_velo_mph") is not None
                            else None,
                            "contact_count": int(r.get("contact_count") or 0),
                        }
                        for r in rows
                    ]
            except Exception as e:
                logger.warning("HitTrax daily query failed: %s", e)
        return []
    finally:
        conn.close()


def window_exit_velo(
    start: date,
    end: date,
    q: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Per-player mean exit velo over a window."""
    conn = get_db_connection()
    start_ts, end_ts = _day_bounds(start, end)
    name_filter = ""
    params: list[Any] = [start_ts, end_ts]
    if q:
        name_filter = "AND s.UserName LIKE %s"
        params.append(f"%{q}%")

    queries = [
        f"""
        SELECT s.UserName AS player_name,
               AVG(p.Velo * {MPS_TO_MPH}) AS exit_velo_mph,
               COUNT(*) AS contact_count,
               MAX(p.TS) AS last_contact
        FROM hittrax_plays p
        INNER JOIN hittrax_session s
          ON p.SnId = s.Id AND p.SnUId = s.UId
        WHERE p.TS BETWEEN %s AND %s
          AND p.Velo > 0
          AND s.UserName IS NOT NULL
          {name_filter}
        GROUP BY s.UserName
        """,
        # silver fallbacks use UserName directly
    ]
    if q:
        silver_filter = "AND UserName LIKE %s"
        silver_params: list[Any] = [start_ts, end_ts, f"%{q}%"]
    else:
        silver_filter = ""
        silver_params = [start_ts, end_ts]

    queries.append(
        f"""
        SELECT UserName AS player_name,
               AVG(Velo) AS exit_velo_mph,
               COUNT(*) AS contact_count,
               MAX(TS) AS last_contact
        FROM HitTraxSwingSilver
        WHERE TS BETWEEN %s AND %s AND Velo > 0
          AND UserName IS NOT NULL
          {silver_filter}
        GROUP BY UserName
        """
    )

    try:
        for i, sql in enumerate(queries):
            try:
                cur = conn.cursor(dictionary=True)
                p = params if i == 0 else silver_params
                cur.execute(sql, p)
                rows = cur.fetchall() or []
                cur.close()
                if rows:
                    return [
                        {
                            "player_name": r["player_name"],
                            "exit_velo_mph": round(float(r["exit_velo_mph"]), 2)
                            if r.get("exit_velo_mph") is not None
                            else None,
                            "contact_count": int(r.get("contact_count") or 0),
                        }
                        for r in rows
                    ]
            except Exception as e:
                logger.warning("HitTrax window query failed: %s", e)
        return []
    finally:
        conn.close()


def period_exit_velo_delta(start: date, end: date) -> dict[str, dict[str, Any]]:
    """Map player_name → current/prior exit velo + delta."""
    days = (end - start).days + 1
    prior_end = start - timedelta(days=1)
    prior_start = prior_end - timedelta(days=days - 1)
    cur = {r["player_name"]: r for r in window_exit_velo(start, end)}
    prv = {r["player_name"]: r for r in window_exit_velo(prior_start, prior_end)}
    out: dict[str, dict[str, Any]] = {}
    for name in set(cur) | set(prv):
        c = cur.get(name, {})
        p = prv.get(name, {})
        cval = c.get("exit_velo_mph")
        pval = p.get("exit_velo_mph")
        out[name] = {
            "exit_velo_mph": cval,
            "prior_exit_velo_mph": pval,
            "delta_exit_velo_mph": (
                round(cval - pval, 2) if cval is not None and pval is not None else None
            ),
            "contact_count": c.get("contact_count", 0),
        }
    return out
