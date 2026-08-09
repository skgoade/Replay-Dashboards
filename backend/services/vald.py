"""VALD ForceDecks trends for coach dashboard."""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any, Optional

from db import get_db_connection

logger = logging.getLogger(__name__)

# Key metrics surfaced on coach trends (subset of HEAT PDF cards).
VALD_SERIES = {
    "cmj": {
        "table": "VALD_FD_CMJ",
        "metrics": [
            "Jump Height (Flight Time)",
            "Peak Power / BM",
            "RSI-modified",
        ],
    },
    "sj": {
        "table": "VALD_FD_SJ",
        "metrics": [
            "Jump Height (Flight Time)",
            "Peak Power / BM",
        ],
    },
    "hj": {
        "table": "VALD_FD_HJ",
        "metrics": [
            "Best RSI (Jump Height/Contact Time)",
            "Best Jump Height (Flight Time)",
        ],
    },
    "imtp": {
        "table": "VALD_FD_IMTP",
        "metrics": [
            "Peak Vertical Force / BM",
            "Peak Vertical Force",
            "RFD - 100ms",
        ],
    },
}


def _slug(col: str) -> str:
    return (
        col.lower()
        .replace(" ", "_")
        .replace("/", "_")
        .replace("(", "")
        .replace(")", "")
        .replace("%", "pct")
        .replace("-", "_")
    )


def trends_for_player(
    player_name: str,
    start: date,
    end: date,
) -> dict[str, list[dict[str, Any]]]:
    """Daily max per VALD test type for athleteName in window."""
    conn = get_db_connection()
    end_ts = datetime.combine(end, time(23, 59, 59))
    start_ts = datetime.combine(start, time.min)
    out: dict[str, list[dict[str, Any]]] = {}
    try:
        for key, cfg in VALD_SERIES.items():
            cols = cfg["metrics"]
            select_parts = ["DATE(recordedEST) AS session_date"] + [
                f"MAX(`{c}`) AS `{_slug(c)}`" for c in cols
            ]
            sql = f"""
                SELECT {", ".join(select_parts)}
                FROM `{cfg["table"]}`
                WHERE athleteName = %s
                  AND recordedEST BETWEEN %s AND %s
                GROUP BY DATE(recordedEST)
                ORDER BY session_date
            """
            try:
                cur = conn.cursor(dictionary=True)
                cur.execute(sql, (player_name, start_ts, end_ts))
                rows = cur.fetchall() or []
                cur.close()
                series = []
                for r in rows:
                    d = r.get("session_date")
                    point: dict[str, Any] = {
                        "date": d.isoformat() if hasattr(d, "isoformat") else str(d)[:10]
                    }
                    for c in cols:
                        slug = _slug(c)
                        v = r.get(slug)
                        point[slug] = round(float(v), 3) if v is not None else None
                    series.append(point)
                out[key] = series
            except Exception as e:
                logger.warning("VALD trends %s failed: %s", key, e)
                out[key] = []
        return out
    finally:
        conn.close()


def last_trial_date(player_name: str) -> Optional[str]:
    """Most recent VALD trial across all FD tables."""
    conn = get_db_connection()
    latest: Optional[datetime] = None
    try:
        for cfg in VALD_SERIES.values():
            try:
                cur = conn.cursor()
                cur.execute(
                    f"""
                    SELECT MAX(recordedEST) FROM `{cfg["table"]}`
                    WHERE athleteName = %s
                    """,
                    (player_name,),
                )
                row = cur.fetchone()
                cur.close()
                if row and row[0]:
                    ts = row[0]
                    if latest is None or ts > latest:
                        latest = ts
            except Exception as e:
                logger.warning("VALD last trial failed: %s", e)
        if latest is None:
            return None
        if hasattr(latest, "date"):
            return latest.date().isoformat()
        return str(latest)[:10]
    finally:
        conn.close()


def players_with_recent_activity(days: int = 30) -> set[str]:
    """Athlete names with any VALD trial in the last N days."""
    conn = get_db_connection()
    cutoff = datetime.now() - timedelta(days=days)
    names: set[str] = set()
    try:
        for cfg in VALD_SERIES.values():
            try:
                cur = conn.cursor()
                cur.execute(
                    f"""
                    SELECT DISTINCT athleteName FROM `{cfg["table"]}`
                    WHERE recordedEST >= %s AND athleteName IS NOT NULL
                    """,
                    (cutoff,),
                )
                for (n,) in cur.fetchall():
                    if n:
                        names.add(n)
                cur.close()
            except Exception as e:
                logger.warning("VALD recent activity failed: %s", e)
        return names
    finally:
        conn.close()


def last_trial_map() -> dict[str, date]:
    """athleteName → last trial date across FD tables."""
    conn = get_db_connection()
    out: dict[str, date] = {}
    try:
        for cfg in VALD_SERIES.values():
            try:
                cur = conn.cursor()
                cur.execute(
                    f"""
                    SELECT athleteName, MAX(recordedEST)
                    FROM `{cfg["table"]}`
                    WHERE athleteName IS NOT NULL
                    GROUP BY athleteName
                    """
                )
                for name, ts in cur.fetchall():
                    if not name or not ts:
                        continue
                    d = ts.date() if hasattr(ts, "date") else date.fromisoformat(str(ts)[:10])
                    prev = out.get(name)
                    if prev is None or d > prev:
                        out[name] = d
                cur.close()
            except Exception as e:
                logger.warning("VALD last_trial_map failed: %s", e)
        return out
    finally:
        conn.close()
