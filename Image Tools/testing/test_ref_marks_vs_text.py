"""Yellow reference marks are read; text written on the camera picture is not.

Camera programs write labels on the picture (camera name, time stamp,
position read-outs), usually at the bottom and often in the same yellow or
white as the reference marks. This builds camera-window pictures with REAL
font text (Arial through PIL, anti-aliased like a real program draws it) and
checks with is_window_read.py (no Qt, no window opened) that:

* a yellow rectangle, circle, cross and cross-in-circle are found, each with
  its kind and position (within 1 % of the picture);
* text lines in white and yellow, small and large, on the bare picture, on a
  dark bar, underlined, with "O", "0" and "+" in them, give no mark at all;
* text under the picture (outside it) gives no mark either;
* marks and text together: only the marks.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import is_window_read as W        # noqa: E402

FAILURES: "list[str]" = []
YELLOW = (255, 230, 0)
PURE_YELLOW = (255, 255, 0)
WHITE = (255, 255, 255)
FONT_PATHS = (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\consola.ttf",
              r"C:\Windows\Fonts\segoeui.ttf")

LINES = (
    "C03-081 PCW3_NF   2026-12-02 14:33:12.123",
    "OM1 X +0.25 mm  Y -1.30 mm  O 00 0O",
    "Exposure 1000 us   Gain 0 dB   + REF +",
    "TOTAL POWER 1234.5   FWHM 0.80 x 0.95",
)


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def font(size: int, which: int = 0):
    return ImageFont.truetype(FONT_PATHS[which], size)


def base(pic=600, xy=(40, 60), win=(900, 760)):
    """A camera window: title bar, grey ground, a dark noisy picture."""
    ww, wh = win
    img = np.empty((wh, ww, 3), np.uint8)
    img[:] = (240, 240, 240)
    img[0:30, :] = (60, 90, 160)
    rng = np.random.default_rng(5)
    px, py = xy
    img[py:py + pic, px:px + pic] = rng.integers(0, 40, (pic, pic, 3)).astype(np.uint8)
    return img, (px, py, px + pic, py + pic)


def to_pil(img):
    return Image.fromarray(img)


def back(pim, img):
    img[:] = np.asarray(pim)


def write(img, xy, text, colour, size, which=0, underline=False, bar=None):
    pim = to_pil(img)
    d = ImageDraw.Draw(pim)
    f = font(size, which)
    if bar is not None:
        l, t, r, b = d.textbbox(xy, text, font=f)
        d.rectangle((l - 4, t - 3, r + 4, b + 3), fill=bar)
    d.text(xy, text, fill=colour, font=f)
    if underline:
        l, t, r, b = d.textbbox(xy, text, font=f)
        d.line((l, b + 2, r, b + 2), fill=colour, width=max(1, size // 14))
    back(pim, img)


def text_block(img, area, colour, size, which=0, bar=None, underline=False):
    """Four label lines at the bottom of the picture."""
    x0, y0, x1, y1 = area
    y = y1 - 8 - len(LINES) * int(size * 1.35)
    for line in LINES:
        write(img, (x0 + 8, y), line, colour, size, which, underline, bar)
        y += int(size * 1.35)


def mark_rect(img, area, fr, col, width=2):
    x0, y0, x1, y1 = area
    w = x1 - x0
    pim = to_pil(img)
    d = ImageDraw.Draw(pim)
    d.rectangle(tuple(x0 + v * w if i % 2 == 0 else y0 + v * w for i, v in enumerate(fr)),
                outline=col, width=width)
    back(pim, img)


def mark_circle(img, area, cx, cy, rad, col, width=2):
    x0, y0, x1, y1 = area
    w = x1 - x0
    pim = to_pil(img)
    d = ImageDraw.Draw(pim)
    d.ellipse((x0 + (cx - rad) * w, y0 + (cy - rad) * w,
               x0 + (cx + rad) * w, y0 + (cy + rad) * w), outline=col, width=width)
    back(pim, img)


def mark_cross(img, area, cx, cy, arm, col, width=2):
    x0, y0, x1, y1 = area
    w = x1 - x0
    pim = to_pil(img)
    d = ImageDraw.Draw(pim)
    X, Y = x0 + cx * w, y0 + cy * w
    a = arm * w
    d.line((X - a, Y, X + a, Y), fill=col, width=width)
    d.line((X, Y - a, X, Y + a), fill=col, width=width)
    back(pim, img)


def near(a, b, tol=0.01):
    return a is not None and all(abs(x - y) <= tol for x, y in zip(a, b))


def desc(shapes):
    return str([(s["kind"], s["colour"],
                 tuple(round(v, 3) for v in s["fractions"])) for s in shapes])


def text_only_cases():
    print("text only — nothing may be found")
    cases = []
    for size in (11, 14, 18, 24, 30, 36, 44):
        for colour, cname in ((YELLOW, "yellow"), (PURE_YELLOW, "pure yellow"),
                              (WHITE, "white")):
            cases.append((f"{cname} {size}px", dict(colour=colour, size=size)))
    cases += [
        ("yellow 24px on a dark bar", dict(colour=YELLOW, size=24, bar=(30, 30, 30))),
        ("white 18px on a dark bar", dict(colour=WHITE, size=18, bar=(20, 20, 20))),
        ("yellow 24px underlined", dict(colour=YELLOW, size=24, underline=True)),
        ("white 30px underlined", dict(colour=WHITE, size=30, underline=True)),
        ("yellow 20px Consolas", dict(colour=YELLOW, size=20, which=1)),
        ("yellow 28px Segoe UI", dict(colour=YELLOW, size=28, which=2)),
    ]
    for name, kw in cases:
        img, area = base()
        text_block(img, area, **kw)
        res = W.read_image(img, 600, 600, area=area)
        check(name, not res.shapes, desc(res.shapes))

    print("text under the picture (outside it)")
    img, area = base()
    x0, y0, x1, y1 = area
    for i, line in enumerate(LINES):
        write(img, (x0, y1 + 8 + i * 22), line, (0, 0, 0), 16)
    res = W.read_image(img, 600, 600)
    check("no mark from text under the picture", not res.shapes, desc(res.shapes))


def yellow_mark_cases():
    print("yellow marks — every one found")
    for col, cname in ((YELLOW, "yellow"), (PURE_YELLOW, "pure yellow")):
        for width in (1, 2, 3):
            img, area = base()
            mark_rect(img, area, (0.08, 0.08, 0.40, 0.33), col, width)
            mark_circle(img, area, 0.70, 0.25, 0.15, col, width)
            mark_cross(img, area, 0.25, 0.55, 0.10, col, width)
            res = W.read_image(img, 600, 600, area=area)
            sq = [s for s in res.shapes if s["kind"] == "square"]
            ci = [s for s in res.shapes if s["kind"] == "circle"]
            cr = [s for s in res.shapes if s["kind"] == "cross"]
            tag = f"{cname}, line {width}px"
            check(f"{tag}: three marks", len(res.shapes) == 3, desc(res.shapes))
            check(f"{tag}: rectangle", bool(sq) and near(sq[0]["fractions"],
                                                         (0.08, 0.08, 0.40, 0.33)),
                  desc(sq))
            check(f"{tag}: circle", bool(ci) and near(ci[0]["fractions"],
                                                      (0.55, 0.10, 0.85, 0.40)),
                  desc(ci))
            check(f"{tag}: cross centre", bool(cr) and near(cr[0]["centre_fraction"],
                                                            (0.25, 0.55)),
                  str(cr[0]["centre_fraction"] if cr else None))

    print("yellow cross inside a yellow circle")
    img, area = base()
    mark_cross(img, area, 0.5, 0.45, 0.22, YELLOW)
    mark_circle(img, area, 0.5, 0.45, 0.12, YELLOW)
    res = W.read_image(img, 600, 600, area=area)
    ks = sorted(s["kind"] for s in res.shapes)
    check("cross and circle", ks == ["circle", "cross"], desc(res.shapes))


def mixed_cases():
    print("marks and text together — only the marks")
    for size, colour in ((14, YELLOW), (24, YELLOW), (30, WHITE), (36, YELLOW),
                         (44, WHITE)):
        img, area = base()
        mark_rect(img, area, (0.08, 0.08, 0.40, 0.33), YELLOW)
        mark_circle(img, area, 0.70, 0.25, 0.15, YELLOW)
        mark_cross(img, area, 0.50, 0.50, 0.08, YELLOW)
        text_block(img, area, colour, size)
        # A short label next to a mark, as camera programs write them.
        x0, y0, _x1, _y1 = area
        write(img, (x0 + int(0.42 * 600), y0 + int(0.08 * 600)), "REF 1", colour, size)
        res = W.read_image(img, 600, 600, area=area)
        ks = sorted(s["kind"] for s in res.shapes)
        check(f"text {size}px: exactly the three marks",
              ks == ["circle", "cross", "square"], desc(res.shapes))


def main():
    yellow_mark_cases()
    text_only_cases()
    mixed_cases()
    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)}")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    print("ALL PASSED")


if __name__ == "__main__":
    main()
