"""Pure-Python math utilities for controller diagnostics and remapping."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, List, Sequence, Tuple


def clamp(value: float, low: float, high: float) -> float:
    """Clamp value into [low, high]. Handles NaN safely by returning low/0."""
    if math.isnan(value):
        return 0.0 if low <= 0.0 <= high else low
    if value < low:
        return low
    if value > high:
        return high
    return value


def apply_sensitivity_curve(magnitude: float, curve: str = "linear", exponent: float = 1.0) -> float:
    """Map normalized stick magnitude [0, 1] through a response curve."""
    m = clamp(magnitude, 0.0, 1.0)
    curve_key = (curve or "linear").lower()

    if curve_key == "linear":
        return m
    if curve_key == "aggressive":
        # Faster ramp-up for quick flicks
        return math.pow(m, 0.65)
    if curve_key == "precision":
        # Finer control near center for micro-aim
        return math.pow(m, 1.8)
    if curve_key == "s-curve":
        # Smoothstep S-curve
        return m * m * (3.0 - 2.0 * m)
    if curve_key == "custom":
        safe_exp = clamp(float(exponent), 0.25, 4.0)
        return math.pow(m, safe_exp)
    raise ValueError(f"Unknown sensitivity curve: {curve!r}")


def apply_radial_deadzone(
    x: float,
    y: float,
    inner: float = 0.08,
    outer: float = 0.98,
    curve: str = "linear",
    exponent: float = 1.0,
) -> Tuple[float, float]:
    """Apply scaled radial deadzone and sensitivity curve to a 2D stick vector."""
    cx = clamp(x, -1.0, 1.0)
    cy = clamp(y, -1.0, 1.0)
    inner = clamp(inner, 0.0, 0.95)
    outer = clamp(outer, inner + 0.01, 1.0)

    mag = math.hypot(cx, cy)
    if mag <= inner or mag == 0.0:
        return (0.0, 0.0)

    nx = cx / mag
    ny = cy / mag
    scaled = clamp((mag - inner) / (outer - inner), 0.0, 1.0)
    curved = apply_sensitivity_curve(scaled, curve=curve, exponent=exponent)
    return (round(nx * curved, 6), round(ny * curved, 6))


def apply_axial_deadzone(
    x: float,
    y: float,
    inner: float = 0.08,
    outer: float = 0.98,
) -> Tuple[float, float]:
    """Apply independent per-axis deadzone scaling."""
    inner = clamp(inner, 0.0, 0.95)
    outer = clamp(outer, inner + 0.01, 1.0)

    def _scale(val: float) -> float:
        v = clamp(val, -1.0, 1.0)
        a = abs(v)
        if a <= inner:
            return 0.0
        scaled = clamp((a - inner) / (outer - inner), 0.0, 1.0)
        return math.copysign(round(scaled, 6), v)

    return (_scale(x), _scale(y))


@dataclass(frozen=True)
class CircularityResult:
    """Summary of a stick circularity sweep test."""

    samples: int
    coverage_sectors: int
    total_sectors: int
    avg_error_percent: float
    max_error_percent: float
    sector_max_radii: List[float]


def compute_circularity(
    points: Sequence[Tuple[float, float]],
    sectors: int = 72,
    min_radius: float = 0.55,
) -> CircularityResult:
    """Calculate average circularity error percentage across angular sectors.

    Matches the standard Gamepadla-style metric: for each angular bin around the
    unit circle, track the maximum radius reached (only considering outer sweep
    samples >= min_radius). Average |r - 1.0| * 100 across populated sectors.
    """
    if sectors < 8:
        raise ValueError("sectors must be at least 8")

    bins: List[float] = [0.0] * sectors
    for raw_x, raw_y in points:
        x = clamp(float(raw_x), -1.5, 1.5)
        y = clamp(float(raw_y), -1.5, 1.5)
        r = math.hypot(x, y)
        if r < min_radius:
            continue
        angle = math.atan2(y, x)
        if angle < 0.0:
            angle += 2.0 * math.pi
        idx = int((angle / (2.0 * math.pi)) * sectors) % sectors
        if r > bins[idx]:
            bins[idx] = r

    populated = [r for r in bins if r > 0.0]
    if not populated:
        return CircularityResult(
            samples=len(points),
            coverage_sectors=0,
            total_sectors=sectors,
            avg_error_percent=0.0,
            max_error_percent=0.0,
            sector_max_radii=bins,
        )

    errors = [abs(r - 1.0) * 100.0 for r in populated]
    return CircularityResult(
        samples=len(points),
        coverage_sectors=len(populated),
        total_sectors=sectors,
        avg_error_percent=round(sum(errors) / len(errors), 2),
        max_error_percent=round(max(errors), 2),
        sector_max_radii=[round(r, 4) for r in bins],
    )


@dataclass(frozen=True)
class DriftStats:
    """Rest-position drift and jitter metrics for one analog stick."""

    samples: int
    center_x: float
    center_y: float
    offset_magnitude: float
    max_magnitude: float
    jitter_std: float
    severity: str


def compute_drift_stats(points: Sequence[Tuple[float, float]]) -> DriftStats:
    """Analyze resting stick samples to classify stick drift severity."""
    if not points:
        return DriftStats(0, 0.0, 0.0, 0.0, 0.0, 0.0, "none")

    xs = [clamp(float(p[0]), -1.0, 1.0) for p in points]
    ys = [clamp(float(p[1]), -1.0, 1.0) for p in points]
    n = len(points)
    cx = sum(xs) / n
    cy = sum(ys) / n
    offset = math.hypot(cx, cy)
    mags = [math.hypot(x, y) for x, y in zip(xs, ys)]
    max_mag = max(mags)

    if n > 1:
        var = sum((math.hypot(x - cx, y - cy)) ** 2 for x, y in zip(xs, ys)) / (n - 1)
        jitter = math.sqrt(var)
    else:
        jitter = 0.0

    # Plain-English severity thresholds based on resting offset magnitude
    if offset < 0.03 and max_mag < 0.05:
        severity = "none"
    elif offset < 0.07 and max_mag < 0.10:
        severity = "minor"
    elif offset < 0.15:
        severity = "moderate"
    else:
        severity = "severe"

    return DriftStats(
        samples=n,
        center_x=round(cx, 5),
        center_y=round(cy, 5),
        offset_magnitude=round(offset, 5),
        max_magnitude=round(max_mag, 5),
        jitter_std=round(jitter, 5),
        severity=severity,
    )


@dataclass(frozen=True)
class PollingStats:
    """Polling rate and frame-interval jitter statistics."""

    sample_count: int
    avg_interval_ms: float
    min_interval_ms: float
    max_interval_ms: float
    jitter_ms: float
    avg_hz: float
    peak_hz: float


def compute_polling_stats(intervals_ms: Iterable[float]) -> PollingStats:
    """Compute polling frequency (Hz) and jitter from inter-packet deltas (ms)."""
    valid = [float(d) for d in intervals_ms if not math.isnan(float(d)) and float(d) > 0.0]
    if not valid:
        return PollingStats(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    avg_ms = sum(valid) / len(valid)
    min_ms = min(valid)
    max_ms = max(valid)
    if len(valid) > 1:
        mean_abs_dev = sum(abs(d - avg_ms) for d in valid) / len(valid)
    else:
        mean_abs_dev = 0.0

    avg_hz = 1000.0 / avg_ms if avg_ms > 0 else 0.0
    peak_hz = 1000.0 / min_ms if min_ms > 0 else 0.0
    return PollingStats(
        sample_count=len(valid),
        avg_interval_ms=round(avg_ms, 3),
        min_interval_ms=round(min_ms, 3),
        max_interval_ms=round(max_ms, 3),
        jitter_ms=round(mean_abs_dev, 3),
        avg_hz=round(avg_hz, 1),
        peak_hz=round(peak_hz, 1),
    )


def detect_button_bounce(press_timestamps_ms: Sequence[float], threshold_ms: float = 15.0) -> List[float]:
    """Return inter-press deltas (ms) that are faster than threshold_ms (chatter)."""
    if len(press_timestamps_ms) < 2:
        return []
    ordered = sorted(float(t) for t in press_timestamps_ms)
    bounces: List[float] = []
    for prev, curr in zip(ordered, ordered[1:]):
        delta = curr - prev
        if 0.0 <= delta < threshold_ms:
            bounces.append(round(delta, 2))
    return bounces
