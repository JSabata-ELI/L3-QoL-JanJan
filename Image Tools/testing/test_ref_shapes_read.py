"""Reference marks of every shape and colour are read off the camera window.

Synthetic window pictures stand in for the camera program (is_window_read.py,
no Qt, no window opened). What this checks:

* a yellow square, a yellow circle, a green cross and a white square drawn on
  one picture are ALL found, each with its kind, its colour and its position
  (within 1 % of the picture);
* a crosshair running across the whole picture is a cross, centred where the
  lines meet (not in the middle of the picture);
* a circle drawn round a cross in the same colour gives both;
* a filled saturated beam spot and a false-colour gradient are not marks;
* the old one-white-frame read still gives the same `fractions`.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import is_window_read as W        # noqa: E402

FAILURES: "list[str]" = []
YELLOW = (255, 230, 0)
GREEN = (0, 230, 60)
WHITE = (255, 255, 255)


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def base(pic=600, xy=(40, 60), win=(900, 720)):
    ww, wh = win
    img = np.empty((wh, ww, 3), np.uint8)
    img[:] = (240, 240, 240)
    img[0:30, :] = (60, 90, 160)
    img[wh - 22:, :] = (210, 210, 210)
    rng = np.random.default_rng(2)
    px, py = xy
    p = rng.integers(0, 40, (pic, pic, 3)).astype(np.uint8)
    img[py:py + pic, px:px + pic] = p
    return img, (px, py, px + pic, py + pic)


def draw_rect(img, area, fr, col, line=2):
    x0, y0, x1, y1 = area
    w = x1 - x0
    l, t, r, b = (int(round(v * w)) for v in fr)
    sub = img[y0:y1, x0:x1]
    sub[t:t + line, l:r + line] = col
    sub[b:b + line, l:r + line] = col
    sub[t:b + line, l:l + line] = col
    sub[t:b + line, r:r + line] = col


def draw_circle(img, area, cx, cy, rad, col, line=2):
    x0, y0, x1, y1 = area
    w = x1 - x0
    sub = img[y0:y1, x0:x1]
    yy, xx = np.mgrid[0:sub.shape[0], 0:sub.shape[1]]
    d = np.sqrt((xx - cx * w) ** 2 + (yy - cy * w) ** 2)
    sub[(d >= rad * w - line / 2) & (d <= rad * w + line / 2)] = col


def draw_cross(img, area, cx, cy, arm, col, line=2):
    x0, y0, x1, y1 = area
    w = x1 - x0
    sub = img[y0:y1, x0:x1]
    X, Y = int(round(cx * w)), int(round(cy * w))
    a = int(round(arm * w)) if arm else 10 ** 6
    sub[Y:Y + line, max(0, X - a):X + a] = col
    sub[max(0, Y - a):Y + a, X:X + line] = col


def find(shapes, kind, colour_hint):
    for s in shapes:
        if s["kind"] == kind and s["colour"].lower().startswith(colour_hint):
            return s
    return None


def near(a, b, tol=0.01):
    return a is not None and all(abs(x - y) <= tol for x, y in zip(a, b))


def main():
    print("mixed marks")
    img, area = base()
    draw_rect(img, area, (0.10, 0.10, 0.40, 0.35), YELLOW)
    draw_circle(img, area, 0.70, 0.30, 0.15, YELLOW)
    draw_cross(img, area, 0.30, 0.70, 0.08, GREEN)
    draw_rect(img, area, (0.55, 0.60, 0.90, 0.90), WHITE, line=1)
    res = W.read_image(img, 600, 600, area=area)
    kinds = sorted((s["kind"], s["colour"]) for s in res.shapes)
    check("four marks found", len(res.shapes) == 4, str(kinds))
    sq = find(res.shapes, "square", "#ff")
    ys = [s for s in res.shapes if s["kind"] == "square" and s["colour"] != "#ffffff"]
    check("yellow square", bool(ys) and near(ys[0]["fractions"], (0.10, 0.10, 0.40, 0.35)),
          str(ys[0]["fractions"] if ys else None))
    check("yellow square keeps its colour",
          bool(ys) and ys[0]["colour"].startswith("#ff") and ys[0]["colour"][5:] < "40",
          ys[0]["colour"] if ys else "")
    circ = [s for s in res.shapes if s["kind"] == "circle"]
    check("yellow circle", bool(circ) and near(circ[0]["fractions"],
                                                (0.55, 0.15, 0.85, 0.45)),
          str(circ[0]["fractions"] if circ else None))
    cr = [s for s in res.shapes if s["kind"] == "cross"]
    check("green cross centre", bool(cr) and near(cr[0]["centre_fraction"], (0.30, 0.70)),
          str(cr[0]["centre_fraction"] if cr else None))
    check("green cross colour", bool(cr) and cr[0]["colour"][3:5] > "c0",
          cr[0]["colour"] if cr else "")
    ws = [s for s in res.shapes if s["kind"] == "square" and s["colour"] == "#ffffff"]
    check("white square", bool(ws) and near(ws[0]["fractions"], (0.55, 0.60, 0.90, 0.90)),
          str(ws[0]["fractions"] if ws else None))

    print("full-picture crosshair, off centre")
    img, area = base()
    draw_cross(img, area, 0.42, 0.58, 0, YELLOW)
    res = W.read_image(img, 600, 600, area=area)
    cr = [s for s in res.shapes if s["kind"] == "cross"]
    check("crosshair is a cross", len(cr) == 1, str([s["kind"] for s in res.shapes]))
    check("crossing point", bool(cr) and near(cr[0]["centre_fraction"], (0.42, 0.58)),
          str(cr[0]["centre_fraction"] if cr else None))

    print("circle round a cross, same colour")
    img, area = base()
    draw_cross(img, area, 0.5, 0.5, 0.25, YELLOW)
    draw_circle(img, area, 0.5, 0.5, 0.15, YELLOW)
    res = W.read_image(img, 600, 600, area=area)
    ks = sorted(s["kind"] for s in res.shapes)
    check("cross and circle", ks == ["circle", "cross"], str(ks))

    print("yellow frame cut by a white circle drawn over it, label just under it")
    img, area = base()
    draw_rect(img, area, (0.20, 0.20, 0.75, 0.75), YELLOW, line=1)
    draw_circle(img, area, 0.48, 0.48, 0.31, WHITE, line=1)   # crosses all 4 sides
    x0, y0, x1, y1 = area
    sub = img[y0:y1, x0:x1]
    # "Centroid Range"-like label 5 px under the bottom line: a row of letters.
    for i in range(8):
        lx = 120 + i * 9
        sub[456:464, lx:lx + 6] = YELLOW
        sub[458:462, lx + 2:lx + 4] = (20, 0, 0)
    res = W.read_image(img, 600, 600, area=area)
    ys = [s for s in res.shapes if s["kind"] == "square" and s["colour"] != "#ffffff"]
    check("cut yellow frame found", len(ys) == 1 and near(ys[0]["fractions"],
                                                          (0.20, 0.20, 0.75, 0.75)),
          str([(s["kind"], s["colour"], s["fractions"]) for s in res.shapes]))
    check("white circle found too", any(s["kind"] == "circle" for s in res.shapes))

    print("every mark: two frames, a circle, three crosses")
    img, area = base()
    draw_rect(img, area, (0.05, 0.05, 0.35, 0.30), YELLOW)
    draw_rect(img, area, (0.55, 0.05, 0.95, 0.35), WHITE, line=1)
    draw_circle(img, area, 0.25, 0.60, 0.12, GREEN)
    draw_cross(img, area, 0.60, 0.55, 0.06, YELLOW)
    draw_cross(img, area, 0.80, 0.70, 0.06, YELLOW)
    draw_cross(img, area, 0.60, 0.85, 0.06, WHITE)
    res = W.read_image(img, 600, 600, area=area)
    ks = sorted(s["kind"] for s in res.shapes)
    check("all six found", ks == ["circle", "cross", "cross", "cross", "square", "square"],
          str(ks))

    print("small beam-centre cross (7 and 10 px) inside a circle")
    for size in (7, 10):
        img, area = base()
        draw_circle(img, area, 0.5, 0.5, 0.25, WHITE, line=1)
        x0, y0, x1, y1 = area
        sub = img[y0:y1, x0:x1]
        c = 300 + 30            # off the middle of the picture on purpose
        hlf = size // 2
        sub[c, c - hlf:c - hlf + size] = WHITE
        sub[c - hlf:c - hlf + size, c] = WHITE
        res = W.read_image(img, 600, 600, area=area)
        cr = [s for s in res.shapes if s["kind"] == "cross"]
        check(f"{size} px cross found", len(cr) == 1
              and near(cr[0]["centre_fraction"], (c / 600, c / 600), 0.004),
              str([(s["kind"], s.get("centre_fraction")) for s in res.shapes]))
        check(f"{size} px: circle kept", any(s["kind"] == "circle" for s in res.shapes))

    print("not marks")
    img, area = base()
    x0, y0, x1, y1 = area
    sub = img[y0:y1, x0:x1]
    yy, xx = np.mgrid[0:600, 0:600]
    d = np.sqrt((xx - 300) ** 2 + (yy - 300) ** 2)
    # A false-colour beam: red core, yellow, green, cyan, blue rings, smooth.
    t = np.clip(1.0 - d / 200.0, 0, 1)
    sub[..., 0] = np.where(d < 200, np.clip(255 * (t * 2 - 0.6), 0, 255), sub[..., 0])
    sub[..., 1] = np.where(d < 200, np.clip(255 * (1 - abs(t - 0.5) * 2), 0, 255), sub[..., 1])
    sub[..., 2] = np.where(d < 200, np.clip(255 * (0.8 - t * 2), 0, 255), sub[..., 2])
    sub[(xx - 450) ** 2 + (yy - 120) ** 2 <= 40 ** 2] = YELLOW     # filled spot
    res = W.read_image(img, 600, 600, area=area)
    check("palette and spot give nothing", not res.shapes,
          str([(s["kind"], s["colour"]) for s in res.shapes]))

    print("old white frame")
    img, area = base()
    draw_rect(img, area, (0.336, 0.162, 0.848, 0.668), WHITE, line=1)
    res = W.read_image(img, 600, 600, area=area)
    check("fractions as before", near(res.fractions, (0.336, 0.162, 0.848, 0.668), 0.005),
          str(res.fractions))
    check("one mark", len(res.shapes) == 1, str(len(res.shapes)))

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)}")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    print("ALL PASSED")


if __name__ == "__main__":
    main()
