"""Unit families and unit inference for raw columns.

The contract states the canonical unit of every signal. Raw data often uses another unit of the
same family (g instead of m/s^2, ms instead of s, % instead of 0..1). The toolbox infers the raw
unit from the column name suffix or, failing that, from the value range, and never converts
silently: an inference that is not backed by the column name becomes an open question.
"""

from __future__ import annotations

# canonical unit -> {raw unit: factor to canonical}
FAMILIES: dict[str, dict[str, float]] = {
    "s": {"s": 1.0, "ms": 1e-3, "us": 1e-6},
    "m/s^2": {"m/s^2": 1.0, "g": 9.80665},
    "m/s": {"m/s": 1.0, "km/h": 1 / 3.6, "mph": 0.44704},
    "deg": {"deg": 1.0, "rad": 57.29577951308232},
    "-": {"-": 1.0, "%": 0.01},
    "m": {"m": 1.0, "mm": 1e-3, "cm": 1e-2},
}

# column name suffix -> raw unit (longest suffix wins)
SUFFIXES: dict[str, str] = {
    "_s": "s", "_ms": "ms", "_us": "us",
    "_mps2": "m/s^2", "_ms2": "m/s^2", "_g": "g",
    "_mps": "m/s", "_kph": "km/h", "_kmh": "km/h", "_mph": "mph",
    "_deg": "deg", "_rad": "rad",
    "_pct": "%", "_percent": "%",
    "_m": "m", "_mm": "mm", " (m)": "m", " (mm)": "mm", " (cm)": "cm",
}


def factor(canonical: str, raw: str) -> float:
    return FAMILIES[canonical][raw]


def unit_from_name(column: str, canonical: str) -> str | None:
    """Raw unit named by the column suffix, if it belongs to the canonical unit's family."""
    family = FAMILIES.get(canonical, {canonical: 1.0})
    for suffix in sorted(SUFFIXES, key=len, reverse=True):
        if column.lower().endswith(suffix) and SUFFIXES[suffix] in family:
            return SUFFIXES[suffix]
    return None


def infer_unit(column: str, canonical: str, vmin: float, vmax: float,
               plausible: list[float] | None) -> tuple[str, str, bool]:
    """(raw unit, reason, needs_confirmation) for one column of a signal with a canonical unit."""
    named = unit_from_name(column, canonical)
    if named:
        return named, f"column name suffix names the unit '{named}'", False
    if not plausible:
        return canonical, "no unit in the column name and no plausible range in the contract; canonical unit assumed", True

    def fits(f: float) -> bool:
        return plausible[0] <= vmin * f and vmax * f <= plausible[1]

    if fits(1.0):
        return canonical, f"values {vmin:.3g} to {vmax:.3g} lie in the plausible range {plausible}", False
    for raw, f in FAMILIES.get(canonical, {}).items():
        if raw != canonical and fits(f):
            return raw, (f"values {vmin:.3g} to {vmax:.3g} are outside the plausible range {plausible} in "
                         f"{canonical}, but fit in {raw}"), True
    return canonical, f"values {vmin:.3g} to {vmax:.3g} fit no known unit of the family; canonical unit assumed", True


def infer_time_unit(column: str, dt_median: float | None) -> tuple[str, str, bool]:
    named = unit_from_name(column, "s")
    if named:
        return named, f"column name suffix names the unit '{named}'", False
    if dt_median is not None and dt_median >= 1.0:
        return "ms", f"median step {dt_median:.3g} is too large for seconds at vehicle sample rates", True
    return "s", "no unit in the column name, step size consistent with seconds", False
