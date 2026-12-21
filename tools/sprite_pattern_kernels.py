"""Select foreground pixels from a masked, two-color coverage field."""

from copy import deepcopy
from functools import lru_cache

import numpy as np

from sprite_surface_marks import BAYER_4


BAYER_2 = np.array([[0, 2], [3, 1]])
BAYER = {
    2: BAYER_2,
    4: BAYER_4,
    8: np.tile(BAYER_4 * 4, (2, 2)) + np.repeat(np.repeat(BAYER_2, 4, 0), 4, 1),
}

_PRESETS = (
    ("bayer2", "Bayer 2 × 2", {"mode": "dither", "matrix": 2, "phase": [0, 0]}),
    ("bayer4", "Bayer 4 × 4", {"mode": "dither", "matrix": 4, "phase": [0, 0]}),
    ("bayer8", "Bayer 8 × 8", {"mode": "dither", "matrix": 8, "phase": [0, 0]}),
    ("hatch-negative", "Hatch −45°", {"mode": "hatch", "angle_degrees": -45, "spacing": 5, "phase": [0, 0]}),
    ("hatch-positive", "Hatch +45°", {"mode": "hatch", "angle_degrees": 45, "spacing": 5, "phase": [0, 0]}),
    ("hatch-horizontal", "Hatch horizontal", {"mode": "hatch", "angle_degrees": 0, "spacing": 5, "phase": [0, 0]}),
    ("hatch-vertical", "Hatch vertical", {"mode": "hatch", "angle_degrees": 90, "spacing": 5, "phase": [0, 0]}),
    ("crosshatch", "Crosshatch", {"mode": "crosshatch", "spacing": 7, "phase": [0, 0]}),
    ("dots", "Clustered dots", {"mode": "dots", "size": 8, "phase": [0, 0]}),
    ("stipple", "Seeded stipple", {"mode": "stipple", "seed": 0, "phase": [0, 0]}),
    ("floyd-steinberg", "Floyd–Steinberg", {"mode": "diffusion", "method": "floyd-steinberg", "serpentine": True}),
    ("custom", "Custom tile", {"mode": "custom", "thresholds": [[0, 0.5, 1], [1, 0, 0.5], [0.5, 1, 0]], "phase": [0, 0]}),
)

_FIELDS = {
    "dither": {"matrix"},
    "hatch": {"angle_degrees", "spacing"},
    "crosshatch": {"spacing"},
    "dots": {"size"},
    "stipple": {"seed"},
    "diffusion": {"method", "serpentine"},
    "custom": {"thresholds"},
}


def pattern_presets():
    return [{"id": key, "label": label, "pattern": deepcopy(pattern)} for key, label, pattern in _PRESETS]


def _valid_tile(tile):
    if not isinstance(tile, list) or not 1 <= len(tile) <= 16:
        return False
    if not isinstance(tile[0], list) or not 1 <= len(tile[0]) <= 16:
        return False
    return all(
        isinstance(row, list) and len(row) == len(tile[0])
        and all(type(value) in (int, float) and 0 <= value <= 1 for value in row)
        for row in tile
    )


def validate_pattern(pattern, *, phase_limit=None):
    """Return a pattern error, or None. Pixel Studio requires bounded phase."""
    if not isinstance(pattern, dict):
        return "must be an object"
    mode = pattern.get("mode")
    if not isinstance(mode, str) or mode not in _FIELDS:
        return "must use dither, hatch, crosshatch, dots, stipple, diffusion, or custom mode"
    fields = {"mode"} | _FIELDS[mode]
    if mode != "diffusion":
        if phase_limit is None:
            phase = pattern.get("phase", (0, 0))
            if not isinstance(phase, (list, tuple)) or len(phase) != 2 or not all(type(v) is int for v in phase):
                return "phase must be an integer XY pair"
        else:
            phase = pattern.get("phase")
            if not isinstance(phase, list) or len(phase) != 2 or not all(
                type(v) is int and -phase_limit <= v <= phase_limit for v in phase
            ):
                return f"phase must be an XY pair of integers from {-phase_limit} to {phase_limit}"
        if "phase" in pattern:
            fields.add("phase")
    if pattern.keys() != fields:
        return f"{mode} needs only {', '.join(sorted(fields - {'mode'}))}"
    if mode == "dither" and (type(pattern["matrix"]) is not int or pattern["matrix"] not in BAYER):
        return "dither needs a Bayer 2, 4, or 8 matrix"
    if mode in ("hatch", "crosshatch"):
        angle = pattern.get("angle_degrees")
        if mode == "hatch" and (type(angle) is not int or angle not in (-45, 0, 45, 90)):
            return "hatch angle must be -45, 0, 45, or 90 degrees"
        spacing = pattern["spacing"]
        legacy_spacing = phase_limit is None and mode == "hatch" and angle in (-45, 45)
        if type(spacing) is not int or spacing < 2 or (spacing > 64 and not legacy_spacing):
            return "spacing must be an integer from 2 to 64 pixels"
    if mode == "dots" and (type(pattern["size"]) is not int or pattern["size"] not in (4, 8, 16)):
        return "clustered dots need a cell size of 4, 8, or 16 pixels"
    if mode == "stipple" and (type(pattern["seed"]) is not int or not 0 <= pattern["seed"] <= 2147483647):
        return "stipple seed must be an integer from 0 to 2147483647"
    if mode == "diffusion" and (pattern["method"] != "floyd-steinberg" or type(pattern["serpentine"]) is not bool):
        return "diffusion needs the floyd-steinberg method and a serpentine boolean"
    if mode == "custom" and not _valid_tile(pattern["thresholds"]):
        return "custom thresholds must form a rectangle from 1 × 1 to 16 × 16 with numbers from 0 to 1"
    return None


@lru_cache(maxsize=63)
def _crosshatch_tile(spacing):
    y, x = np.ogrid[:spacing, :spacing]
    rank = np.minimum((y - x) % spacing, (y + x) % spacing)
    counts = np.bincount(rank.ravel())
    # All equally ranked pixels turn on at the midpoint of their combined coverage step.
    midpoints = (counts.cumsum() - counts * 0.5) / (spacing * spacing)
    return midpoints[rank]


@lru_cache(maxsize=3)
def _dots_tile(size):
    y, x = np.ogrid[:size, :size]
    distance = (2 * y - size + 1) ** 2 + (2 * x - size + 1) ** 2
    order = np.argsort(distance, axis=None, kind="stable")
    thresholds = np.empty(size * size)
    thresholds[order] = (np.arange(size * size) + 0.5) / (size * size)
    return thresholds.reshape(size, size)


def _stipple_thresholds(x, y, phase_x, phase_y, seed):
    # Unsigned arithmetic wraps to 32 bits. Independent coordinate factors feed a bit mixer.
    shifted_x = x.astype(np.uint32) - np.uint32(phase_x % (1 << 32))
    shifted_y = y.astype(np.uint32) - np.uint32(phase_y % (1 << 32))
    mixed = (shifted_x * 0x9E3779B1) ^ (shifted_y * 0x85EBCA77) ^ np.uint32(seed)
    mixed = (mixed ^ (mixed >> 16)) * 0x7FEB352D
    mixed = (mixed ^ (mixed >> 15)) * 0x846CA68B
    mixed ^= mixed >> 16
    return (mixed.astype(float) + 0.5) / (1 << 32)


def _thresholds(pattern, shape):
    y, x = np.ogrid[:shape[0], :shape[1]]
    mode = pattern["mode"]
    phase_x, phase_y = pattern.get("phase", (0, 0))
    if mode == "hatch":
        angle = pattern["angle_degrees"]
        spacing = pattern["spacing"]
        if angle == 90:
            stripes, phase = x, phase_x
        else:
            slope = angle // 45
            stripes, phase = y - slope * x, phase_y - slope * phase_x
        if spacing > np.iinfo(stripes.dtype).max // 2:
            stripes = stripes.astype(object)
        rank = (stripes - phase % spacing) % spacing
        return (rank / spacing).astype(float) + 0.5 * (1 / spacing)
    if mode == "stipple":
        return _stipple_thresholds(x, y, phase_x, phase_y, pattern["seed"])
    if mode == "dither":
        size = pattern["matrix"]
        tile = (BAYER[size] + 0.5) / (size * size)
    elif mode == "crosshatch":
        tile = _crosshatch_tile(pattern["spacing"])
    elif mode == "dots":
        tile = _dots_tile(pattern["size"])
    else:
        tile = np.asarray(pattern["thresholds"])
    height, width = tile.shape
    return tile[(y - phase_y % height) % height, (x - phase_x % width) % width]


def _diffuse(density, active, serpentine):
    height, width = density.shape
    selected = active & (density >= 1)
    eligible = active & (density > 0) & (density < 1)
    work = density.astype(float, copy=True)
    for y, row in enumerate(eligible):
        direction = -1 if serpentine and y % 2 else 1
        columns = np.flatnonzero(row).tolist()
        for x in columns[::direction]:
            on = work[y, x] >= 0.5
            selected[y, x] = on
            error = (work[y, x] - int(on)) / 16
            ahead = x + direction
            if 0 <= ahead < width and row[ahead]:
                work[y, ahead] += error * 7
            below = y + 1
            if below == height:
                continue
            for column, weight in ((x - direction, 3), (x, 5), (ahead, 1)):
                if 0 <= column < width and eligible[below, column]:
                    work[below, column] += error * weight
    return selected


def select_pixels(density, active, pattern):
    """Return a boolean foreground canvas for validated coverage, mask, and pattern."""
    if pattern["mode"] == "diffusion":
        return _diffuse(density, active, pattern["serpentine"])
    return active & (density > 0) & ((density >= 1) | (density > _thresholds(pattern, density.shape)))
