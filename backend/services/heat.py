"""HEAT hitting assessment history for coach dashboard."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any, Optional

from db import get_db_connection

logger = logging.getLogger(__name__)


def assessments_for_player(
    player_name: str,
    start: Optional[date] = None,
    end: Optional[date] = None,
) -> list[dict[str, Any]]:
    conn = get_db_connection()
    try:
        cur = conn.cursor(dictionary=True)
        sql = """
            SELECT
                assessment_id,
                assessment_date,
                assessment_type,
                trainer_name,
                notes,
                used_blast,
                used_hittrax,
                used_vald,
                previous_assessment_id,
                report_gcs_uri
            FROM hitting_assessments
            WHERE player_name = %s
        """
        params: list[Any] = [player_name]
        if start:
            sql += " AND assessment_date >= %s"
            params.append(start)
        if end:
            sql += " AND assessment_date <= %s"
            params.append(end)
        sql += " ORDER BY assessment_date ASC"
        try:
            cur.execute(sql, params)
            rows = cur.fetchall() or []
        except Exception as e:
            logger.warning("HEAT assessments query failed: %s", e)
            return []
        out = []
        for r in rows:
            d = r.get("assessment_date")
            out.append(
                {
                    "assessment_id": r.get("assessment_id"),
                    "date": d.isoformat() if hasattr(d, "isoformat") else str(d)[:10],
                    "assessment_type": r.get("assessment_type"),
                    "trainer_name": r.get("trainer_name"),
                    "notes": r.get("notes"),
                    "used_blast": bool(r.get("used_blast")),
                    "used_hittrax": bool(r.get("used_hittrax")),
                    "used_vald": bool(r.get("used_vald")),
                    "previous_assessment_id": r.get("previous_assessment_id"),
                    "has_report": bool(r.get("report_gcs_uri")),
                }
            )
        return out
    finally:
        conn.close()


def last_assessment_map() -> dict[str, date]:
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT player_name, MAX(assessment_date)
            FROM hitting_assessments
            GROUP BY player_name
            """
        )
        out: dict[str, date] = {}
        for name, d in cur.fetchall():
            if not name or not d:
                continue
            if isinstance(d, datetime):
                out[name] = d.date()
            elif isinstance(d, date):
                out[name] = d
            else:
                out[name] = date.fromisoformat(str(d)[:10])
        return out
    except Exception as e:
        logger.warning("HEAT last_assessment_map failed: %s", e)
        return {}
    finally:
        conn.close()


def stale_threshold_days() -> int:
    return 45
