"""Render the images of one real blink with the two graphs under them (pulser brightness,
PTM1 per shot) — what the Map shows when a blink is clicked.

Reads the library (read only), the share (the event's few images) and the shot log /
archiver (PTM1). QT_QPA_PLATFORM=minimal:enable_fonts — nothing on screen.

    python testing/render_event_graphs.py 2026-10-22 PD1M1 A8 14:54:32
    python testing/render_event_graphs.py 2026-11-06 PD1M1 D3 11:13:21 --out C:\\Temp\\x
"""
import argparse
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ.setdefault("PULSER_MONITOR_LIBRARY_DIR", str(
    Path(os.environ.get("LOCALAPPDATA", "")) / "PulserMonitor" / "library"))

from PySide6.QtWidgets import QApplication  # noqa: E402

import main as pm  # noqa: E402
from probe_ptm1_day import analyse_day  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("day")
    ap.add_argument("cam")
    ap.add_argument("pulser")
    ap.add_argument("hms")
    ap.add_argument("--out", default=str(Path(tempfile.gettempdir()) / "pulser_event_graphs"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)
    data, lo, hi = analyse_day(args.day)
    res = pm._ptm1_job(data, lo, hi, Path(tempfile.gettempdir()) / "pm_ptm1_cache")
    for ev, chk in res["checks"]:
        ev.ptm1 = chk
    days = res["days"]
    pm._EvidencePanel.ptm1_fn = staticmethod(lambda c, t: pm._ptm1_around(days, c, t))
    a = data[args.cam]
    r = [s.name for s in a.stats].index(args.pulser)
    want = datetime.strptime(f"{args.day} {args.hms}", "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=pm.TZ_PRAGUE).timestamp() * 1e9
    evs = list(a.stats[r].events)
    i = min(range(len(evs)), key=lambda k: abs(evs[k].start_ns - want))
    lib = pm._library()
    got = lib.load_range([args.cam], lo, hi)
    rois = [pm.RoiDefinition.from_dict(x) for x in got["cams"][args.cam]["rois"]]
    samples = pm._samples_from_frames(got["cams"][args.cam]["frames"])
    p = pm._EvidencePanel()
    p.resize(1300, 900)
    p.set_context(args.cam, rois, a, samples, int(a.times_ns[-1]))
    p.show()
    p.show_event(r, evs, i)
    t0 = time.time()
    while time.time() - t0 < 30 and p._pending:
        app.processEvents()
        time.sleep(0.05)
    app.processEvents()
    p._scanvas.draw()
    app.processEvents()
    f = out / f"{args.day}_{args.cam}_{args.pulser}.png"
    p.grab().save(str(f))
    print(f)


if __name__ == "__main__":
    main()
