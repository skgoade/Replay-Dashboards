"""Replay Dual Dashboards — Flask API + coach/board static UIs."""
from __future__ import annotations

import logging
import os
import secrets
from datetime import timedelta
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    jsonify,
    redirect,
    request,
    send_from_directory,
    session,
)
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

from services import blast, flags, heat, hittrax, leaderboard, players, vald
from services.players import default_range, parse_date

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

_HERE = Path(__file__).resolve().parent
# Local: backend/main.py → repo root; Docker: /app/main.py with frontend/ beside it.
_ROOT = _HERE.parent if (_HERE.parent / "frontend").is_dir() else _HERE
COACH_DIR = _ROOT / "frontend" / "coach"
BOARD_DIR = _ROOT / "frontend" / "board"
ASSETS_DIR = _ROOT / "assets"

app = Flask(__name__, static_folder=None)
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.permanent_session_lifetime = timedelta(days=7)
CORS(app, supports_credentials=True)


def _coach_password() -> str:
    return (os.environ.get("COACH_DASHBOARD_PASSWORD") or "").strip()


def coach_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        pwd = _coach_password()
        # If no password configured, allow access (local/dev).
        if not pwd:
            return fn(*args, **kwargs)
        if session.get("coach_auth"):
            return fn(*args, **kwargs)
        return jsonify({"error": "unauthorized"}), 401

    return wrapper


# ---------------------------------------------------------------------------
# Static UIs + health
# ---------------------------------------------------------------------------


@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": "replay-dashboards"})


@app.get("/")
def root():
    return redirect("/board/")


@app.get("/coach/")
@app.get("/coach/<path:path>")
def coach_static(path: str = "index.html"):
    if path in ("", "/"):
        path = "index.html"
    return send_from_directory(COACH_DIR, path)


@app.get("/board/")
@app.get("/board/<path:path>")
def board_static(path: str = "index.html"):
    if path in ("", "/"):
        path = "index.html"
    return send_from_directory(BOARD_DIR, path)


@app.get("/assets/<path:path>")
def assets(path: str):
    return send_from_directory(ASSETS_DIR, path)


# ---------------------------------------------------------------------------
# Coach auth
# ---------------------------------------------------------------------------


@app.post("/api/coach/login")
def coach_login():
    body = request.get_json(silent=True) or {}
    password = (body.get("password") or "").strip()
    expected = _coach_password()
    if not expected:
        session["coach_auth"] = True
        session.permanent = True
        return jsonify({"ok": True, "auth": "disabled"})
    if secrets.compare_digest(password, expected):
        session["coach_auth"] = True
        session.permanent = True
        return jsonify({"ok": True})
    return jsonify({"error": "invalid password"}), 401


@app.post("/api/coach/logout")
def coach_logout():
    session.pop("coach_auth", None)
    return jsonify({"ok": True})


@app.get("/api/coach/me")
def coach_me():
    pwd = _coach_password()
    if not pwd:
        return jsonify({"authenticated": True, "auth_required": False})
    return jsonify(
        {
            "authenticated": bool(session.get("coach_auth")),
            "auth_required": True,
        }
    )


# ---------------------------------------------------------------------------
# Coach APIs
# ---------------------------------------------------------------------------


@app.get("/api/coach/classes")
@coach_required
def coach_classes():
    return jsonify({"classes": players.list_classes()})


@app.get("/api/coach/players")
@coach_required
def coach_players():
    start_default, end_default = default_range(90)
    start = parse_date(request.args.get("from"), start_default)
    end = parse_date(request.args.get("to"), end_default)
    rows = players.list_players(
        q=request.args.get("q"),
        player_class=request.args.get("class"),
        start=start,
        end=end,
    )
    return jsonify(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "players": rows,
        }
    )


@app.get("/api/coach/players/<path:player_key>/trends")
@coach_required
def coach_player_trends(player_key: str):
    start_default, end_default = default_range(90)
    start = parse_date(request.args.get("from"), start_default)
    end = parse_date(request.args.get("to"), end_default)
    info = players.resolve_player(player_key)
    name = info["player_name"]
    pid = info.get("player_id")

    blast_series = blast.daily_trends(pid, name, start, end)
    hittrax_series = hittrax.daily_exit_velo(name, start, end)
    vald_series = vald.trends_for_player(name, start, end)
    assessments = heat.assessments_for_player(name, start, end)

    return jsonify(
        {
            "player": info,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "blast": blast_series,
            "hittrax": hittrax_series,
            "vald": vald_series,
            "assessments": assessments,
            "vald_last_trial": vald.last_trial_date(name),
        }
    )


@app.get("/api/coach/players/<path:player_key>/compare")
@coach_required
def coach_player_compare(player_key: str):
    start_default, end_default = default_range(30)
    start = parse_date(request.args.get("from"), start_default)
    end = parse_date(request.args.get("to"), end_default)
    info = players.resolve_player(player_key)
    name = info["player_name"]
    table = blast.period_delta_table(start, end)
    row = next((r for r in table if r["player_name"] == name), None)
    ev = hittrax.period_exit_velo_delta(start, end).get(name)
    return jsonify(
        {
            "player": info,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "blast": row,
            "hittrax": ev,
        }
    )


@app.get("/api/coach/table")
@coach_required
def coach_table():
    start_default, end_default = default_range(30)
    start = parse_date(request.args.get("from"), start_default)
    end = parse_date(request.args.get("to"), end_default)
    sort = request.args.get("sort", "player_name")
    desc = request.args.get("dir", "asc").lower() == "desc"
    q = request.args.get("q")
    player_class = request.args.get("class")

    rows = blast.period_delta_table(start, end, q=q)
    ev = hittrax.period_exit_velo_delta(start, end)
    class_map = {p["player_name"]: p.get("class") for p in players.list_players(start=start, end=end)}
    heat_map = heat.last_assessment_map()

    for r in rows:
        name = r["player_name"]
        r["class"] = class_map.get(name)
        e = ev.get(name) or {}
        r["exit_velo_mph"] = e.get("exit_velo_mph")
        r["prior_exit_velo_mph"] = e.get("prior_exit_velo_mph")
        r["delta_exit_velo_mph"] = e.get("delta_exit_velo_mph")
        last_a = heat_map.get(name)
        r["last_assessment"] = last_a.isoformat() if last_a else None

    if player_class:
        rows = [
            r
            for r in rows
            if r.get("class")
            and player_class.lower() in str(r["class"]).lower()
        ]

    reverse = desc
    def sort_key(r):
        v = r.get(sort)
        if v is None:
            return (1, "")
        if isinstance(v, (int, float)):
            return (0, v)
        return (0, str(v).lower())

    rows.sort(key=sort_key, reverse=reverse)
    return jsonify(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "sort": sort,
            "dir": "desc" if desc else "asc",
            "rows": rows,
        }
    )


@app.get("/api/coach/flags")
@coach_required
def coach_flags():
    return jsonify({"flags": flags.compute_flags()})


# ---------------------------------------------------------------------------
# Public board APIs
# ---------------------------------------------------------------------------


@app.get("/api/board/leaderboard")
def board_leaderboard():
    metric = request.args.get("metric", "bat_speed_mph")
    window = request.args.get("window", "30d")
    limit = min(int(request.args.get("limit", 25)), 50)
    return jsonify(leaderboard.leaderboard(metric, window, limit))


@app.get("/api/board/spotlight")
def board_spotlight():
    window = request.args.get("window", "30d")
    return jsonify(leaderboard.spotlight(window))


@app.errorhandler(Exception)
def handle_unexpected(err):
    if isinstance(err, HTTPException):
        return err
    logger.exception("Unhandled error: %s", err)
    msg = str(err)
    status = 503 if "Can't connect" in msg or "InterfaceError" in type(err).__name__ else 500
    return jsonify({"error": msg}), status


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=True)
