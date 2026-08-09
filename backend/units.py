"""SI → display conversion for Blast swing metrics (Connect parity)."""
from __future__ import annotations

from db import blast_swing_columns

MPS_TO_MPH = 2.23693629
RAD_TO_DEG = 180.0 / 3.141592653589793
G = 9.80665


def metric_select_sql(conn=None) -> str:
    """
    SELECT list for blast_swing_metrics_PROD with magnitude-aware SI→display.

    Mirrors Blast-Monthly-Reports generate_reports_with_logo._metric_select_sql.
    """
    cols = blast_swing_columns(conn)

    def col_or_null(name: str) -> str:
        return f"`{name}`" if name in cols else "NULL"

    def source(native: str, legacy: str) -> str:
        if native in cols and legacy in cols:
            return f"COALESCE(`{native}`, `{legacy}`)"
        if native in cols:
            return f"`{native}`"
        if legacy in cols:
            return f"`{legacy}`"
        return "NULL"

    bat_src = source("metric_bat_speed", "metric_swing_speed")
    attack_src = source("metric_attack_angle", "metric_bat_path_angle")
    hand_src = col_or_null("metric_peak_hand_speed")
    ttc = col_or_null("metric_time_to_contact")
    rot_src = col_or_null("metric_rotational_acceleration")
    plane_src = col_or_null("metric_planar_efficiency")
    conn_src = source("metric_body_equipment_connection", "metric_connection")
    early_src = source(
        "metric_body_equipment_early_connection", "metric_early_connection"
    )
    vba_src = col_or_null("metric_vertical_bat_angle")

    bat = (
        f"CASE WHEN {bat_src} IS NULL THEN NULL "
        f"WHEN {bat_src} > 40 THEN {bat_src} "
        f"ELSE {bat_src} * {MPS_TO_MPH} END"
        if bat_src != "NULL"
        else "NULL"
    )
    if hand_src != "NULL" and bat_src != "NULL":
        hand = (
            f"CASE WHEN {hand_src} IS NULL THEN NULL "
            f"WHEN {bat_src} > 40 THEN {hand_src} "
            f"ELSE {hand_src} * {MPS_TO_MPH} END"
        )
    elif hand_src != "NULL":
        hand = (
            f"CASE WHEN {hand_src} IS NULL THEN NULL "
            f"WHEN {hand_src} > 40 THEN {hand_src} "
            f"ELSE {hand_src} * {MPS_TO_MPH} END"
        )
    else:
        hand = "NULL"

    def as_degrees(expr: str) -> str:
        if expr == "NULL":
            return "NULL"
        return (
            f"CASE WHEN {expr} IS NULL THEN NULL "
            f"WHEN ABS({expr}) > 3.5 THEN {expr} "
            f"ELSE {expr} * 180 / PI() END"
        )

    attack = as_degrees(attack_src)
    conn_col = as_degrees(conn_src)
    early = as_degrees(early_src)
    vba = as_degrees(vba_src)

    if rot_src != "NULL":
        rot = (
            f"CASE WHEN {rot_src} IS NULL THEN NULL "
            f"WHEN {rot_src} > 40 THEN {rot_src} / {G} "
            f"ELSE {rot_src} END"
        )
    else:
        rot = "NULL"

    if plane_src != "NULL":
        plane = (
            f"CASE WHEN {plane_src} IS NULL THEN NULL "
            f"WHEN {plane_src} <= 1 THEN {plane_src} * 100 "
            f"ELSE {plane_src} END"
        )
    else:
        plane = "NULL"

    return f"""
        created_date AS swing_date,
        {bat} AS bat_speed_mph,
        {attack} AS attack_angle_deg,
        {hand} AS peak_hand_speed_mph,
        {ttc} AS time_to_contact_s,
        {rot} AS rotational_acceleration_g,
        {plane} AS on_plane_efficiency_pct,
        {conn_col} AS connection_at_impact_deg,
        {early} AS early_connection_deg,
        {vba} AS vertical_bat_angle_deg
    """


BLAST_METRIC_KEYS = (
    "bat_speed_mph",
    "attack_angle_deg",
    "peak_hand_speed_mph",
    "time_to_contact_s",
    "rotational_acceleration_g",
    "on_plane_efficiency_pct",
    "connection_at_impact_deg",
    "early_connection_deg",
)
