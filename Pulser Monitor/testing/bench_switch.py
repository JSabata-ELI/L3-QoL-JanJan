"""What switching DA1–DA4 costs, before and after the pages are drawn ahead.

Loads pickles written by bench_day.py (no share, no archiver), puts them into a hidden
window (QT_QPA_PLATFORM=minimal:enable_fonts, nothing on screen, the keyboard focus is
never taken) and times: the first array's pages, drawing every other array's pages ahead
(`_prebuild_next`, run here to the end), then each switch.

    python testing/bench_switch.py --day %TEMP%/pulser_bench/2026-10-23 --rates \
        --tab _stats_stack [--why] [--profile]

--rates lets the repetition rate arrive after the pages are drawn ahead (as in a real scan,
where it used to throw the drawn pages away); --tab puts a tab in front; --why logs every
graph draw during the switches, with who asked for it. Each switch lists where its time
went; the tabs are then clicked through once.
"""
import argparse
import os
import pickle
import sys
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", required=True)
    ap.add_argument("--rates", action="store_true",
                    help="let the repetition rate arrive after the pages are drawn ahead")
    ap.add_argument("--profile", action="store_true", help="profile the switches")
    ap.add_argument("--why", action="store_true", help="log graph resizes during switches")
    ap.add_argument("--tab", default="",
                    help="switch with this tab in front, e.g. _run_stack, _stats_stack")
    args = ap.parse_args()
    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)
    w = pm.PulserMonitorWidget()
    data = {}
    for pkl in sorted(Path(args.day).glob("*.pkl")):
        with open(pkl, "rb") as f:
            d = pickle.load(f)
        data[d["cam"]] = d
    # The pickles may come from an older version: the frames are re-analysed with this
    # one (no gate, no archiver), so every field the pages read is there.
    params = pm.AnalysisParams(gate_hours=False, gate_high_power=False,
                               gate_full_power=False, energy_guided=False,
                               size_guided=False)
    for k, d in data.items():
        t = time.perf_counter()
        d["analysis"] = pm.analyze_camera(list(d["rois"]), d["samples"], params,
                                          window_ns=(d["start_ns"], d["end_ns"]))
        print(f"{k}: {len(d['samples'])} frames re-analysed in "
              f"{time.perf_counter() - t:.1f}s")
    w._results_by_camera = {k: d["samples"] for k, d in data.items()}
    w._analysis_by_camera = {k: d["analysis"] for k, d in data.items()}
    for k, d in data.items():
        w._rois_by_camera[k] = list(d["rois"])
    w._scan_rois = {k: list(d["rois"]) for k, d in data.items()}
    w.resize(1600, 950)
    w.show()
    app.processEvents()

    # As at the end of a real scan: the results are shown, the other arrays are drawn
    # ahead from the event loop, then the repetition rate arrives from its thread.
    t = time.perf_counter()
    w._present_results()
    app.processEvents()
    print(f"results shown: {time.perf_counter() - t:.2f}s")
    t = time.perf_counter()
    while w._prebuild or getattr(w, "_prebuild_ticking", False):
        app.processEvents()
        time.sleep(0.01)
    print(f"other arrays drawn ahead: {time.perf_counter() - t:.2f}s")
    if args.rates:
        w._rate_gen = getattr(w, "_rate_gen", 0)
        t = time.perf_counter()
        w._on_rates_ready(w._rate_gen, {}, "repetition rate: (bench) none")
        app.processEvents()
        while w._prebuild or getattr(w, "_prebuild_ticking", False):
            app.processEvents()
            time.sleep(0.01)
        print(f"rate arrived, pages redrawn: {time.perf_counter() - t:.2f}s")
    # Where the time of a switch goes: wall time per step, painting included (cProfile
    # loses the frames that Qt calls back into).
    from collections import defaultdict
    from matplotlib.backends import backend_qtagg, backend_qt
    spent = defaultdict(float)
    switching = [False]

    def _timed(owner, name, label):
        orig = getattr(owner, name)

        def wrap(*a, **k):
            t0 = time.perf_counter()
            try:
                return orig(*a, **k)
            finally:
                spent[label] += time.perf_counter() - t0
        setattr(owner, name, wrap)

    _timed(backend_qtagg.FigureCanvasQTAgg, "paintEvent", "canvas paint")
    _timed(backend_qt.FigureCanvasQT, "resizeEvent", "canvas resize")
    _timed(backend_qtagg.FigureCanvasQTAgg, "draw", "canvas draw")
    if args.why:
        orig_resize = backend_qt.FigureCanvasQT.resizeEvent

        def resize_logged(self, ev):
            owner = self.parent()
            while owner is not None and not isinstance(
                    owner, (pm._StatsTab, pm._RatesTab, pm._RunGraphTab, pm._MapTab)):
                owner = owner.parent()
            print(f"    resize {type(owner).__name__}: {ev.oldSize().toTuple()} -> "
                  f"{ev.size().toTuple()} visible={self.isVisible()}")
            return orig_resize(self, ev)
        backend_qt.FigureCanvasQT.resizeEvent = resize_logged
        import traceback
        orig_draw = backend_qtagg.FigureCanvasQTAgg.draw

        def draw_logged(self, *a, **k):
            if switching[0]:
                owner = self.parent()
                while owner is not None and not isinstance(
                        owner, (pm._StatsTab, pm._RatesTab, pm._RunGraphTab, pm._MapTab)):
                    owner = owner.parent()
                where = [f"{fr.name}:{fr.lineno}" for fr in traceback.extract_stack()[-6:-1]]
                print(f"    draw {type(owner).__name__} {self.width()}x{self.height()} "
                      f"<- {' < '.join(reversed(where))}")
            return orig_draw(self, *a, **k)
        backend_qtagg.FigureCanvasQTAgg.draw = draw_logged
    _timed(w._tab_map, "update_data", "Map tab update")
    _timed(w._tab_map, "update_all", "Map tab update (All)")
    _timed(w._tab_all, "set_current_camera", "All-data table")
    for name in ("_stats_stack", "_rates_stack", "_run_stack"):
        stack = getattr(w, name)
        _timed(stack, "setCurrentWidget", f"{name} page shown")
    _timed(w, "_fill_da_page", "page drawn (not ahead)")

    if args.tab:
        w._tabs.setCurrentWidget(getattr(w, args.tab))
        app.processEvents()
        print(f"tab shown: {args.tab}")

    switching[0] = True
    prof = None
    if args.profile:
        import cProfile
        prof = cProfile.Profile()
        prof.enable()
    for _round in range(2):
        for k in list(data) + ([pm.ALL_KEY] if len(data) > 1 else []):
            t = time.perf_counter()
            w._result_cam_combo.setCurrentText(k)
            app.processEvents()
            print(f"switch to {k}: {time.perf_counter() - t:.2f}s   "
                  + ", ".join(f"{n} {v:.2f}" for n, v in sorted(spent.items())
                              if v >= 0.05))
            spent.clear()
    # A pause, as after a real click: what is drawn ahead on idle gets its turn.
    t_idle = time.perf_counter()
    while time.perf_counter() - t_idle < 1.5:
        app.processEvents()
        time.sleep(0.02)
    spent.clear()
    # And every tab once, as the operator clicks through them.
    if args.why:
        m = w._tab_map
        print(f"    map tab {m.size().toTuple()} split {m._split.sizes()} "
              f"ratio {m._split_ratio:.2f} split w {m._split.width()}")
    for i in range(w._tabs.count()):
        t = time.perf_counter()
        w._tabs.setCurrentIndex(i)
        app.processEvents()
        print(f"tab {w._tabs.tabText(i)!r}: {time.perf_counter() - t:.2f}s   "
              + ", ".join(f"{n} {v:.2f}" for n, v in sorted(spent.items())
                          if v >= 0.05))
        spent.clear()
        if args.why and i == 0:
            m = w._tab_map
            print(f"    map tab {m.size().toTuple()} split {m._split.sizes()} "
                  f"ratio {m._split_ratio:.2f}")
    if prof is not None:
        import pstats
        prof.disable()
        st = pstats.Stats(prof).sort_stats("cumulative")
        st.print_stats(r"main\.py", 25)
        st.print_stats(r"backend_qt|backend_agg\.py.*\(draw\)|figure\.py.*\(draw\)", 15)


if __name__ == "__main__":
    main()
