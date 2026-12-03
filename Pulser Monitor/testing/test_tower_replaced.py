"""The 3D tower (Run graph) of an array with a replaced pulser — dead, then lit again —
must draw and save as a picture.

Its floor cell is hatched. Drawn with facecolors="none", matplotlib 3.10 could not
project that collection at all ("not enough values to unpack (expected 5, got 0)"), so
every array with a replaced pulser lost its run picture in Export all (DA1, DA3, DA4 and
All on 26 Nov 2026; DA2 had no replacement and saved).

Offscreen — nothing on screen, the keyboard focus is never taken.

    python testing/test_tower_replaced.py
"""
import io
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
OUT = HERE / "gui_out" / "tower_replaced"
OUT.mkdir(parents=True, exist_ok=True)
os.environ["PULSER_MONITOR_SECTIONS_FILE"] = str(OUT / "sections.json")
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import test_pulser as tp  # noqa: E402
import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
failures = []


def check(label, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {label}{(' - ' + detail) if detail else ''}")
    if not cond:
        failures.append(label)


rois = tp.load_rois()
ref = pm._load_as_float32_gray(pm._bundled_ref(tp.CAM, "allgood"))
for r in rois:
    t, _g, c = pm._tile_floor_contrast(ref, r.x, r.y, r.w, r.h)
    r.ref_brightness, r.ref_contrast = t, c
samples = tp.build(rois, ref, [(20, "ok", None), (1, "dark", ["C4"]), (20, "ok", None)],
                   np.random.default_rng(3))
an = pm.analyze_camera(rois, samples, pm.AnalysisParams())

# One pulser dead in the middle of the day and lit again before its end: replaced.
st = an.stats[0]
mid = samples[len(samples) // 3].ts_ns
st.is_dead = True
st.dead_since_ns = mid
st.dead_until_ns = samples[2 * len(samples) // 3].ts_ns
st.dead_spans = [(st.dead_since_ns, st.dead_until_ns)]
check("the pulser counts as replaced", st.was_replaced)

print("\nRun graph tower with a replaced pulser")
page = pm._RunGraphTab()
page.resize(1200, 800)
pm._RunGraphTab._view = "3d"
err = ""
try:
    page.update_data(list(samples), list(rois), an, 0.7, 0.4, cam_key=tp.CAM)
    page._canvas.draw()
except Exception as exc:
    err = repr(exc)
check("tower drawn on screen", not err, err)
err = ""
try:
    page._fig.savefig(str(OUT / "tower.png"), dpi=100, bbox_inches="tight")
    page._fig.savefig(io.BytesIO(), dpi=150, bbox_inches="tight")
except Exception as exc:
    err = repr(exc)
check("tower saved as a picture (as Export all does)", not err, err)
check("picture written", (OUT / "tower.png").exists()
      and (OUT / "tower.png").stat().st_size > 10_000)

print(f"\n{'ALL PASS' if not failures else f'{len(failures)} FAILED: {failures}'}")
sys.exit(1 if failures else 0)
