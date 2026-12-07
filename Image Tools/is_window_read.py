"""Image Slider — read a camera's reference marks off the camera program's window.

The camera program draws reference marks (where the beam belongs) on its live
picture: a rectangle, a circle, a cross — white or in a colour such as yellow.
They are never written into the archived PNG, so the Slider cannot see them in
the data. This module takes a picture of the camera program's window, finds the
camera picture inside it and every mark inside that (`find_shapes`), and turns
each into fractions of the frame — the same form `CamRefRectConfig` in is_t.py
keeps it in.

HOW THE WINDOW IS READ
----------------------
* The window is photographed with PrintWindow, which draws it into memory: it
  does not matter which monitor it is on or whether something lies over it, and
  nothing is activated — the keyboard focus stays where it is. A window that
  PrintWindow draws as one flat colour (some GPU-drawn programs do) is copied off
  the screen instead, which only works while it is visible.
* The camera picture is the largest block of the window that is NOT the window's
  own flat background colour and has the camera frame's width-to-height ratio.
  Holes in that block (a white frame or white text drawn on a white window)
  count as picture. Then its flat, non-black edge rows and columns are cut off:
  margins, border lines and title-bar rows that enclose the picture would
  otherwise be taken in, and every mark would come out shifted and shrunk.
  The camera program is assumed to show the whole frame, not zoomed in. When the
  block cannot be found, the caller can hand over the area by hand.
* A mark is a thin line of ONE flat colour: near-white, or a saturated hue
  (yellow, green, cyan, red, …). Filled areas of that colour (a saturated beam
  spot) are taken out first, so they are never mistaken for a mark, even where
  they touch it. A band of a false-colour palette is not one flat colour and is
  left alone.
* Each connected line is then tested, in this order: a rectangle (closed
  outline, inside mostly empty), a circle / ellipse (its pixels on the ellipse
  filling its box, all the way round), a cross ("+", two lines crossing inside).
  A circle drawn round a cross in the same colour is found as both.

No Qt in here: the pictures are numpy arrays, so the reading is tested headless
(`testing/test_window_ref_rect.py`).
"""

from __future__ import annotations

import ctypes
import os
import sys
from typing import NamedTuple

import numpy as np

# A pixel belongs to the window's background when it is this close to the
# window's most common colour (largest channel difference).
_BG_TOL = 10
# The camera picture's width/height must match the frame's within this share.
_ASPECT_TOL = 0.03
# The camera picture must cover at least this share of the window.
_MIN_AREA_SHARE = 0.03
# A row or column of the picture's block counts as picture when at least this
# share of it is not background (a dark picture with grey patches still counts).
_AREA_LINE_SHARE = 0.85
# An edge row/column of the found block is window chrome (trimmed off) when at
# least this share of it lies within this many levels of its median colour (a
# title-bar row carries some text and buttons), that colour is grey (channels at
# most this far apart) and brighter than this (a flat dark edge may be the
# picture itself).
_FLAT_SHARE = 0.7
_FLAT_TOL = 6
_FLAT_GREY = 12
_FLAT_BLACK = 40

# Near-white and colourless: every channel at least this bright, and the
# channels at most this far apart.
_WHITE_MIN = 225
_WHITE_SPREAD = 30
# White lines are at most this thick; anything thicker is a filled area.
_MAX_LINE_PX = 4
# Each side of the outline must be at least this much white…
_EDGE_SHARE = 0.7
# …and the inside of the outline at most this much white.
_INSIDE_SHARE = 0.3
# The outline must be at least this share of the picture in both directions.
_MIN_RECT_SHARE = 0.05
# An outline this close to the picture's whole size is the picture's own border.
_MAX_RECT_SHARE = 0.97


class WindowRead(NamedTuple):
    """What one look at the camera window found.

    `image` is the window's picture (H x W x 3, RGB). `area` is the camera
    picture inside it as (x0, y0, x1, y1), end exclusive, or None. `rect` is the
    first mark's box in window pixels (line centres), or None. `fractions` is
    that box as (left, top, right, bottom) in [0, 1] of the frame, or None.
    `problem` is a sentence to show when something was not found, else None.
    `shapes` is EVERY mark found — see `find_shapes` — as dicts.
    """
    image: "np.ndarray | None"
    area: "tuple | None"
    rect: "tuple | None"
    fractions: "tuple | None"
    problem: "str | None"
    shapes: tuple = ()


# ─────────────────────────────────────────────────────────────────────────────
# Finding the camera picture in the window
# ─────────────────────────────────────────────────────────────────────────────

def background_colour(img: np.ndarray) -> np.ndarray:
    """The window's own background: the most common colour (quantised to steps of
    4) along the window's left and right edges. Not the whole window's, because a
    large, mostly black camera picture can cover more of the window than the
    background; not the top and bottom edges, where the title, tool and status
    bars are."""
    h, w = img.shape[:2]
    m = max(2, min(h, w) // 40)
    y0, y1 = h // 10, h - h // 10
    sides = np.concatenate([img[y0:y1, :m, :3].reshape(-1, 3),
                            img[y0:y1, -m:, :3].reshape(-1, 3)])
    q = (sides // 4).astype(np.int32)[None, :, :]
    code = (q[:, :, 0] << 12) | (q[:, :, 1] << 6) | q[:, :, 2]
    vals, counts = np.unique(code, return_counts=True)
    c = int(vals[np.argmax(counts)])
    return np.array([((c >> 12) & 63) * 4 + 2, ((c >> 6) & 63) * 4 + 2,
                     (c & 63) * 4 + 2], dtype=np.int16)


def _longest_run(flags: np.ndarray) -> "tuple[int, int]":
    """Start and end (exclusive) of the longest run of True in a 1-D array."""
    best = (0, 0)
    start = None
    for i, f in enumerate(list(flags) + [False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            if i - start > best[1] - best[0]:
                best = (start, i)
            start = None
    return best


def _aspect_ok(w: int, h: int, frame_w: "int | None", frame_h: "int | None") -> bool:
    if not frame_w or not frame_h:
        return True
    want = frame_w / frame_h
    return abs((w / h) / want - 1.0) <= _ASPECT_TOL


def _flat_line(line: np.ndarray) -> bool:
    """True when a row or column of pixels is window chrome: mostly one flat
    grey (a margin, a border line, a title-bar row) that is not dark. A camera
    picture has noise, so its edge lines are never this flat; a flat dark line
    is kept, because it may be a dim picture's own edge."""
    px = line[:, :3].astype(np.int16)
    med = np.median(px, axis=0)
    if float(med.max()) <= _FLAT_BLACK or float(med.max() - med.min()) > _FLAT_GREY:
        return False
    near = (np.abs(px - med).max(axis=1) <= _FLAT_TOL).mean()
    return bool(near >= _FLAT_SHARE)


def _trim_flat_margins(img: np.ndarray, box: tuple) -> tuple:
    """`box` (x0, y0, x1, y1) with flat, non-black edge rows and columns cut off
    on every side — the margins, border lines and title-bar rows a camera
    program's window can wrap round its picture, which the block search takes in
    when they enclose the picture. At most a quarter of each size is cut."""
    x0, y0, x1, y1 = (int(v) for v in box)
    max_x = (x1 - x0) // 4
    max_y = (y1 - y0) // 4
    cut = [0, 0, 0, 0]
    changed = True
    while changed:
        changed = False
        if x1 - x0 > 8:
            if cut[0] < max_x and _flat_line(img[y0:y1, x0]):
                x0 += 1; cut[0] += 1; changed = True
            if cut[2] < max_x and _flat_line(img[y0:y1, x1 - 1]):
                x1 -= 1; cut[2] += 1; changed = True
        if y1 - y0 > 8:
            if cut[1] < max_y and _flat_line(img[y0, x0:x1]):
                y0 += 1; cut[1] += 1; changed = True
            if cut[3] < max_y and _flat_line(img[y1 - 1, x0:x1]):
                y1 -= 1; cut[3] += 1; changed = True
    return (x0, y0, x1, y1)


def find_picture_area(img: np.ndarray, frame_w: "int | None" = None,
                      frame_h: "int | None" = None) -> "tuple | None":
    """The camera picture inside the window as (x0, y0, x1, y1), or None."""
    from scipy.ndimage import binary_fill_holes, find_objects, label as _label
    h, w = img.shape[:2]
    bg = background_colour(img)
    diff = np.abs(img[:, :, :3].astype(np.int16) - bg).max(axis=2)
    not_bg = diff > _BG_TOL
    labels, n = _label(not_bg)
    if n == 0:
        return None
    best = None
    best_size = 0
    min_px = _MIN_AREA_SHARE * w * h
    for idx, sl in enumerate(find_objects(labels), start=1):
        if sl is None:
            continue
        ys, xs = sl
        bw, bh = xs.stop - xs.start, ys.stop - ys.start
        if bw * bh < min_px:
            continue
        # Drawing in the background's own colour on the picture (a white frame
        # or white timestamp digits on a white window) leaves holes in the
        # block; a closed frame even cuts its inside off as a separate block.
        # Those holes are picture, so they are filled before measuring.
        block = binary_fill_holes(labels[ys, xs] == idx)
        cands = []
        # The block as it is: its outline is the picture's.
        if block.mean() >= 0.6:
            cands.append((xs.start, ys.start, xs.stop, ys.stop))
        # The block with what touches the picture but is not part of it (a
        # toolbar, a scale bar) trimmed off: the longest run of rows and of
        # columns that are almost all picture.
        r0, r1 = _longest_run(block.mean(axis=1) >= _AREA_LINE_SHARE)
        c0, c1 = _longest_run(block.mean(axis=0) >= _AREA_LINE_SHARE)
        if r1 - r0 >= 8 and c1 - c0 >= 8:
            inner = block[r0:r1, c0:c1]
            r0b, r1b = _longest_run(inner.mean(axis=1) >= _AREA_LINE_SHARE)
            c0b, c1b = _longest_run(inner.mean(axis=0) >= _AREA_LINE_SHARE)
            cands.append((xs.start + c0 + c0b, ys.start + r0 + r0b,
                          xs.start + c0 + c1b, ys.start + r0 + r1b))
        for cand in cands:
            x0, y0, x1, y1 = _trim_flat_margins(img, cand)
            aw, ah = x1 - x0, y1 - y0
            if aw * ah < min_px or not _aspect_ok(aw, ah, frame_w, frame_h):
                continue
            if aw * ah > best_size:
                best, best_size = (int(x0), int(y0), int(x1), int(y1)), aw * ah
    return best


# ─────────────────────────────────────────────────────────────────────────────
# Finding the white rectangle in the picture
# ─────────────────────────────────────────────────────────────────────────────

def white_mask(img: np.ndarray) -> np.ndarray:
    rgb = img[:, :, :3].astype(np.int16)
    return (rgb.min(axis=2) >= _WHITE_MIN) & \
           ((rgb.max(axis=2) - rgb.min(axis=2)) <= _WHITE_SPREAD)


def _line_centre(shares: np.ndarray, start: int, step: int) -> float:
    """Centre of the band of white lines that begins at `start` and runs in
    direction `step` (+1 or -1) while each line is at least half white."""
    i = start
    n = 0
    while 0 <= i < len(shares) and shares[i] >= 0.5 and n < _MAX_LINE_PX + 2:
        i += step
        n += 1
    n = max(n, 1)
    return start + step * (n - 1) / 2.0


def find_white_rect(img: np.ndarray, area: tuple) -> "tuple | None":
    """The white outline inside `area` as (left, top, right, bottom) in window
    pixels, measured at the centre of each line; or None."""
    from scipy.ndimage import (binary_dilation, binary_opening, find_objects,
                               label as _label)
    x0, y0, x1, y1 = area
    sub = img[y0:y1, x0:x1]
    ah, aw = sub.shape[:2]
    white = white_mask(sub)
    # Filled white (thicker than any line) is not part of an outline.
    k = _MAX_LINE_PX + 2
    filled = binary_opening(white, structure=np.ones((k, k), bool))
    if filled.any():
        filled = binary_dilation(filled, structure=np.ones((3, 3), bool))
        white = white & ~filled
    labels, n = _label(white, structure=np.ones((3, 3), bool))
    best = None
    best_size = 0
    for idx, sl in enumerate(find_objects(labels), start=1):
        if sl is None:
            continue
        ys, xs = sl
        bw, bh = xs.stop - xs.start, ys.stop - ys.start
        if bw < _MIN_RECT_SHARE * aw or bh < _MIN_RECT_SHARE * ah:
            continue
        if bw > _MAX_RECT_SHARE * aw and bh > _MAX_RECT_SHARE * ah:
            continue
        comp = labels[ys, xs] == idx
        band = min(_MAX_LINE_PX, max(1, min(bw, bh) // 4))
        top = comp[:band].any(axis=0).mean()
        bottom = comp[-band:].any(axis=0).mean()
        left = comp[:, :band].any(axis=1).mean()
        right = comp[:, -band:].any(axis=1).mean()
        if min(top, bottom, left, right) < _EDGE_SHARE:
            continue
        m = band + 2
        inside = white[ys.start + m: ys.stop - m, xs.start + m: xs.stop - m]
        if inside.size and inside.mean() > _INSIDE_SHARE:
            continue
        if bw * bh <= best_size:
            continue
        rows = comp.mean(axis=1)
        cols = comp.mean(axis=0)
        t = _line_centre(rows, 0, +1)
        b = _line_centre(rows, bh - 1, -1)
        l = _line_centre(cols, 0, +1)
        r = _line_centre(cols, bw - 1, -1)
        best = (x0 + xs.start + l, y0 + ys.start + t,
                x0 + xs.start + r, y0 + ys.start + b)
        best_size = bw * bh
    return best


# ─────────────────────────────────────────────────────────────────────────────
# Every mark in the picture: frames, circles, crosses — white or coloured
# ─────────────────────────────────────────────────────────────────────────────

# A coloured mark: its brightest channel at least this bright and its channels
# at least this far apart (yellow 255,255,0 → 255; a grey picture → 0).
_COLOUR_MIN = 150
_COLOUR_SPREAD = 90
# Colours, by hue (degrees): a mark is ONE of these. Red wraps around 0.
_HUES = (("red", 345, 15), ("orange", 15, 45), ("yellow", 45, 75),
         ("green", 75, 165), ("cyan", 165, 200), ("blue", 200, 260),
         ("magenta", 260, 345))
# A mark is drawn in one flat colour; a band of a false-colour palette is not.
_MARK_COLOUR_STD = 28
# Circles and crosses: at least this share of the picture (smaller is text).
_MIN_SHAPE_SHARE = 0.04
# Circle: this share of its pixels on the ellipse, this share of the ellipse
# covered.
_RING_ON = 0.88
_RING_COVER = 0.85
# Cross: each arm covers this share of its length.
_ARM_SHARE = 0.8
# A small "+" (the beam-centre reference, 7–10 px across) is a mark too, from
# this size up — checked more strictly than a large one (_small_cross_test).
_SMALL_CROSS_PX = 5
# Text written on the picture (camera name, time, read-outs) is not a mark,
# even where a large "O" passes as a circle or a "+" as a cross. A blob is a
# letter when at least this many blobs of the same colour, of a comparable
# height (this share of its own), stand on the same line within this many of
# its own heights of it. Blobs below this size are specks, not letters.
_TEXT_NEIGHBOURS = 2
_TEXT_HEIGHT_LO = 0.3
_TEXT_HEIGHT_HI = 2.0
_TEXT_GAP = 1.0
_GLYPH_MIN_PX = 4
# A straight line cut where another mark crosses it: runs at least this long,
# with a gap shorter than _JOIN_PX between them on the same row / column, are
# one line. Runs shorter than this are letter strokes: a label written right
# under a frame's side must not be joined to it.
_RUN_MIN_PX = 16
_JOIN_PX = 7


def _bridge_line_gaps(mask: np.ndarray) -> np.ndarray:
    """`mask` with short gaps in its straight horizontal and vertical lines
    filled in — only along the line, never across to something beside it."""
    from scipy.ndimage import binary_closing, binary_opening
    out = mask.copy()
    for shape in ((1, _RUN_MIN_PX), (_RUN_MIN_PX, 1)):
        runs = binary_opening(mask, structure=np.ones(shape, bool))
        if not runs.any():
            continue
        js = (1, _JOIN_PX) if shape[0] == 1 else (_JOIN_PX, 1)
        # Padded so a run ending at the picture's edge is not closed onto it.
        p = _JOIN_PX
        padded = np.pad(runs, p)
        closed = binary_closing(padded, structure=np.ones(js, bool))[p:-p, p:-p]
        out |= closed
    return out


def colour_masks(img: np.ndarray) -> "dict[str, np.ndarray]":
    """One mask per mark colour present in `img`: "white" and the hues of
    `_HUES`. Only colours with any pixel are returned."""
    rgb = img[:, :, :3].astype(np.int16)
    mx = rgb.max(axis=2)
    mn = rgb.min(axis=2)
    out: dict = {}
    white = (mn >= _WHITE_MIN) & ((mx - mn) <= _WHITE_SPREAD)
    if white.any():
        out["white"] = white
    sat = (mx >= _COLOUR_MIN) & ((mx - mn) >= _COLOUR_SPREAD)
    if not sat.any():
        return out
    r, g, b = (rgb[:, :, i].astype(np.float32) for i in range(3))
    d = np.maximum(1.0, (mx - mn).astype(np.float32))
    hue = np.where(mx == rgb[:, :, 0], ((g - b) / d) % 6.0,
                   np.where(mx == rgb[:, :, 1], (b - r) / d + 2.0,
                            (r - g) / d + 4.0)) * 60.0
    for name, lo, hi in _HUES:
        sel = ((hue >= lo) | (hue < hi)) if lo > hi else ((hue >= lo) & (hue < hi))
        m = sat & sel
        if m.any():
            out[name] = m
    return out


def _hex(rgb) -> str:
    r, g, b = (int(max(0, min(255, round(float(v))))) for v in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def _rect_test(comp: np.ndarray, colour: np.ndarray, ys, xs) -> "tuple | None":
    """The outline as a rectangle: (l, t, r, b) line centres inside `comp`'s
    box, or None. Every side mostly drawn, the inside mostly empty."""
    bh, bw = comp.shape
    band = min(_MAX_LINE_PX, max(1, min(bw, bh) // 4))
    top = comp[:band].any(axis=0).mean()
    bottom = comp[-band:].any(axis=0).mean()
    left = comp[:, :band].any(axis=1).mean()
    right = comp[:, -band:].any(axis=1).mean()
    if min(top, bottom, left, right) < _EDGE_SHARE:
        return None
    m = band + 2
    inside = colour[ys.start + m: ys.stop - m, xs.start + m: xs.stop - m]
    if inside.size and inside.mean() > _INSIDE_SHARE:
        return None
    rows = comp.mean(axis=1)
    cols = comp.mean(axis=0)
    return (_line_centre(cols, 0, +1), _line_centre(rows, 0, +1),
            _line_centre(cols, bw - 1, -1), _line_centre(rows, bh - 1, -1))


def _ring_test(comp: np.ndarray) -> "tuple | None":
    """The outline as an ellipse filling `comp`'s box: (l, t, r, b) line
    centres, or None. Its pixels lie on the ellipse and go all the way round."""
    from scipy.ndimage import binary_dilation
    bh, bw = comp.shape
    if bw < 8 or bh < 8:
        return None
    ys, xs = np.nonzero(comp)
    n = len(xs)
    if not n:
        return None
    rx, ry = (bw - 1) / 2.0, (bh - 1) / 2.0
    cx, cy = rx, ry
    # How thick the line is: pixels over the ellipse's length (Ramanujan).
    perim = np.pi * (3 * (rx + ry) - np.sqrt((3 * rx + ry) * (rx + 3 * ry)))
    t = max(1.0, min(float(_MAX_LINE_PX), n / max(1.0, perim)))
    if n > perim * (_MAX_LINE_PX + 1.5):
        return None                    # far too many pixels: filled, not a line
    d = np.sqrt(((xs - cx) / max(rx, 1e-6)) ** 2 + ((ys - cy) / max(ry, 1e-6)) ** 2)
    tol = (t + 1.5) / max(1.0, min(rx, ry))
    if np.mean((d >= 1.0 - tol) & (d <= 1.0 + 0.05)) < _RING_ON:
        return None
    near = binary_dilation(comp, structure=np.ones((5, 5), bool))
    ang = np.linspace(0.0, 2 * np.pi, 72, endpoint=False)
    k = 1.0 - (t / 2.0) / max(1.0, min(rx, ry))
    px = np.clip(np.round(cx + k * rx * np.cos(ang)).astype(int), 0, bw - 1)
    py = np.clip(np.round(cy + k * ry * np.sin(ang)).astype(int), 0, bh - 1)
    if near[py, px].mean() < _RING_COVER:
        return None
    h = (t - 1.0) / 2.0
    return (h, h, (bw - 1) - h, (bh - 1) - h)


def _cross_test(comp: np.ndarray, min_px: int = 8) -> "tuple | None":
    """A "+" in `comp`: ((l, t, r, b), (cx, cy), rest) — the arms' ends, the
    crossing point (line centres) and what is left of `comp` without the two
    lines (a circle drawn round the cross, say); or None."""
    bh, bw = comp.shape
    if bw < min_px or bh < min_px:
        return None
    rows = comp.sum(axis=1)
    cols = comp.sum(axis=0)
    hr = int(np.argmax(rows))
    vc = int(np.argmax(cols))
    if rows[hr] < _ARM_SHARE * bw or cols[vc] < _ARM_SHARE * bh:
        return None
    hband = [i for i in range(max(0, hr - _MAX_LINE_PX), min(bh, hr + _MAX_LINE_PX + 1))
             if rows[i] >= 0.5 * bw]
    vband = [i for i in range(max(0, vc - _MAX_LINE_PX), min(bw, vc + _MAX_LINE_PX + 1))
             if cols[i] >= 0.5 * bh]
    if not hband or not vband or len(hband) > _MAX_LINE_PX or len(vband) > _MAX_LINE_PX:
        return None
    cy = (hband[0] + hband[-1]) / 2.0
    cx = (vband[0] + vband[-1]) / 2.0
    # The crossing is INSIDE, not on an edge: an edge line is a frame's side.
    if not (0.1 * bh <= cy <= 0.9 * bh and 0.1 * bw <= cx <= 0.9 * bw):
        return None
    rest = comp.copy()
    rest[hband[0]:hband[-1] + 1, :] = False
    rest[:, vband[0]:vband[-1] + 1] = False
    return (0.0, 0.0, float(bw - 1), float(bh - 1)), (cx, cy), rest


def _small_cross_test(comp: np.ndarray) -> "tuple | None":
    """A small "+" (smaller than _MIN_SHAPE_SHARE of the picture): ((l, t, r,
    b), (cx, cy)) or None. Stricter than `_cross_test`, because at this size a
    letter ("t", "f") or a speck of noise could pass: both arms unbroken from
    edge to edge, crossing in the middle third, nothing else drawn."""
    cr = _cross_test(comp, min_px=_SMALL_CROSS_PX)
    if cr is None:
        return None
    box, (cx, cy), rest = cr
    bh, bw = comp.shape
    if not (bw / 3.0 <= cx <= 2 * bw / 3.0 and bh / 3.0 <= cy <= 2 * bh / 3.0):
        return None
    if rest.any():
        return None
    rows = comp.sum(axis=1)
    cols = comp.sum(axis=0)
    if rows.max() < bw or cols.max() < bh:
        return None                     # an arm with a gap: not a drawn "+"
    if not 0.6 <= bw / bh <= 1.67:
        return None
    return box, (cx, cy)


def _beside_letters(glyphs: np.ndarray, ys, xs) -> bool:
    """True when a small blob has a letter-sized blob of its colour on the same
    line close by — a "+" of a written label, which is smaller than its letters
    and stands a whole space away from them, so `_in_text_line` misses it."""
    if not len(glyphs):
        return False
    y0, y1, x0, x1 = ys.start, ys.stop, xs.start, xs.stop
    h = max(y1 - y0, x1 - x0)
    gy0, gy1, gx0, gx1 = glyphs[:, 0], glyphs[:, 1], glyphs[:, 2], glyphs[:, 3]
    gh = gy1 - gy0
    itself = (gy0 < y1) & (gy1 > y0) & (gx0 < x1) & (gx1 > x0)
    letter = (gh >= 0.5 * h) & (gh <= 3.0 * h)
    overlap = np.minimum(gy1, y1) - np.maximum(gy0, y0)
    same_line = overlap >= 0.5 * np.minimum(gh, y1 - y0)
    gap = np.maximum(np.maximum(gx0 - x1, x0 - gx1), 0)
    return bool(np.any(~itself & letter & same_line & (gap <= 3 * h)))


def _glyph_boxes(colour: np.ndarray) -> np.ndarray:
    """Every blob of one colour as rows (y0, y1, x0, x1) — the letters of any
    text written in it among them. Taken from the full colour mask, before thick
    strokes are cut away, so a bold letter stays one blob."""
    from scipy.ndimage import find_objects, label as _label
    labels, _n = _label(colour, structure=np.ones((3, 3), bool))
    rows = [(s[0].start, s[0].stop, s[1].start, s[1].stop)
            for s in find_objects(labels) if s is not None]
    arr = np.array(rows, dtype=np.int32).reshape(-1, 4)
    h = arr[:, 1] - arr[:, 0]
    w = arr[:, 3] - arr[:, 2]
    return arr[(h >= _GLYPH_MIN_PX) | (w >= _GLYPH_MIN_PX)]


def _in_text_line(glyphs: np.ndarray, ys, xs) -> bool:
    """True when the blob at (ys, xs) stands in a row of letters: a chain of at
    least `_TEXT_NEIGHBOURS` other blobs of a comparable height on the same
    line, each within one blob-height of the next. A reference mark is not
    written in a line of look-alike blobs; an "O", a "0" or a "+" of a label is
    — also the first or last one of its line."""
    if not len(glyphs):
        return False
    y0, y1, x0, x1 = ys.start, ys.stop, xs.start, xs.stop
    h = y1 - y0
    gy0, gy1, gx0, gx1 = glyphs[:, 0], glyphs[:, 1], glyphs[:, 2], glyphs[:, 3]
    gh = gy1 - gy0
    # The blob itself (or the whole one it was cut from) overlaps its own box.
    itself = (gy0 < y1) & (gy1 > y0) & (gx0 < x1) & (gx1 > x0)
    similar = (gh >= _TEXT_HEIGHT_LO * h) & (gh <= _TEXT_HEIGHT_HI * h)
    overlap = np.minimum(gy1, y1) - np.maximum(gy0, y0)
    same_line = overlap >= 0.5 * np.minimum(gh, h)
    cand = ~itself & similar & same_line
    if np.count_nonzero(cand) < _TEXT_NEIGHBOURS:
        return False
    # Grow the line left and right from the blob, one letter gap at a time.
    left, right = x0, x1
    taken = np.zeros(len(glyphs), bool)
    reach = _TEXT_GAP * h
    while True:
        gap = np.maximum(np.maximum(gx0 - right, left - gx1), 0)
        new = cand & ~taken & (gap <= reach)
        if not new.any():
            break
        taken |= new
        left = min(left, int(gx0[new].min()))
        right = max(right, int(gx1[new].max()))
        if np.count_nonzero(taken) >= _TEXT_NEIGHBOURS:
            return True
    return False


def find_shapes(img: np.ndarray, area: tuple) -> "list[dict]":
    """Every reference mark inside `area`, of any colour.

    Each is {"kind": "square"|"circle"|"cross", "rect": (l, t, r, b) in window
    pixels (line centres; for a cross the ends of its arms), "centre": (x, y)
    in window pixels (a cross's crossing; None otherwise), "colour": "#rrggbb"}.
    Largest first."""
    from scipy.ndimage import (binary_dilation, binary_opening, find_objects,
                               label as _label)
    x0, y0, x1, y1 = area
    sub = img[y0:y1, x0:x1]
    ah, aw = sub.shape[:2]
    rgb = sub[:, :, :3].astype(np.float32)
    shapes: list = []
    k = _MAX_LINE_PX + 2
    for cname, colour in colour_masks(sub).items():
        mask = colour
        # Filled areas (thicker than any line) are not part of a mark.
        filled = binary_opening(mask, structure=np.ones((k, k), bool))
        if filled.any():
            mask = mask & ~binary_dilation(filled, structure=np.ones((3, 3), bool))
        # A mark drawn over another one (a white circle crossing a yellow
        # frame) is cut where they cross: gaps of a few pixels. The pieces are
        # grouped across such gaps, so the frame is still one outline; only
        # the pieces' own pixels are measured. A gap is bridged only ALONG a
        # straight line (a horizontal run joined to the next one on its row, a
        # vertical run to the next one in its column), so a label written
        # just under a frame is never joined to it.
        joined = _bridge_line_gaps(mask)
        labels, _n = _label(joined, structure=np.ones((3, 3), bool))
        labels = np.where(mask, labels, 0)
        glyphs = None                   # this colour's letter boxes, when needed
        for idx, sl in enumerate(find_objects(labels), start=1):
            if sl is None:
                continue
            ys, xs = sl
            bw, bh = xs.stop - xs.start, ys.stop - ys.start
            small = bw < _MIN_SHAPE_SHARE * aw and bh < _MIN_SHAPE_SHARE * ah
            if small and (bw < _SMALL_CROSS_PX or bh < _SMALL_CROSS_PX):
                continue
            if glyphs is None:
                glyphs = _glyph_boxes(colour)
            if _in_text_line(glyphs, ys, xs):
                continue                # an "O" or a "+" of a written label
            comp = labels[ys, xs] == idx
            if small:
                # A small blob is a mark only as a small "+" (a beam-centre
                # reference): nothing but the two lines, crossing near the middle,
                # and no letters of its colour beside it ("+0.25", "+ REF +").
                if _beside_letters(glyphs, ys, xs):
                    continue
                sc = _small_cross_test(comp)
                if sc is None:
                    continue
                px = rgb[ys, xs][comp]
                if cname != "white" and float(px.std(axis=0).max()) > _MARK_COLOUR_STD:
                    continue
                box, centre = sc
                ox, oy = x0 + xs.start, y0 + ys.start
                l, t, r, b = box
                shapes.append({
                    "kind": "cross",
                    "rect": (ox + l, oy + t, ox + r, oy + b),
                    "centre": (ox + centre[0], oy + centre[1]),
                    "colour": "#ffffff" if cname == "white" else _hex(px.mean(axis=0)),
                    "size": (r - l) * (b - t)})
                continue
            px = rgb[ys, xs][comp]
            if cname != "white" and float(px.std(axis=0).max()) > _MARK_COLOUR_STD:
                continue                # a palette band, not a drawn mark
            hexc = "#ffffff" if cname == "white" else _hex(px.mean(axis=0))
            ox, oy = x0 + xs.start, y0 + ys.start
            full = bw > _MAX_RECT_SHARE * aw and bh > _MAX_RECT_SHARE * ah

            def add(kind, box, centre=None, _ox=ox, _oy=oy, _c=hexc):
                l, t, r, b = box
                shapes.append({
                    "kind": kind,
                    "rect": (_ox + l, _oy + t, _ox + r, _oy + b),
                    "centre": (None if centre is None
                               else (_ox + centre[0], _oy + centre[1])),
                    "colour": _c,
                    "size": (r - l) * (b - t)})

            if (not full and bw >= _MIN_RECT_SHARE * aw
                    and bh >= _MIN_RECT_SHARE * ah):
                box = _rect_test(comp, mask, ys, xs)
                if box is not None:
                    add("square", box)
                    continue
            if not full and bw >= _MIN_SHAPE_SHARE * aw and bh >= _MIN_SHAPE_SHARE * ah:
                box = _ring_test(comp)
                if box is not None:
                    add("circle", box)
                    continue
            cr = _cross_test(comp)
            if cr is None:
                continue
            box, centre, rest = cr
            add("cross", box, centre)
            # A circle (or frame) drawn round the cross in the same colour is
            # joined to it; with the cross's lines taken out, it is what is left.
            if rest.sum() > 0.1 * comp.sum():
                rys, rxs = np.nonzero(rest)
                ry0, ry1, rx0, rx1 = rys.min(), rys.max() + 1, rxs.min(), rxs.max() + 1
                sub_c = rest[ry0:ry1, rx0:rx1]
                if (rx1 - rx0) >= _MIN_SHAPE_SHARE * aw and \
                        (ry1 - ry0) >= _MIN_SHAPE_SHARE * ah:
                    rb = _ring_test(sub_c)
                    if rb is not None:
                        add("circle", (rb[0] + rx0, rb[1] + ry0,
                                       rb[2] + rx0, rb[3] + ry0))
    shapes.sort(key=lambda s: -s["size"])
    for s in shapes:
        s.pop("size", None)
    return shapes


def point_fraction(pt: tuple, area: tuple) -> tuple:
    """A window pixel (line centre) as fractions [0, 1] of the camera picture."""
    x0, y0, x1, y1 = area
    clamp = lambda v: min(1.0, max(0.0, v))
    return (clamp((pt[0] + 0.5 - x0) / (x1 - x0)),
            clamp((pt[1] + 0.5 - y0) / (y1 - y0)))


def to_fractions(rect: tuple, area: tuple) -> tuple:
    """The rectangle's edges as fractions [0, 1] of the camera picture.

    A line centre at window pixel x covers the frame from x to x+1, so its
    centre in the picture is (x + 0.5 - x0) / width."""
    x0, y0, x1, y1 = area
    aw, ah = x1 - x0, y1 - y0
    l, t, r, b = rect
    clamp = lambda v: min(1.0, max(0.0, v))
    return (clamp((l + 0.5 - x0) / aw), clamp((t + 0.5 - y0) / ah),
            clamp((r + 0.5 - x0) / aw), clamp((b + 0.5 - y0) / ah))


def read_image(img: np.ndarray, frame_w: "int | None" = None,
               frame_h: "int | None" = None, area: "tuple | None" = None) -> WindowRead:
    """Read a window picture. `area` given by hand skips the picture search."""
    if area is None:
        area = find_picture_area(img, frame_w, frame_h)
        if area is None:
            return WindowRead(img, None, None, None,
                              "The camera picture was not found in the window. "
                              "Drag its area in the preview and read again.")
    try:
        shapes = find_shapes(img, area)
    except Exception:
        shapes = []
    for s in shapes:
        s["fractions"] = to_fractions(s["rect"], area)
        s["centre_fraction"] = (point_fraction(s["centre"], area)
                                if s.get("centre") is not None else None)
    if not shapes:
        return WindowRead(img, area, None, None,
                          "No reference mark (frame, circle or cross, white or "
                          "coloured) was found in the camera picture.", ())
    # `rect` / `fractions`: the largest frame, as before; or the first mark.
    first = next((s for s in shapes if s["kind"] == "square"), shapes[0])
    return WindowRead(img, area, first["rect"], first["fractions"], None,
                      tuple(shapes))


# ─────────────────────────────────────────────────────────────────────────────
# Windows: listing and photographing
# ─────────────────────────────────────────────────────────────────────────────

# Shell and system windows that are never a camera program.
_EXCLUDED_CLASSES = {
    "progman", "shell_traywnd", "shell_secondarytraywnd", "workerw",
    "windows.ui.core.corewindow", "applicationframewindow",
}

_api = None


def _win32():
    """The ctypes functions, set up once, on first use."""
    global _api
    if _api is not None:
        return _api
    from ctypes import wintypes

    class RECT(ctypes.Structure):
        _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                    ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER),
                    ("bmiColors", wintypes.DWORD * 3)]

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32")
    dwm = ctypes.WinDLL("dwmapi")

    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                                ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    user32.PrintWindow.restype = wintypes.BOOL
    gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, wintypes.HDC,
                             ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.BitBlt.restype = wintypes.BOOL
    dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                          ctypes.POINTER(RECT), wintypes.DWORD]
    dwm.DwmGetWindowAttribute.restype = ctypes.HRESULT
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
    gdi32.SelectObject.argtypes = [wintypes.HDC, ctypes.c_void_p]
    gdi32.SelectObject.restype = ctypes.c_void_p
    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.GetDIBits.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                wintypes.UINT, ctypes.c_void_p,
                                ctypes.c_void_p, wintypes.UINT]
    gdi32.GetDIBits.restype = ctypes.c_int

    _api = dict(user32=user32, gdi32=gdi32, dwm=dwm, enum_proc=enum_proc,
                RECT=RECT, BITMAPINFO=BITMAPINFO, BITMAPINFOHEADER=BITMAPINFOHEADER,
                DWORD=wintypes.DWORD)
    return _api


def list_windows() -> "list[tuple[int, str]]":
    """Visible, not minimised top-level windows with a title, as (handle, title),
    sorted by title. Image Tools' own windows are left out."""
    if sys.platform != "win32":
        return []
    api = _win32()
    user32 = api["user32"]
    own_pid = os.getpid()
    found = []

    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value.strip()
        if not title:
            return True
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        if (cls.value or "").lower() in _EXCLUDED_CLASSES:
            return True
        pid = api["DWORD"]()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == own_pid:
            return True
        found.append((int(hwnd), title))
        return True

    user32.EnumWindows(api["enum_proc"](_cb), 0)
    found.sort(key=lambda t: t[1].lower())
    return found


def find_window(title: str) -> "int | None":
    """Handle of a listed window with exactly this title, or None."""
    for hwnd, t in list_windows():
        if t == title:
            return hwnd
    return None


def _bgra_to_rgb(raw: bytes, w: int, h: int) -> np.ndarray:
    a = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 4)
    return np.ascontiguousarray(a[:, :, 2::-1])


def _frame_rect(hwnd):
    """The window's visible frame on screen (no Win 11 shadow) and its full rect."""
    api = _win32()
    RECT = api["RECT"]
    win = RECT()
    if not api["user32"].GetWindowRect(hwnd, ctypes.byref(win)):
        raise RuntimeError("the window's size could not be read")
    frame = RECT()
    if api["dwm"].DwmGetWindowAttribute(hwnd, 9, ctypes.byref(frame),
                                        ctypes.sizeof(RECT)) != 0:
        frame = win
    return win, frame


def _read_bitmap(api, mem, bmp, w, h) -> bytes:
    bmi = api["BITMAPINFO"]()
    bmi.bmiHeader.biSize = ctypes.sizeof(api["BITMAPINFOHEADER"])
    bmi.bmiHeader.biWidth = w
    bmi.bmiHeader.biHeight = -h                 # top row first
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    if not api["gdi32"].GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bmi), 0):
        raise RuntimeError("the window's picture could not be read")
    return buf.raw


def _print_window(hwnd) -> np.ndarray:
    api = _win32()
    user32, gdi32 = api["user32"], api["gdi32"]
    win, frame = _frame_rect(hwnd)
    bw = max(1, win.right - win.left)
    bh = max(1, win.bottom - win.top)
    hdc = user32.GetDC(hwnd)
    if not hdc:
        raise RuntimeError("the window could not be drawn")
    try:
        mem = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, bw, bh)
        if not mem or not bmp:
            if mem:
                gdi32.DeleteDC(mem)
            raise RuntimeError("no memory to draw the window into")
        old = gdi32.SelectObject(mem, bmp)
        try:
            if not user32.PrintWindow(hwnd, mem, 2):    # PW_RENDERFULLCONTENT
                if not user32.PrintWindow(hwnd, mem, 0):
                    raise RuntimeError("the window refused to be drawn")
            raw = _read_bitmap(api, mem, bmp, bw, bh)
        finally:
            gdi32.SelectObject(mem, old)
            gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(mem)
    finally:
        user32.ReleaseDC(hwnd, hdc)
    img = _bgra_to_rgb(raw, bw, bh)
    x0 = max(0, frame.left - win.left)
    y0 = max(0, frame.top - win.top)
    x1 = min(bw, frame.right - win.left)
    y1 = min(bh, frame.bottom - win.top)
    return img[y0:y1, x0:x1].copy()


def _copy_screen(hwnd) -> np.ndarray:
    """The window's frame copied off the screen (whatever lies over it too)."""
    api = _win32()
    user32, gdi32 = api["user32"], api["gdi32"]
    _win, rect = _frame_rect(hwnd)
    w = max(1, rect.right - rect.left)
    h = max(1, rect.bottom - rect.top)
    screen = user32.GetDC(None)
    if not screen:
        raise RuntimeError("the screen could not be read")
    try:
        mem = gdi32.CreateCompatibleDC(screen)
        bmp = gdi32.CreateCompatibleBitmap(screen, w, h)
        if not mem or not bmp:
            if mem:
                gdi32.DeleteDC(mem)
            raise RuntimeError("no memory to copy the screen into")
        old = gdi32.SelectObject(mem, bmp)
        try:
            # SRCCOPY | CAPTUREBLT: layered windows are copied as well.
            if not gdi32.BitBlt(mem, 0, 0, w, h, screen, rect.left, rect.top,
                                0x00CC0020 | 0x40000000):
                raise RuntimeError("the screen could not be copied")
            raw = _read_bitmap(api, mem, bmp, w, h)
        finally:
            gdi32.SelectObject(mem, old)
            gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(mem)
    finally:
        user32.ReleaseDC(None, screen)
    return _bgra_to_rgb(raw, w, h)


def grab_window(hwnd) -> np.ndarray:
    """The window's picture as an RGB array. Raises RuntimeError on failure.

    Nothing is activated or raised, so the keyboard focus stays put."""
    if sys.platform != "win32":
        raise RuntimeError("reading a window works on Windows only")
    api = _win32()
    if not api["user32"].IsWindow(hwnd):
        raise RuntimeError("the window is closed")
    if api["user32"].IsIconic(hwnd):
        raise RuntimeError("the window is minimised")
    img = _print_window(hwnd)
    if img.size and int(img.max()) - int(img.min()) <= 2:
        # Drawn as one flat colour: a GPU-drawn program. Copy it off the screen.
        img = _copy_screen(hwnd)
    return img


def read_window(hwnd, frame_w: "int | None" = None, frame_h: "int | None" = None,
                area: "tuple | None" = None) -> WindowRead:
    """Photograph the window and read it. Raises nothing."""
    try:
        img = grab_window(hwnd)
    except Exception as exc:
        return WindowRead(None, None, None, None,
                          f"The window could not be read: {exc}.")
    if area is not None:
        h, w = img.shape[:2]
        x0, y0, x1, y1 = area
        if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
            area = None
    return read_image(img, frame_w, frame_h, area)
