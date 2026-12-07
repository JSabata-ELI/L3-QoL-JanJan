"""Save writes EVERY frame on the wall, split the way the Save window asks.

The user (29.10.2026): with 8 days searched, "one file, every picture" saved what
fit on screen — 4 cameras. And the window of check boxes said nothing about what
would come out. The window now offers exactly four splits, each for PDF, PNG and
JPEG, and shows every file before it is written:

  * camera by camera, day by day        8 cameras x 8 days -> 64 files
  * camera by camera, all days together                     ->  8 files of 8
  * everything in one file                                  ->  1 file (8 x 8)
  * day by day, all cameras together                        ->  8 files of 8

Pinned here:

  * `_frames_on_the_wall` collects every frame of every tab once (the camera tabs
    and Day by day hold the same frames), never only what is on screen;
  * the four splits give 64 / 8 / 1 / 8 files, as PNG, JPEG and PDF;
  * PDF: one file with a page per file-to-be, or a PDF each;
  * "everything in one file" lays out cameras in rows and days in columns — all
    eight across, not four;
  * the PV strip adds a white band under every picture;
  * a mark and a rotation given to a frame on the wall are in the saved picture;
  * the Save window lists the counts and draws a preview.

Offscreen, frames written to a temp folder, no share and no archiver.
"""
import re
import shutil
import sys
import tempfile
import time
import types
from datetime import date, datetime, timedelta
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder

FAILURES: "list[str]" = []

N_CAMS, N_DAYS = 8, 8
DAY0 = date(2026, 9, 1)
FRAME_W, FRAME_H = 64, 48
SENSOR_MAX = 4095


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def ns_at(day: date, hour: int) -> int:
    from zoneinfo import ZoneInfo
    return int(datetime(day.year, day.month, day.day, hour,
                        tzinfo=ZoneInfo("Europe/Prague")).timestamp() * 1e9)


def write_frame(path: Path, w: int = FRAME_W, h: int = FRAME_H) -> Path:
    import numpy as np
    from PIL import Image as PilImage, PngImagePlugin
    arr = np.zeros((h, w), dtype=np.uint16)
    arr[h // 4: 3 * h // 4, w // 4: 3 * w // 4] = 32768
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = PngImagePlugin.PngInfo()
    meta.add_text("MaxValue", str(SENSOR_MAX))
    PilImage.fromarray(arr).save(str(path), pnginfo=meta)
    return path


class FakeWall:
    def __init__(self, cells):
        self._cells = list(cells)

    def cells(self):
        return list(self._cells)


def build_cells(root: Path) -> list:
    cells = []
    for d in range(N_DAYS):
        day = DAY0 + timedelta(days=d)
        ts = ns_at(day, 10)
        for c in range(N_CAMS):
            cam = f"C03-{c:03d}-CAM{c}"
            folder = f"{cam}-_-IMG"
            p = write_frame(root / folder / f"{folder}_-_{ts + c}.png")
            cells.append({"path": p, "cam": cam, "cam_folder": folder, "day": day,
                          "ts_ns": ts + c, "pick": None, "status": "found"})
    return cells


def frames_of(m, cells) -> list:
    walls = [FakeWall([c for c in cells if c["cam"] == cam])
             for cam in sorted({c["cam"] for c in cells})]
    walls.append(FakeWall(cells))
    stub = types.SimpleNamespace(_all_walls=lambda: list(walls), _wall=walls[-1])
    stub._frames_on_the_wall = m.ImageFinderWidget._frames_on_the_wall.__get__(stub)
    return stub._frames_on_the_wall()


def snapshot(m, pv: bool = False, adj=None, ov=None) -> dict:
    from PySide6.QtGui import QColor
    return {"raw": {}, "adj": adj or {}, "ov": ov or {},
            "colors": {"circle": QColor(255, 255, 0), "square": QColor(0, 200, 255),
                       "cross": QColor(0, 255, 0)},
            "disp": {"grad": "Grayscale", "auto": 0, "gamma": None, "contrast": 0,
                     "offset": 0, "auto_pair": None},
            "pv_cols": ["SBW4"] if pv else [], "pv_cache": {},
            "pv_text": lambda path, cols, allow_network=False: "SBW4: 12.3 J"}


def files_in(folder: Path) -> list:
    return sorted(p for p in folder.rglob("*") if p.is_file())


def pdf_pages(path: Path) -> int:
    data = path.read_bytes()
    return len(re.findall(rb"/Type\s*/Page[^s]", data))


def main() -> int:
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage
    app = QApplication.instance() or QApplication(sys.argv)
    tmp = Path(tempfile.mkdtemp(prefix="if_save_"))
    try:
        cells = build_cells(tmp / "archive")

        print("\n=== every frame on the wall, once ===")
        frames = frames_of(m, cells)
        check("all 64 frames, every tab, none twice", len(frames) == 64,
              str(len(frames)))
        blank = cells + [{"path": None, "cam": "C03-999-NONE", "day": DAY0,
                          "ts_ns": None, "pick": None, "status": "no_frame"}]
        check("a tile with no frame is left out", len(frames_of(m, blank)) == 64)

        print("\n=== the four splits ===")
        want = {"each": 64, "cam": 8, "all": 1, "day": 8}
        for mode, n in want.items():
            g = m._save_groups(frames, mode)
            check(f"{mode}: {n} file(s)", len(g) == n, str(len(g)))
            check(f"{mode}: every frame in exactly one file",
                  sorted(str(f['path']) for gg in g for f in gg["frames"])
                  == sorted(str(f['path']) for f in frames))
        cam_groups = m._save_groups(frames, "cam")
        check("camera file = one camera, all its days",
              all(len({f["cam"] for f in g["frames"]}) == 1 and len(g["frames"]) == 8
                  for g in cam_groups))
        day_groups = m._save_groups(frames, "day")
        check("day file = one day, every camera",
              all(len({str(f["day"]) for f in g["frames"]}) == 1
                  and len({f["cam"] for f in g["frames"]}) == 8 for g in day_groups))

        print("\n=== written: PNG, JPEG, PDF ===")
        snap = snapshot(m)
        for mode, n in want.items():
            groups = m._save_groups(frames, mode)
            one = len(groups) == 1
            dest = tmp / f"png_{mode}" / ("all.png" if one else "")
            written, failed = [], []
            m._save_write(groups, snap, "png", one, dest, False, written, failed)
            got = files_in(tmp / f"png_{mode}")
            check(f"PNG {mode}: {n} file(s) on disk", len(got) == n and not failed,
                  f"{len(got)} files, failed {failed[:2]}")
        groups = m._save_groups(frames, "cam")
        written, failed = [], []
        m._save_write(groups, snap, "jpeg", False, tmp / "jpg", False, written, failed)
        jpgs = files_in(tmp / "jpg")
        check("JPEG: 8 .jpg files that open",
              len(jpgs) == 8 and all(p.suffix == ".jpg" and not QImage(str(p)).isNull()
                                     for p in jpgs), str([p.name for p in jpgs][:3]))
        groups = m._save_groups(frames, "day")
        written, failed = [], []
        m._save_write(groups, snap, "pdf", True, tmp / "pdf1" / "days.pdf", False,
                      written, failed)
        pdf = tmp / "pdf1" / "days.pdf"
        check("PDF, one file: a page per day", pdf.exists() and pdf_pages(pdf) == 8,
              f"{pdf_pages(pdf) if pdf.exists() else 'missing'} pages")
        written, failed = [], []
        m._save_write(groups, snap, "pdf", False, tmp / "pdfs", False, written, failed)
        pdfs = files_in(tmp / "pdfs")
        check("PDF, one each: 8 PDFs of one page",
              len(pdfs) == 8 and all(pdf_pages(p) == 1 for p in pdfs),
              str(len(pdfs)))

        print("\n=== everything in one file: 8 across, 8 down ===")
        g_all = m._save_groups(frames, "all")[0]
        cells_rc = m._save_grid(g_all["frames"])
        rows = max(r for r, _c, _f in cells_rc) + 1
        cols = max(c for _r, c, _f in cells_rc) + 1
        check("a row per camera, a column per day", (rows, cols) == (8, 8),
              f"{rows} x {cols}")
        check("each row is one camera",
              all(len({f["cam"] for r2, _c, f in cells_rc if r2 == r}) == 1
                  for r in range(rows)))
        img = m._save_compose(g_all, snap, False)
        check("the picture is wider than four frames", img.width() > 7 * FRAME_W,
              f"{img.width()} px for {FRAME_W} px frames")

        print("\n=== the PV strip ===")
        one = m._save_groups(frames, "each")[0]
        a = m._save_compose(one, snapshot(m, pv=False), False)
        b = m._save_compose(one, snapshot(m, pv=True), True)
        check("the PV strip makes the picture taller", b.height() > a.height(),
              f"{a.height()} -> {b.height()}")
        band_y = b.height() - 8 - 3          # inside the strip, above the 8 px margin
        px = b.pixelColor(12, band_y)        # its left end, clear of the text
        check("and it is white", px.red() > 240 and px.green() > 240 and px.blue() > 240,
              px.name())

        print("\n=== marks and rotation from the wall are in the file ===")
        big = write_frame(tmp / "big" / "C03-500-BIG-_-IMG" /
                          f"C03-500-BIG-_-IMG_-_{ns_at(DAY0, 11)}.png", 400, 200)
        fb = {"path": big, "cam": "C03-500-BIG", "day": DAY0,
              "ts_ns": ns_at(DAY0, 11), "pick": None}
        g = {"title": "", "name": "big", "frames": [fb]}
        plain = m._save_compose(g, snapshot(m), False)
        ov = {big: {"cross": [{"id": 1, "x": 0.1, "y": 0.1}], "circle": [],
                    "square": []}}
        marked = m._save_compose(g, snapshot(m, ov=ov), False)
        diff = sum(1 for y in range(0, plain.height(), 2) for x in range(0, plain.width(), 2)
                   if plain.pixelColor(x, y) != marked.pixelColor(x, y))
        green = any(marked.pixelColor(x, y).green() > 200 and marked.pixelColor(x, y).red() < 80
                    for y in range(marked.height()) for x in range(marked.width() // 3))
        check("the cross is drawn on the saved picture", diff > 0 and green,
              f"{diff} pixels differ")
        turned = m._save_compose(g, snapshot(m, adj={big: {"rot": 90}}), False)
        im_p = m._save_frame_image(fb, snapshot(m))
        im_t = m._save_frame_image(fb, snapshot(m, adj={big: {"rot": 90}}))
        check("a frame turned 90° on the wall is saved turned",
              (im_p.width(), im_p.height()) == (400, 200)
              and (im_t.width(), im_t.height()) == (200, 400),
              f"{im_p.width()}x{im_p.height()} -> {im_t.width()}x{im_t.height()}")

        print("\n=== the Save window ===")
        dlg = m._SaveWindow(frames, snapshot(m, pv=True), True)
        labels = {k: b.text() for k, b in dlg._mode_btns.items()}
        check("each split says how many, named by the format",
              "64 PNGs" in labels["each"] and "8 PNGs" in labels["cam"]
              and "1 PNG" in labels["all"] and "8 PNGs" in labels["day"],
              str(labels))
        from PySide6.QtWidgets import QAbstractButton, QLabel
        texts = [b.text() for b in dlg.findChildren(QAbstractButton)] + \
                [lb.text() for lb in dlg.findChildren(QLabel)] + \
                [w.toolTip() for w in dlg.findChildren(QAbstractButton)]
        bad = [t for t in texts if re.search(r"\b(files?|pictures?)\b", t, re.I)]
        check("the window never says 'file' or 'picture'", not bad, repr(bad))
        check("PNG, JPEG and PDF offered", set(dlg._fmt_btns) == {"png", "jpeg", "pdf"})
        dlg._fmt_btns["pdf"].setChecked(True)
        dlg._mode_btns["day"].setChecked(True)
        check("PDF asks one PDF or one each", not dlg._pdf_box.isHidden())
        check("with one PDF the count is pages",
              "8 pages in one PDF" in dlg._mode_btns["day"].text(),
              dlg._mode_btns["day"].text())
        t_end = time.monotonic() + 20
        while dlg._prev.pixmap().isNull() and time.monotonic() < t_end:
            app.processEvents()
            time.sleep(0.02)
        check("a preview is drawn", not dlg._prev.pixmap().isNull())
        check("it says which file it shows", "1 of 8" in dlg._nav_lbl.text(),
              dlg._nav_lbl.text())
        dlg._step(+1)
        check("◀ ▶ step through the files", "2 of 8" in dlg._nav_lbl.text(),
              dlg._nav_lbl.text())
        o = dlg.result_options()
        check("the answers come back", o == {"mode": "day", "format": "pdf",
                                             "pdf_one": True, "pv": True,
                                             "layout": "rows", "per_row": 0}, str(o))
        dlg.reject()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}):")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
