from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

BOARD_PIXELS = 512
CELL_PIXELS = BOARD_PIXELS // 8


@dataclass
class Detection:
    rect: tuple[int, int, int, int]  # absolute physical pixels
    score: float


def warp_board(image: np.ndarray, rect: tuple[int, int, int, int] | list[int]) -> np.ndarray:
    x, y, w, h = (int(v) for v in rect)
    x = max(0, x)
    y = max(0, y)
    w = max(1, min(w, image.shape[1] - x))
    h = max(1, min(h, image.shape[0] - y))
    crop = image[y : y + h, x : x + w]
    interpolation = cv2.INTER_AREA if crop.shape[0] > BOARD_PIXELS else cv2.INTER_CUBIC
    return cv2.resize(crop, (BOARD_PIXELS, BOARD_PIXELS), interpolation=interpolation)


def canonical_board(board_rgb: np.ndarray, flipped: bool) -> np.ndarray:
    if flipped:
        return cv2.rotate(board_rgb, cv2.ROTATE_180)
    return board_rgb


def _cluster_coords(values: list[int], tolerance: int = 4) -> list[int]:
    if not values:
        return []
    values = sorted(values)
    clusters: list[list[int]] = [[values[0]]]
    for v in values[1:]:
        if v - clusters[-1][-1] <= tolerance:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return [int(round(sum(c) / len(c))) for c in clusters]


def _find_spans(coords: list[int], min_span: int, max_span: int) -> list[tuple[int, int]]:
    coords = sorted(set(coords))
    spans: set[tuple[int, int]] = set()
    if len(coords) < 9:
        return []
    n = len(coords)
    for i in range(n - 8):
        for j in range(i + 8, n):
            start, end = coords[i], coords[j]
            span = end - start
            if span < min_span:
                continue
            if span > max_span:
                break
            step = span / 8.0
            ok = True
            for k in range(1, 8):
                target = start + step * k
                if not any(abs(c - target) <= max(3.0, step * 0.08) for c in coords[i + 1 : j]):
                    ok = False
                    break
            if ok:
                spans.add((start, end))
    return list(spans)


def _candidate_contours(image: np.ndarray, scale: float, min_side: int) -> list[tuple[int, int, int, int]]:
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    edges = cv2.Canny(gray, 45, 135)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=1)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    rects: list[tuple[int, int, int, int]] = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < 4000 * scale * scale:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        if w < min_side or h < min_side:
            continue
        aspect = w / max(1, h)
        if not 0.72 <= aspect <= 1.38:
            continue
        extent = area / max(1, w * h)
        if extent < 0.45:
            continue
        rects.append((x, y, w, h))
    return rects


def _candidate_hough(image: np.ndarray, scale: float, min_side: int) -> list[tuple[int, int, int, int]]:
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(gray, 40, 120)
    min_len = max(40, int(min_side * 0.3))
    lines = cv2.HoughLinesP(
        edges,
        1,
        np.pi / 180,
        threshold=max(50, int(80 * scale)),
        minLineLength=min_len,
        maxLineGap=max(4, int(10 * scale)),
    )
    if lines is None:
        return []
    xs: list[int] = []
    ys: list[int] = []
    for line in np.asarray(lines).reshape(-1, 4):
        x1, y1, x2, y2 = (int(v) for v in line)
        if abs(x1 - x2) <= 3 and abs(y1 - y2) >= min_len:
            xs.extend((x1, x2))
        if abs(y1 - y2) <= 3 and abs(x1 - x2) >= min_len:
            ys.extend((y1, y2))
    xcoords = _cluster_coords(xs)
    ycoords = _cluster_coords(ys)
    xspans = _find_spans(xcoords, min_side, int(min_side * 1.6))
    yspans = _find_spans(ycoords, min_side, int(min_side * 1.6))
    rects: list[tuple[int, int, int, int]] = []
    for x0, x1 in xspans:
        for y0, y1 in yspans:
            w, h = x1 - x0, y1 - y0
            if w < min_side or h < min_side:
                continue
            if not 0.72 <= w / max(1, h) <= 1.38:
                continue
            rects.append((x0, y0, w, h))
    return rects


def _grid_score(warped: np.ndarray) -> float:
    """Score how much a candidate looks like an 8x8 chessboard."""
    if warped.shape[0] < 64 or warped.shape[1] < 64:
        return 0.0
    size = 256
    img = cv2.resize(warped, (size, size), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)
    gx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    gy = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
    px = gx.mean(axis=0)
    py = gy.mean(axis=1)
    cell = size // 8

    def line_score(profile: np.ndarray) -> float:
        base = float(profile.mean()) + 1e-6
        peaks = []
        for i in range(9):
            pos = i * cell
            lo = max(0, pos - 3)
            hi = min(size, pos + 4)
            peaks.append(float(profile[lo:hi].max()))
        return float(np.mean(peaks) / base)

    lx = line_score(px)
    ly = line_score(py)

    # Alternating square colours (pieces distort this, but the board should
    # still show a clear light/dark parity split).
    cells = gray.reshape(8, cell, 8, cell).mean(axis=(1, 3))
    parity_a = np.median(np.concatenate([cells[0::2, 0::2].ravel(), cells[1::2, 1::2].ravel()]))
    parity_b = np.median(np.concatenate([cells[0::2, 1::2].ravel(), cells[1::2, 0::2].ravel()]))
    contrast = abs(float(parity_a) - float(parity_b))
    colour_score = min(1.5, contrast / 26.0)

    # A board fills its rectangle; corners should be reasonably distinct from
    # the page and the edge layout should be consistent.
    edge_density = float(((gx + gy) > 60).mean())
    grid = (lx + ly) / 2.0
    return (
        max(0.0, grid - 1.0) * 1.4
        + colour_score * 1.8
        + min(0.5, edge_density * 4.0)
    )


def detect_board(image_rgb: np.ndarray) -> Detection | None:
    """Best-effort screen-wide chessboard detector.

    Manual selection is always available; this is a convenience for boards
    with a visible outer edge and regular 8x8 grid.
    """
    h, w = image_rgb.shape[:2]
    if h < 240 or w < 240:
        return None
    scale = min(1.0, 1800.0 / max(h, w))
    small = (
        cv2.resize(image_rgb, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        if scale < 1.0
        else image_rgb
    )
    sh, sw = small.shape[:2]
    min_side = int(min(sh, sw) * 0.18)
    rects = _candidate_contours(small, scale, min_side) + _candidate_hough(small, scale, min_side)

    # Deduplicate and favour larger candidates, but score all plausible ones.
    unique: dict[tuple[int, int, int, int], None] = {}
    for x, y, ww, hh in rects:
        x = max(0, min(sw - 10, x))
        y = max(0, min(sh - 10, y))
        ww = min(ww, sw - x)
        hh = min(hh, sh - y)
        if ww < min_side or hh < min_side:
            continue
        key = (x // 4, y // 4, ww // 4, hh // 4)
        unique[key] = None

    candidates = [(k[0] * 4, k[1] * 4, k[2] * 4, k[3] * 4) for k in unique]
    candidates.sort(key=lambda r: r[2] * r[3], reverse=True)

    best: Detection | None = None
    for x, y, ww, hh in candidates[:40]:
        crop = small[y : y + hh, x : x + ww]
        if crop.size == 0:
            continue
        warped = cv2.resize(crop, (256, 256), interpolation=cv2.INTER_AREA)
        score = _grid_score(warped)
        if best is None or score > best.score:
            best = Detection(
                rect=(
                    int(round(x / scale)),
                    int(round(y / scale)),
                    int(round(ww / scale)),
                    int(round(hh / scale)),
                ),
                score=score,
            )

    # Keep the threshold permissive; the caller previews the result and the
    # user can always select manually.
    if best and best.score >= 2.2:
        return best
    return None


def annotate_board(warped: np.ndarray, highlight: tuple[int, int] | None = None) -> np.ndarray:
    img = warped.copy()
    for i in range(9):
        p = i * CELL_PIXELS
        colour = (129, 182, 76) if i in (0, 8) else (255, 255, 255)
        cv2.line(img, (p, 0), (p, BOARD_PIXELS - 1), colour, 1)
        cv2.line(img, (0, p), (BOARD_PIXELS - 1, p), colour, 1)
    if highlight:
        r, c = highlight
        cv2.rectangle(
            img,
            (c * CELL_PIXELS, r * CELL_PIXELS),
            ((c + 1) * CELL_PIXELS - 1, (r + 1) * CELL_PIXELS - 1),
            (129, 182, 76),
            3,
        )
    return img


def _edge_profiles(gray: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-pixel step strength between neighbouring columns and rows."""
    gx = np.zeros_like(gray)
    gy = np.zeros_like(gray)
    gx[:, 1:] = np.abs(gray[:, 1:] - gray[:, :-1])
    gy[1:, :] = np.abs(gray[1:, :] - gray[:-1, :])
    return gx, gy


def _fit_lines(profile: np.ndarray, start: float, step: float, search: int) -> tuple[float, float, float]:
    """Best (offset, step, score) for 7 evenly spaced grid lines."""
    kernel = np.array([0.25, 0.5, 0.25], dtype=np.float32)
    prof = np.convolve(profile, kernel, mode="same")
    n = len(prof)
    ks = np.arange(1, 8, dtype=np.float32)
    best = (start, step, -1.0)
    for ds in np.arange(-1.5, 1.51, 0.125):
        s = step + ds
        if s <= 4:
            continue
        for dx in range(-search, search + 1):
            x0 = start + dx
            pos = np.rint(x0 + ks * s).astype(int)
            if pos[0] < 0 or pos[-1] >= n:
                continue
            score = float(prof[pos].mean())
            if score > best[2]:
                best = (x0, s, score)
    return best


def refine_board_rect(
    image_rgb: np.ndarray,
    rect: tuple[int, int, int, int] | list[int],
    search: int = 10,
) -> tuple[int, int, int, int] | None:
    """Snap ``rect`` (in ``image_rgb`` pixels) onto the board's square grid.

    A hand-dragged or auto-detected rectangle is often a few pixels off, or
    not quite square, which shifts every square's crop and lets the edge of a
    neighbouring square leak into it. The seven internal grid lines in each
    direction are found from the colour steps between squares and a square
    rectangle is rebuilt from them. Returns None when no grid is clearly
    visible, so a wrong snap never replaces a usable rectangle.
    """
    x, y, w, h = (int(v) for v in rect)
    if w < 64 or h < 64 or image_rgb is None or image_rgb.size == 0:
        return None
    gray = cv2.cvtColor(np.ascontiguousarray(image_rgb[:, :, :3]), cv2.COLOR_RGB2GRAY).astype(np.float32)
    H, W = gray.shape
    gx, gy = _edge_profiles(gray)

    def column_profile(top: int, height: int) -> np.ndarray:
        top = max(0, top)
        bottom = min(H, top + height)
        return gx[top:bottom].mean(axis=0) if bottom > top else np.zeros(W, np.float32)

    def row_profile(left: int, width: int) -> np.ndarray:
        left = max(0, left)
        right = min(W, left + width)
        return gy[:, left:right].mean(axis=1) if right > left else np.zeros(H, np.float32)

    step = (w + h) / 16.0
    # Restrict each profile to the middle of the board so the frame around
    # it (and coordinates drawn outside) cannot dominate.
    inset = int(step)
    cols = column_profile(y + inset, h - 2 * inset)
    fx, sx, score_x = _fit_lines(cols, float(x), w / 8.0, search)
    rows = row_profile(int(round(fx)) + inset, int(round(8 * sx)) - 2 * inset)
    fy, sy, score_y = _fit_lines(rows, float(y), h / 8.0, search)
    # Re-fit columns over the refined vertical extent.
    cols = column_profile(int(round(fy)) + inset, int(round(8 * sy)) - 2 * inset)
    fx, sx, score_x = _fit_lines(cols, float(x), w / 8.0, search)

    # The grid must stand out clearly from the rest of the profile.
    def contrast(profile: np.ndarray, x0: float, s: float, score: float) -> float:
        lo = max(0, int(x0))
        hi = min(len(profile), int(x0 + 8 * s))
        body = profile[lo:hi]
        base = float(np.median(body)) if body.size else 0.0
        return score / (base + 1.0)

    if contrast(cols, fx, sx, score_x) < 3.0 or contrast(rows, fy, sy, score_y) < 3.0:
        return None
    if abs(sx - sy) > 1.0:
        return None
    s = (sx + sy) / 2.0
    side = int(round(8 * s))
    nx = int(round(fx + (sx - s) * 4))
    ny = int(round(fy + (sy - s) * 4))
    nx = max(0, min(nx, W - side))
    ny = max(0, min(ny, H - side))
    if side < 64 or side > W or side > H:
        return None
    return (nx, ny, side, side)
