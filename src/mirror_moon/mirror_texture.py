"""Bounded Voronoi cells and CPU mirror texture matching the GL cut-corner mirror."""

import math

import cv2
import numpy as np

MIRROR_ASPECT = 0.68
MIRROR_OUTLINE = (
    (-0.68, -1.0),
    (0.68, -1.0),
    (1.0, -0.68),
    (1.0, 0.68),
    (0.68, 1.0),
    (-0.68, 1.0),
    (-1.0, 0.68),
    (-1.0, -0.68),
)


def _clip_half_plane(polygon, normal, offset):
    if len(polygon) == 0:
        return polygon
    out = []
    previous = polygon[-1]
    previous_inside = float(np.dot(previous, normal)) <= offset + 1e-9
    for current in polygon:
        current_inside = float(np.dot(current, normal)) <= offset + 1e-9
        if current_inside != previous_inside:
            delta = current - previous
            denom = float(np.dot(delta, normal))
            if abs(denom) > 1e-12:
                t = (offset - float(np.dot(previous, normal))) / denom
                out.append(previous + np.clip(t, 0.0, 1.0) * delta)
        if current_inside:
            out.append(current)
        previous, previous_inside = current, current_inside
    return np.asarray(out, dtype="f4") if out else np.zeros((0, 2), dtype="f4")


def mirror_cells(seed=7, count=48):
    """Partition the cut-corner mirror polygon into 48 deterministic Voronoi cells."""
    rng = np.random.default_rng(seed)
    angles = np.arange(count, dtype="f4") * (math.tau / ((1 + math.sqrt(5)) / 2))
    radii = np.sqrt((np.arange(count, dtype="f4") + 0.5) / count) * 0.86
    jitter = rng.normal(0.0, 0.045, (count, 2)).astype("f4")
    sites = np.stack((np.cos(angles) * radii, np.sin(angles) * radii), axis=1) + jitter
    sites = np.clip(sites, -0.88, 0.88)
    s = np.sum(np.abs(sites), axis=1)
    too_far = s > 1.50
    sites[too_far] *= (1.50 / s[too_far])[:, None]
    base = np.asarray(MIRROR_OUTLINE, dtype="f4")
    cells = []
    for i, site in enumerate(sites):
        poly = base
        for j, other in enumerate(sites):
            if i == j:
                continue
            normal = other - site
            offset = 0.5 * float(np.dot(other + site, normal))
            poly = _clip_half_plane(poly, normal, offset)
            if len(poly) < 3:
                break
        if len(poly) >= 3:
            cells.append(poly)
    return cells


def _smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def mirror_texture(rgb, center, radius, angle, folded, body_scale=120.0, timestamp=0.0):
    """Sample a frozen mirror patch with the same cut-corner/fold geometry as GL."""
    del angle, body_scale  # Frozen texture lives in mirror-local coordinates.
    r = float(max(4.0, radius))
    width = int(np.clip(round(r * 2.0), 8, 1024))
    height = int(np.clip(round(r * 2.0 * MIRROR_ASPECT), 8, 768))
    x, y = np.meshgrid(np.linspace(-1, 1, width, dtype="f4"), np.linspace(-1, 1, height, dtype="f4"))
    sdf = np.maximum(np.maximum(np.abs(x) - 1, np.abs(y) - 1), (np.abs(x) + np.abs(y) - 1.68) * 0.70710678)
    # Match the live shader so the moon and refracted room freeze into shards.
    t = timestamp % 4096
    phase = float(folded)
    rho = np.maximum(np.maximum(np.abs(x), np.abs(y)), (np.abs(x) + np.abs(y)) / 1.68)
    arc = np.arctan2(y, x)
    gate = 0.79 - 0.21 * phase + 0.045 * np.cos(8 * arc + 0.28 * math.sin(t * 0.45))
    pane = _smoothstep(gate - 0.012, gate + 0.012, rho)
    step2 = _smoothstep(0.887, 0.897, rho)
    sector = np.floor((arc + np.pi / 8) * 4 / np.pi) * np.pi / 4
    ax, ay = np.cos(sector), np.sin(sector)
    proj = 2 * (x * ax + y * ay)
    lens = 0.90 + 0.02 * (x * x + y * y)
    horizon = y - 0.36
    water = _smoothstep(0.0, 0.10, horizon) * (1.0 - pane)
    wave = np.sin(143 * horizon + 3 * np.sin(9 * x + t) + t * 1.75) * np.cos(31 * x - 3 * t + 47 * horizon)

    def warp(coord, axis, direction):
        prism = (coord - proj * axis) * (0.71 + 0.09 * phase) + axis * (0.37 + step2 * 0.44)
        return (direction * coord * lens * (1.0 - pane) + prism * pane) * 0.5 + 0.5

    u = warp(x, ax, -1)
    v = warp(y, ay, 1) + water * (0.009 + 0.0175 * horizon) * wave
    facet = np.exp(-np.abs(rho - gate) * 115) + 0.66 * np.exp(-np.abs(rho - 0.892) * 160)
    bevel = _smoothstep(-0.12, -0.008, sdf) * (1 - _smoothstep(-0.008, 0.012, sdf))
    norm = np.hypot(x + 1e-4, y + 1e-4)
    nx, ny = (x + 1e-4) / norm, (y + 1e-4) / norm
    channels = []
    for channel, factor in enumerate((0.45, 0.15, -0.35)):
        sx = center[0] + (u - 0.5 + nx * bevel * 0.014 * factor) * r * 2
        sy = center[1] + (v - 0.5 + ny * bevel * 0.014 * factor) * r * 2 * MIRROR_ASPECT
        sx = (1 - np.abs(np.remainder(sx / rgb.shape[1], 2) - 1)) * rgb.shape[1]
        sy = (1 - np.abs(np.remainder(sy / rgb.shape[0], 2) - 1)) * rgb.shape[0]
        # GL normalized LINEAR coordinates address texel centers at n + 0.5.
        sx = np.clip(sx, rgb.shape[1] * 0.002, rgb.shape[1] * 0.998) - 0.5
        sy = np.clip(sy, rgb.shape[0] * 0.002, rgb.shape[0] * 0.998) - 0.5
        sample = cv2.remap(
            rgb[:, :, channel],
            sx.astype("f4"),
            sy.astype("f4"),
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE,
        )
        channels.append(sample.astype("f4") / 255.0)
    reflected = np.stack(channels, axis=-1)
    shade = 0.13 + 0.12 * phase + 0.17 * rho + 0.18 * pane
    mx, my = (x + 0.40 - 0.40 * phase) / 0.68, y + 0.24 - 0.17 * phase
    mr = 0.166 + phase * 0.13
    outer = np.hypot(mx, my) - mr
    cut = np.hypot(mx - 0.42 * mr, my + 0.23 * mr) - mr * 0.91
    crescent = (1 - _smoothstep(-0.007, 0.007, outer)) * _smoothstep(-0.006, 0.006, cut)
    lunar = (
        0.72
        + 0.26 * np.exp(-np.abs(outer) * 36)
        + 0.09 * np.sin(54 * mx + np.sin(68 * my)) * np.cos(41 * my + np.sin(75 * mx))
    )
    aura = np.exp(-np.abs(outer) * 10)
    path = np.exp(-np.abs(mx + wave * 0.052) * 5.5) * water * np.maximum(0, 0.76 - horizon)
    gleam = np.maximum(crescent, _smoothstep(0.24, 0.78, wave) * path)
    horizon_light = np.exp(-np.abs(horizon) * 5.5)
    tint = pane * (1 + np.cos(arc * 8 + t * 0.58))
    for i, (base, sky, blue, prism, edge, halo, gold) in enumerate(
        (
            (0.82, 0.025, 0.05, 0.035, 0.55, 0.48, 1.0),
            (0.94, 0.064, 0.18, 0.115, 0.89, 0.76, 0.93),
            (1.0, 0.16, 0.22, 0.154, 1.0, 1.0, 0.72),
        )
    ):
        a = reflected[:, :, i] * base * (1 - shade) + (sky + blue * horizon_light) * shade
        a += prism * tint + edge * (0.16 * bevel + facet * 0.59) + halo * (aura * 0.28 + path * 0.32)
        reflected[:, :, i] = a * (1 - gleam) + gold * gleam * (1 + (lunar - 1) * crescent)
    result = (np.clip(reflected, 0, 1) * 255).astype("uint8")
    result.flags.writeable = False
    return result
