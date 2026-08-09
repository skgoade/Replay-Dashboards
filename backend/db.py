"""Shared MySQL connection helpers for PlayerDev."""
from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from typing import Any, Iterator

import mysql.connector
from mysql.connector.constants import ClientFlag

logger = logging.getLogger(__name__)

_swing_cols_cache: set[str] | None = None


def _allow_clear_password_via_auth_proxy() -> None:
    """Relax mysql_clear_password SSL check for local Cloud SQL Auth Proxy."""
    from mysql.connector.plugins.mysql_clear_password import (
        MySQLClearPasswordAuthPlugin,
    )

    if getattr(MySQLClearPasswordAuthPlugin, "_dash_proxy_patch", False):
        return

    def _requires_ssl(self) -> bool:  # noqa: ANN001
        return False

    MySQLClearPasswordAuthPlugin.requires_ssl = property(_requires_ssl)  # type: ignore[method-assign]
    MySQLClearPasswordAuthPlugin._dash_proxy_patch = True  # type: ignore[attr-defined]


def _db_config() -> dict:
    host = (os.environ.get("DB_HOST") or "").strip() or "127.0.0.1"
    return {
        "host": host,
        "user": os.environ.get("DB_USER"),
        "password": os.environ.get("DB_PASS") or "",
        "database": os.environ.get("DB_NAME_PROD", "PlayerDev"),
        "port": int(os.environ.get("DB_PORT", 3306)),
        "connect_timeout": 10,
        "use_pure": True,
        "client_flags": [ClientFlag.SSL],
        "ssl_ca": "",
        "ssl_disabled": False,
        "ssl_verify_cert": False,
        "ssl_verify_identity": False,
    }


def get_db_connection():
    """Create and return a database connection."""
    cfg = _db_config()
    host = (cfg.get("host") or "").lower()
    if host in ("127.0.0.1", "localhost", "::1"):
        _allow_clear_password_via_auth_proxy()
    try:
        return mysql.connector.connect(**cfg)
    except Exception as e:
        logger.error("Database connection failed: %s", e)
        raise


@contextmanager
def db_cursor(dictionary: bool = True) -> Iterator[Any]:
    conn = get_db_connection()
    try:
        cur = conn.cursor(dictionary=dictionary)
        try:
            yield cur
        finally:
            cur.close()
    finally:
        conn.close()


def blast_swing_columns(conn=None) -> set[str]:
    """Column names on blast_swing_metrics_PROD (cached per process)."""
    global _swing_cols_cache
    if _swing_cols_cache is not None:
        return _swing_cols_cache
    own = conn is None
    if own:
        conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SHOW COLUMNS FROM blast_swing_metrics_PROD")
        cols = {row[0] for row in cur.fetchall()}
        cur.close()
        _swing_cols_cache = cols
        return cols
    finally:
        if own:
            conn.close()
