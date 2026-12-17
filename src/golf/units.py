"""Display-unit conversion for the generated dashboard.

Analytics always run in the pipeline's internal imperial units (yards, mph,
°F, inHg) because every threshold in ``analytics.py`` is calibrated in those
units.  When the site is built with ``--units metric`` the finished analysis
is converted to SI for display: metres, m/s for ball speed, °C and kPa.
Club speed is deliberately left in mph.
"""

from __future__ import annotations

import re
from typing import Any

YARDS_TO_METRES = 0.9144
MPH_TO_MS = 0.44704
INHG_TO_KPA = 3.38639

UNIT_SYSTEMS = ("imperial", "metric")

# Keys whose numeric values (or lists of numbers) are distances in yards.
_DISTANCE_KEYS = {
    "apex",
    "apex_height_avg",
    "apex_height_stddev",
    "auto_target_carry_distance_avg",
    "auto_target_total_distance_avg",
    "avg_carry_deviation_distance",
    "avg_carry_distance",
    "avg_offline",
    "avg_offline_distance",
    "avg_total_deviation_distance",
    "avg_total_distance",
    "carry",
    "carry_delta",
    "carry_stddev",
    "carry_target_error_avg",
    "carry_target_error_stddev",
    "carry_target_slope",
    "latest_avg_carry",
    "latest_avg_offline",
    "miss_direction",
    "offline_delta",
    "offline_stddev",
    "total",
    "total_target_error_avg",
    "total_target_error_stddev",
    "total_target_slope",
}

# Ball speed goes to m/s.  Club speed is intentionally not listed: it stays in mph.
_BALL_SPEED_KEYS = {"avg_ball_speed"}

# Subtrees whose numbers are counts or other non-distance values, even when
# their keys look like distance fields (e.g. missing_by_field.carry_distance).
_SKIP_KEYS = {"missing_by_field", "suspicious_checks", "path_cloud"}

_YARDS_IN_TEXT = re.compile(r"(\d+(?:\.(\d+))?) ?(?:yds|yards|yd)\b")


def _scale(value: Any, factor: float) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return round(value * factor, 1)
    if isinstance(value, list):
        return [_scale(item, factor) for item in value]
    return value


def _yards_text_to_metres(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        decimals = len(match.group(2)) if match.group(2) else 0
        metres = float(match.group(1)) * YARDS_TO_METRES
        return f"{metres:.{decimals}f} m"

    return _YARDS_IN_TEXT.sub(replace, text)


def _convert(node: Any, key: str | None = None) -> Any:
    if isinstance(node, dict):
        converted: dict[str, Any] = {}
        for child_key, value in node.items():
            if child_key in _SKIP_KEYS:
                converted[child_key] = value
            elif child_key == "dispersion" and isinstance(value, list):
                converted[child_key] = [
                    {k: _scale(v, YARDS_TO_METRES) if k in {"x", "y"} else v for k, v in point.items()}
                    if isinstance(point, dict)
                    else point
                    for point in value
                ]
            elif child_key == "carry" and isinstance(value, dict):
                # Forecast block: slope, last_actual, predictions, confidence_band.
                converted[child_key] = {k: _scale(v, YARDS_TO_METRES) for k, v in value.items()}
            elif child_key in _DISTANCE_KEYS and not isinstance(value, (dict, str)):
                converted[child_key] = _scale(value, YARDS_TO_METRES)
            elif child_key in _BALL_SPEED_KEYS:
                converted[child_key] = _scale(value, MPH_TO_MS)
            else:
                converted[child_key] = _convert(value, child_key)
        return converted
    if isinstance(node, list):
        return [_convert(item, key) for item in node]
    if isinstance(node, str):
        return _yards_text_to_metres(node)
    return node


def convert_analysis_to_metric(analysis: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of *analysis* with distances, ball speed and weather in SI."""
    converted = _convert(analysis)

    environment = converted.get("environment") or {}
    conditions = environment.get("conditions") or {}
    if isinstance(conditions.get("temperature_avg"), (int, float)):
        conditions["temperature_avg"] = round((conditions["temperature_avg"] - 32) * 5 / 9, 1)
    if isinstance(conditions.get("air_pressure_avg"), (int, float)):
        conditions["air_pressure_avg"] = round(conditions["air_pressure_avg"] * INHG_TO_KPA, 1)
    if isinstance(environment.get("carry_vs_temperature_slope"), (int, float)):
        # yds per °F → m per °C
        environment["carry_vs_temperature_slope"] = round(
            environment["carry_vs_temperature_slope"] * YARDS_TO_METRES * 1.8, 4
        )
    if isinstance(environment.get("carry_vs_air_density_slope"), (int, float)):
        environment["carry_vs_air_density_slope"] = round(
            environment["carry_vs_air_density_slope"] * YARDS_TO_METRES, 4
        )

    converted["units"] = {
        "system": "metric",
        "distance": "m",
        "ball_speed": "m/s",
        "club_speed": "mph",
        "temperature": "°C",
        "pressure": "kPa",
    }
    return converted


# Literal replacements applied to the rendered HTML/JS of each page.
# Gap thresholds 10/25 yds become 9/23 m (≈ 9.1/22.9 m).
_HTML_REPLACEMENTS = (
    ("if (gap < 10)", "if (gap < 9)"),
    ("else if (gap > 25)", "else if (gap > 23)"),
    ("10–25 yds", "9–23 m"),
    ("&lt;10 yds", "&lt;9 m"),
    ("&gt;25 yds", "&gt;23 m"),
    ("Yards from target", "Metres from target"),
    ("yds per 10°F", "m per 10°C"),
    ("yds per 0.1 g/L", "m per 0.1 g/L"),
    ("°F", "°C"),
    (" inHg", " kPa"),
    ("(yds)", "(m)"),
    ("yds/session", "m/session"),
    (" yds", " m"),
)


def localize_html(html: str, units: str) -> str:
    if units != "metric":
        return html
    for old, new in _HTML_REPLACEMENTS:
        html = html.replace(old, new)
    return html
