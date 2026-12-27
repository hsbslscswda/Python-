"""A same-frame hand matte in camera coordinates, independent of gesture ownership."""

import math

import cv2
import numpy as np


def hand_matte(rgb, hands, *, soften_cuffs=False):
    """Keep separate finger silhouettes. No history or predicted wrists on a missing frame."""
    h, w = rgb.shape[:2]
    scale = min(1.0, 576 / max(w, h))
    height, width = round(h * scale), round(w * scale)
    if not hands or min(height, width) < 4:
        return None
    matte = np.zeros((height, width), np.uint8)
    cuffs = []
    for points in hands:
        if len(points) != 21:
            continue
        xy = np.asarray(points, dtype=np.float32)
        if not np.isfinite(xy).all() or np.any(np.abs(xy) > (2 * w, 2 * h)):
            continue
        xy *= (width / w, height / h)
        span = max(math.dist(xy[5], xy[17]), 0.80 * math.dist(xy[0], xy[9]))
        if span < 4 or span > max(width, height) * 0.60:
            continue
        points_px = np.rint(xy).astype(np.int32)
        axis = xy[9] - xy[0]
        axis /= max(1.0, math.hypot(*axis))
        if soften_cuffs:
            cuffs.append((xy[0], axis, span))
        across = np.array([-axis[1], axis[0]]) * span * 0.25
        cuff = xy[0] - axis * span * 0.19
        palm = np.vstack((xy[[0, 1, 2, 5, 9, 13, 17]], cuff - across, cuff + across))
        hull = cv2.convexHull(np.rint(palm).astype(np.int32))
        cv2.fillConvexPoly(matte, hull, 255)
        cv2.polylines(matte, [hull], True, 255, max(1, round(span * 0.26)))
        for index, base in enumerate((1, 5, 9, 13, 17)):
            girth = span * (1.13, 1.0, 1.0, 0.94, 0.81)[index]
            for joint, taper in enumerate((0.32, 0.275, 0.245)):
                a, b = points_px[base + joint : base + joint + 2]
                cv2.line(matte, tuple(a), tuple(b), 255, max(1, round(girth * taper)), cv2.LINE_AA)
    # Continue the palm into a narrowing, feathered wrist, not a hard
    # straight cut at landmark zero. Bound the work to each local cuff.
    for origin, axis, span in cuffs:
        if math.hypot(*axis) < 0.95:
            continue
        ox, oy = origin
        x0, y0 = max(0, int(ox - span * 1.6)), max(0, int(oy - span * 1.6))
        x1, y1 = min(width, int(ox + span * 1.6)), min(height, int(oy + span * 1.6))
        if x1 <= x0 or y1 <= y0:
            continue
        dx = (np.arange(x0, x1, dtype=np.float32)[None, :] - ox) / span
        dy = (np.arange(y0, y1, dtype=np.float32)[:, None] - oy) / span
        length = -dx * axis[0] - dy * axis[1]
        lateral = np.abs(dx * axis[1] - dy * axis[0])
        opacity = np.clip((1.40 - length) * 0.94, 0, 1) * np.clip((0.50 - lateral) * 6, 0, 1)
        opacity[length < 0] = 0
        roi = matte[y0:y1, x0:x1]
        np.maximum(roi, (255 * opacity).astype(np.uint8), out=roi)
    x, y, bw, bh = cv2.boundingRect(matte)
    if not bw:
        return None
    # Align the uncertain boundary with camera edges, without assuming a skin colour.
    region = np.s_[max(0, y - 8) : y + bh + 8, max(0, x - 8) : x + bw + 8]
    soft = cv2.GaussianBlur(matte[region], (5, 5), 1.05)
    if bw * bh < 85000 and hasattr(cv2, "ximgproc") and hasattr(cv2.ximgproc, "guidedFilter"):
        reduced = cv2.resize(rgb, (width, height), interpolation=cv2.INTER_LINEAR)
        guide = cv2.cvtColor(reduced[region], cv2.COLOR_RGB2GRAY)
        soft = cv2.ximgproc.guidedFilter(guide, soft, 2, 60.0)
    matte[region] = soft
    # Wider diffuse light footprint than the silhouette. A sharp light mask
    # would draw an artificial seam across the wrist at landmark zero.
    small = cv2.resize(matte, (max(1, width // 5), max(1, height // 5)), interpolation=cv2.INTER_AREA)
    soft_light = cv2.GaussianBlur(small, (11, 11), 2.6)
    return cv2.merge((matte, cv2.resize(soft_light, (width, height))))
