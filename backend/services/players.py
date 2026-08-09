"""Player roster helpers — Blast IDs + RBI_Players.Class join by name."""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from typing import Any, Optional

from db import get_db_connection

logger = logging.getLogger(__name__)


def _norm_name(name: Optional[str]) -> str:
    if not name:
        return ""
    return re.sub(r"\s+", " ", str(name).strip().lower())


def _as_date(v: Any) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    s = str(v)
    return s[:10] if s else None


def parse_date(s: Optional[str], default: date) -> date:
    if not s:
        return default
    return datetime.strptime(s[:10], "%Y-%m-%d").date()


def default_range(days: int = 90) -> tuple[date, date]:
    end = date.today()
    start = end - timedelta(days=days)
    return start, end


def list_players(
    q: Optional[str] = None,
    player_class: Optional[str] = None,
    start: Optional[date] = None,
    end: Optional[date] = None,
) -> list[dict[str, Any]]:
    """
    Roster from Blast swings in window, left-joined to RBI_Players.Class.
    Identity: prefer player_id; always include player_name.
    """
    if start is None or end is None:
        start, end = default_range()

    conn = get_db_connection()
    try:
        cur = conn.cursor(dictionary=True)
        sql = """
            SELECT
                COALESCE(CAST(MAX(player_id) AS CHAR), player_name) AS id,
                player_name,
                MAX(player_id) AS player_id,
                MAX(handedness) AS handedness,
                MAX(created_date) AS last_swing,
                COUNT(*) AS swing_count
            FROM blast_swing_metrics_PROD
            WHERE created_date BETWEEN %s AND %s
              AND player_name IS NOT NULL
              AND TRIM(player_name) <> ''
        """
        params: list[Any] = [start, end]
        if q:
            sql += " AND player_name LIKE %s"
            params.append(f"%{q}%")
        sql += """
            GROUP BY player_name
            ORDER BY player_name
        """
        cur.execute(sql, params)
        rows = cur.fetchall() or []

        class_map = _rbi_class_map(cur)
        heat_map = _heat_last_map(cur)
        out: list[dict[str, Any]] = []
        for r in rows:
            name = r["player_name"]
            cls = class_map.get(_norm_name(name))
            if player_class and (cls or "").lower() != player_class.lower():
                # also allow substring match on class
                if player_class.lower() not in (cls or "").lower():
                    continue
            pid = r.get("player_id")
            out.append(
                {
                    "id": str(pid) if pid is not None else name,
                    "player_id": pid,
                    "player_name": name,
                    "class": cls,
                    "handedness": r.get("handedness"),
                    "last_swing": _as_date(r.get("last_swing")),
                    "swing_count": int(r.get("swing_count") or 0),
                    "last_assessment": heat_map.get(_norm_name(name)),
                }
            )
        cur.close()
        return out
    finally:
        conn.close()


def _rbi_class_map(cur) -> dict[str, str]:
    try:
        cur.execute(
            "SELECT PlayerName, Class FROM RBI_Players WHERE PlayerName IS NOT NULL"
        )
        rows = cur.fetchall() or []
        return {
            _norm_name(r["PlayerName"]): str(r["Class"]) if r.get("Class") is not None else None
            for r in rows
            if r.get("PlayerName")
        }
    except Exception as e:
        logger.warning("RBI_Players lookup failed: %s", e)
        return {}


def _heat_last_map(cur) -> dict[str, str]:
    try:
        cur.execute(
            """
            SELECT player_name, MAX(assessment_date) AS last_a
            FROM hitting_assessments
            GROUP BY player_name
            """
        )
        rows = cur.fetchall() or []
        return {
            _norm_name(r["player_name"]): _as_date(r.get("last_a"))
            for r in rows
            if r.get("player_name")
        }
    except Exception as e:
        logger.warning("HEAT last assessment lookup failed: %s", e)
        return {}


def resolve_player(player_key: str) -> dict[str, Any]:
    """Resolve URL id (numeric player_id or name) to player_id + name."""
    conn = get_db_connection()
    try:
        cur = conn.cursor(dictionary=True)
        # Try as player_id
        if player_key.isdigit() or re.fullmatch(r"[0-9a-fA-F-]{8,}", player_key):
            cur.execute(
                """
                SELECT player_id, player_name, MAX(created_date) AS last_swing
                FROM blast_swing_metrics_PROD
                WHERE CAST(player_id AS CHAR) = %s
                GROUP BY player_id, player_name
                LIMIT 1
                """,
                (player_key,),
            )
            row = cur.fetchone()
            if row:
                cls = _rbi_class_map(cur).get(_norm_name(row["player_name"]))
                return {
                    "player_id": row["player_id"],
                    "player_name": row["player_name"],
                    "class": cls,
                    "last_swing": _as_date(row.get("last_swing")),
                }

        cur.execute(
            """
            SELECT player_id, player_name, MAX(created_date) AS last_swing
            FROM blast_swing_metrics_PROD
            WHERE player_name = %s
            GROUP BY player_id, player_name
            ORDER BY COUNT(*) DESC
            LIMIT 1
            """,
            (player_key,),
        )
        row = cur.fetchone()
        if not row:
            # case-insensitive
            cur.execute(
                """
                SELECT player_id, player_name, MAX(created_date) AS last_swing
                FROM blast_swing_metrics_PROD
                WHERE LOWER(player_name) = LOWER(%s)
                GROUP BY player_id, player_name
                ORDER BY COUNT(*) DESC
                LIMIT 1
                """,
                (player_key,),
            )
            row = cur.fetchone()
        if not row:
            return {"player_id": None, "player_name": player_key, "class": None}
        cls = _rbi_class_map(cur).get(_norm_name(row["player_name"]))
        return {
            "player_id": row["player_id"],
            "player_name": row["player_name"],
            "class": cls,
            "last_swing": _as_date(row.get("last_swing")),
        }
    finally:
        conn.close()


def list_classes() -> list[str]:
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT DISTINCT Class FROM RBI_Players
            WHERE Class IS NOT NULL AND TRIM(Class) <> ''
            ORDER BY Class
            """
        )
        return [str(r[0]) for r in cur.fetchall()]
    except Exception as e:
        logger.warning("list_classes failed: %s", e)
        return []
    finally:
        conn.close()
