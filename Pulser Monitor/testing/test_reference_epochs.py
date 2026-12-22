"""
test_reference_epochs.py — reference levels by period (reference_epochs.json, 7 Dec 2026).

Checks:
  - the file beside the program loads: one period from 2026-12-01 (Prague midnight), four
    cameras; no December value for DA4 D3 (not lit in the photos); DA1 A1, DA2 A5, DA2 B7
    keep their own (dim but lit, since 10 Dec 2026);
  - factors: February / December per pulser, the missing ones the camera's median;
  - frames before 1 Dec are left alone, frames from 1 Dec on are rescaled;
  - a box redrawn since the photos: that pulser keeps the median factor; every box
    redrawn: the period is not applied at all;
  - end to end: the same lit array, its December frames brightened like the December
    photos, reads lit (no pulser "dark from start") and scores ~1.0 everywhere.
  - (8 Dec 2026, made-up periods, no files needed) pulsers read by brightness are rescaled
    too; two periods in a row each cover only their own frames; a run across midnight into
    a period shows no false blink; a period that cannot be used gives a warning (and
    `ref_used` / `ref_warning` on the result).

The checks on the real file need %APPDATA%\\PulserMonitor\\rois.json (the program's boxes);
on a PC without it they are skipped, the made-up ones still run.

Headless, no window. Run: python testing/test_reference_epochs.py
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402

import main as pm  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

FAILED = []
NS = 1_000_000_000


def check(name, ok, detail=""):
    print(("  ok    " if ok else "  FAIL  ") + name + (f" — {detail}" if detail else ""))
    if not ok:
        FAILED.append(name)


ROIS_FILE = Path(os.path.expandvars(r"%APPDATA%\PulserMonitor\rois.json"))


def rois_of(cam):
    d = json.loads(ROIS_FILE.read_text(encoding="utf-8"))
    return [pm.RoiDefinition.from_dict(r) for r in d["cameras"][cam]]


def ns(y, m, d, h=0):
    dt = datetime(y, m, d, h).replace(tzinfo=pm.TZ_PRAGUE)
    return int(dt.timestamp() * NS)


def test_file():
    print("file")
    eps = pm._ref_epochs()
    check("one period", len(eps) == 1, str(len(eps)))
    check("starts 1 Dec 2026 Prague midnight", eps[0]["from_ns"] == ns(2026, 12, 1))
    cams = eps[0]["cameras"]
    check("four cameras", sorted(cams) == ["PD1M1", "PD2M1", "PD3M1", "PD4M1"])
    check("PD4M1 D3: no December value", "D3" not in cams["PD4M1"]["ref_contrast"])
    # 10 Dec 2026: dim but lit in the photos -> they keep their own December value.
    for cam, name in (("PD1M1", "A1"), ("PD2M1", "A5"), ("PD2M1", "B7")):
        check(f"{cam} {name}: own December value (dim but lit)",
              name in cams[cam]["ref_contrast"])


def test_factors():
    print("factors")
    rois = rois_of("PD4M1")
    (a, f, _fb, _s), = pm._epoch_factors("PD4M1", rois)
    dec = pm._ref_epochs()[0]["cameras"]["PD4M1"]["ref_contrast"]
    names = [r.name for r in rois]
    j = names.index("E8")
    check("E8 = February / December", abs(f[j] - rois[j].ref_contrast / dec["E8"]) < 1e-9,
          f"{f[j]:.3f}")
    jd = names.index("D3")
    others = [rois[i].ref_contrast / dec[n] for i, n in enumerate(names) if n in dec]
    check("D3 = camera median", abs(f[jd] - np.median(others)) < 1e-9, f"{f[jd]:.3f}")

    moved = [pm.RoiDefinition.from_dict(r.to_dict()) for r in rois]
    moved[j].x += 3
    (_a, f2, _fb2, _s), = pm._epoch_factors("PD4M1", moved)
    others_no_e8 = [rois[i].ref_contrast / dec[n] for i, n in enumerate(names)
                    if n in dec and n != "E8"]
    check("E8 redrawn -> median of the rest", abs(f2[j] - np.median(others_no_e8)) < 1e-9)
    for r in moved:
        r.y += 5
    check("all redrawn -> period not applied", pm._epoch_factors("PD4M1", moved) == [])
    check("no camera -> nothing", pm._epoch_factors(None, rois) == [])


def test_apply():
    print("apply")
    rois = rois_of("PD4M1")
    (_a, f, _fb, _s), = pm._epoch_factors("PD4M1", rois)
    times = [ns(2026, 11, 30, 20), ns(2026, 11, 30, 23) + 59 * 60 * NS, ns(2026, 12, 1),
             ns(2026, 12, 5, 10)]
    cm = np.ones((4, len(rois)), dtype=np.float32)
    res = pm._apply_ref_epochs("PD4M1", rois, times, cm)
    note = res["note"]
    check("30 Nov untouched", np.allclose(cm[:2], 1.0))
    check("1 Dec 00:00 on rescaled", np.allclose(cm[2:], f[None, :].astype(np.float32)))
    check("note says the period", bool(note) and "2026-12-01" in note, str(note))
    check("used lists the period", res["used"] == ["2026-12-01"], str(res["used"]))
    cm2 = np.ones((1, len(rois)), dtype=np.float32)
    r2 = pm._apply_ref_epochs("PD4M1", rois, [ns(2026, 11, 2, 9)], cm2)
    check("November only -> no note", r2["note"] is None and not r2["used"]
          and r2["warning"] is None and np.allclose(cm2, 1.0))


def test_end_to_end():
    print("end to end")
    cam = "PD4M1"
    rois = rois_of(cam)
    names = [r.name for r in rois]
    feb = np.array([r.ref_contrast for r in rois])
    dec = pm._ref_epochs()[0]["cameras"][cam]["ref_contrast"]
    # December frames: every pulser at its December photo level (D3: the camera's change).
    ratio = np.array([dec[n] / feb[i] if n in dec else np.nan for i, n in enumerate(names)])
    ratio[np.isnan(ratio)] = np.nanmedian(ratio)
    level = feb * ratio
    times = [ns(2026, 12, 5, 9) + k * NS * 3 // 10 for k in range(2000)]
    cm = np.tile(level.astype(np.float32), (len(times), 1))
    pm._apply_ref_epochs(cam, rois, times, cm)
    rel = cm[0] / feb
    check("December frames read the February pattern again", np.allclose(rel, rel[0], 1e-4),
          f"spread {rel.min():.4f}–{rel.max():.4f}")
    # Without the period, E-column pulsers would sit ~12 % under the rest.
    raw = level / feb
    e8 = names.index("E8")
    check("without it E8 sits well under the array",
          raw[e8] / np.median(raw) < 0.9, f"{raw[e8] / np.median(raw):.3f}")


def test_switch():
    """'Newer reference from its date' off: the February reference for every date."""
    print("switch")
    check("default on", pm.AnalysisParams().ref_periods is True)
    cam = "PD4M1"
    rois = rois_of(cam)
    feb = np.array([r.ref_contrast for r in rois])
    t0 = ns(2026, 12, 5, 9)
    sps = [pm.SamplePoint(ts_ns=t0 + k * 3 * NS // 10, path=None,
                          roi_means=list(feb * 1.5), frame_mean=0.3,
                          roi_contrasts=list(feb))
           for k in range(600)]
    on = pm.analyze_camera(rois, sps, pm.AnalysisParams(), cam=cam)
    off = pm.analyze_camera(rois, sps, pm.AnalysisParams(ref_periods=False), cam=cam)
    has = lambda a: any("2026-12-01" in n for n in a.gate_notes)  # noqa: E731
    check("on: December reference used (noted)", has(on), str(on.gate_notes))
    check("off: February only (no note)", not has(off), str(off.gate_notes))
    old = [pm.SamplePoint(ts_ns=ns(2026, 11, 5, 9) + k * 3 * NS // 10, path=None,
                          roi_means=list(feb * 1.5), frame_mean=0.3,
                          roi_contrasts=list(feb)) for k in range(600)]
    nov = pm.analyze_camera(rois, old, pm.AnalysisParams(), cam=cam)
    check("November: February reference even when on", not has(nov))


# ── made-up periods (no files needed) ────────────────────────────────────────────────
FAKE_NAMES = ["A1", "B1", "C1", "D1"]


def fake_rois(broken=()):
    """Four boxes; a "broken" one has a contrast far under its brightness (read by
    brightness, `_pick_signal_and_ref`)."""
    out = []
    for j, n in enumerate(FAKE_NAMES):
        out.append(pm.RoiDefinition(name=n, x=10 * j, y=0, w=8, h=8,
                                    ref_brightness=0.5,
                                    ref_contrast=0.002 if n in broken else 0.4))
    return out


def fake_epoch(start, c_scale, b_scale=None, rois=None, moved=()):
    rois = rois or fake_rois()
    cam = dict(ref_contrast={r.name: r.ref_contrast * c_scale for r in rois},
               rects={r.name: [r.x + (3 if r.name in moved else 0), r.y, r.w, r.h]
                      for r in rois})
    if b_scale is not None:
        cam["ref_brightness"] = {r.name: r.ref_brightness * b_scale for r in rois}
    d = datetime.strptime(start, "%Y-%m-%d").replace(tzinfo=pm.TZ_PRAGUE)
    return dict(from_ns=int(d.timestamp() * NS), start=start, cameras={"PD4M1": cam})


class fake_periods:
    """Within: `pm._ref_epochs()` gives these periods."""

    def __init__(self, *eps):
        self.eps = sorted(eps, key=lambda e: e["from_ns"])

    def __enter__(self):
        self.old = pm._ref_epochs
        pm._ref_epochs = lambda: self.eps
        return self

    def __exit__(self, *a):
        pm._ref_epochs = self.old


def test_brightness():
    print("brightness (made-up)")
    rois = fake_rois()
    times = [ns(2026, 12, 5, 9)]
    with fake_periods(fake_epoch("2026-12-01", 1.25, 1.10)):
        cm = np.ones((1, 4), dtype=np.float32)
        mm = np.ones((1, 4), dtype=np.float32)
        res = pm._apply_ref_epochs("PD4M1", rois, times, cm, mm)
        check("contrast × February / period", np.allclose(cm, 1 / 1.25), str(cm))
        check("brightness × February / period", np.allclose(mm, 1 / 1.10), str(mm))
        check("note without the brightness caveat", "brightness" not in (res["note"] or ""))
    with fake_periods(fake_epoch("2026-12-01", 1.25)):
        mm = np.ones((1, 4), dtype=np.float32)
        res = pm._apply_ref_epochs("PD4M1", rois, times, np.ones((1, 4), np.float32), mm)
        check("no brightness in the file -> left as it is", np.allclose(mm, 1.0))
        check("... no caveat when no pulser is read by brightness",
              "brightness" not in (res["note"] or ""), str(res["note"]))
        rb = fake_rois(broken=("C1",))
        res = pm._apply_ref_epochs("PD4M1", rb, times, np.ones((1, 4), np.float32),
                                   np.ones((1, 4), np.float32))
        check("... caveat when one is", "brightness" in (res["note"] or ""),
              str(res["note"]))


def test_two_periods():
    print("two periods (made-up)")
    rois = fake_rois()
    times = [ns(2026, 11, 20, 9), ns(2026, 12, 5, 9), ns(2027, 2, 5, 9)]
    with fake_periods(fake_epoch("2026-12-01", 2.0), fake_epoch("2027-02-01", 4.0)):
        cm = np.ones((3, 4), dtype=np.float32)
        res = pm._apply_ref_epochs("PD4M1", rois, times, cm)
        check("before both: untouched", np.allclose(cm[0], 1.0))
        check("first period ends where the second starts", np.allclose(cm[1], 0.5), str(cm[1]))
        check("second period", np.allclose(cm[2], 0.25), str(cm[2]))
        check("both listed", res["used"] == ["2026-12-01", "2027-02-01"], str(res["used"]))


def test_midnight_no_false_blink():
    """A run from 30 Nov 23:50 to 1 Dec 00:10, the pulsers 20 % brighter in the new period
    (as its photos say): rescaled, the step at midnight vanishes — no blink, no dead."""
    print("across midnight (made-up)")
    rois = fake_rois()
    feb = np.array([r.ref_contrast for r in rois])
    t0 = ns(2026, 11, 30, 23) + 50 * 60 * NS
    mid = ns(2026, 12, 1)
    sps = []
    for k in range(4000):
        t = t0 + k * 3 * NS // 10
        lvl = feb * (1.2 if t >= mid else 1.0)
        sps.append(pm.SamplePoint(ts_ns=t, path=None, roi_means=list(lvl * 1.25),
                                  frame_mean=0.3, roi_contrasts=list(lvl)))
    with fake_periods(fake_epoch("2026-12-01", 1.2)):
        a = pm.analyze_camera(rois, sps, pm.AnalysisParams(), cam="PD4M1")
    n_bl = sum(s.dropouts + s.faults + s.trips + s.partial_blinks for s in a.stats)
    check("no blink at midnight", n_bl == 0, f"{n_bl}")
    check("no pulser dead", not any(s.is_dead for s in a.stats))
    check("ref_used on the result", a.ref_used == ["2026-12-01"], str(a.ref_used))


def test_not_used_warning():
    print("period not used -> warning (made-up)")
    rois = fake_rois()
    times = [ns(2026, 12, 5, 9)]
    with fake_periods(fake_epoch("2026-12-01", 1.2, moved=FAKE_NAMES)):
        res = pm._apply_ref_epochs("PD4M1", rois, times, np.ones((1, 4), np.float32))
        check("every box moved -> not used", not res["used"])
        check("... warning names the period and the fix",
              "2026-12-01" in (res["warning"] or "") and "measure_dec_reference"
              in (res["warning"] or ""), str(res["warning"]))
        r_nov = pm._apply_ref_epochs("PD4M1", rois, [ns(2026, 11, 5, 9)],
                                     np.ones((1, 4), np.float32))
        check("frames before the period -> no warning", r_nov["warning"] is None)
    with fake_periods(fake_epoch("2026-12-01", 1.2, moved=["B1"])):
        res = pm._apply_ref_epochs("PD4M1", rois, times, np.ones((1, 4), np.float32))
        check("one box moved -> used, warning names it",
              res["used"] == ["2026-12-01"] and "B1" in (res["warning"] or ""),
              str(res["warning"]))


if __name__ == "__main__":
    if ROIS_FILE.is_file():
        test_file()
        test_factors()
        test_apply()
        test_end_to_end()
        test_switch()
    else:
        print(f"skipped the checks on the real file: no {ROIS_FILE}")
    test_brightness()
    test_two_periods()
    test_midnight_no_false_blink()
    test_not_used_warning()
    print("\nFAILED: " + ", ".join(FAILED) if FAILED else "\nall passed")
    sys.exit(1 if FAILED else 0)
