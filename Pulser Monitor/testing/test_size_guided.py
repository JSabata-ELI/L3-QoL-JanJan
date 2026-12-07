"""Reading every frame (the size-guided reading is gone), and the rule that the image
archive is never written to.

1. `plan_reading` reads every frame at full power, DA2 with file sizes and DA1 with energy
   dips alike (the guided reading was removed on 3 Dec 2026; this file's name is from
   when it tested that reading).
2. `_is_on_images_share` recognises the archive shares (both spellings, any year) and
   nothing else.
3. Listing and measuring a folder of real frames leaves every file exactly as it was
   (name, size, modification time, content) — the program only reads there.
4. `_ScanEta`: the scan's time left weighs each camera by its frame size (network caps
   bytes/s, the computer caps frames/s); frames from the local cache cost nothing.

Light: no window, no share access, a few small files in %TEMP%.
Run from the program folder:  python testing/test_size_guided.py
"""
import hashlib
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402

import main as pm  # noqa: E402
import pm_measure  # noqa: E402

S = pm._NS_PER_S
T0 = 1_788_000_000 * S
failures: list = []


def check(cond: bool, what: str) -> None:
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        failures.append(what)


def test_plan() -> None:
    """Since 3 Dec 2026 nothing is picked by file size or energy: DA2 with the listing's
    sizes, DA1 with energy dips — every frame at full power is read."""
    step = int(0.3 * S)
    files = [(T0 + i * step, Path(f"f{i}.png")) for i in range(int(600 / 0.3))]
    sizes = {ts: 2_100_000 for ts, _p in files}
    sizes[files[1000][0]] = int(2_100_000 * 0.996)     # a size dip, as a blink would make
    p = pm.AnalysisParams()
    full = [(T0, T0 + 600 * S)]
    j = [(T0 + int(p.edge_start_s * S), T0 + 600 * S - int(p.edge_end_s * S))]
    cp2 = pm.CamPower(cam="PD2M1", full_spans=full, lit_spans=full, judged_spans=j,
                      has_energy=False)
    kept, note = pm.plan_reading(files, cp2, p, sizes)
    print("     " + note)
    check(len(kept) == len(files), f"DA2 with file sizes: every frame read ({len(kept)})")
    check("file-size" not in note, "the log line no longer speaks of file-size dips")
    cp1 = pm.CamPower(cam="PD1M1", full_spans=full, lit_spans=full, judged_spans=j,
                      has_energy=True, dips=[(T0 + 300 * S, T0 + 300 * S, -0.03)])
    kept1, _n = pm.plan_reading(files, cp1, p, sizes)
    check(len(kept1) == len(files), "DA1 with energy dips: every frame read")
    rng = np.random.default_rng(2)
    t, slow = T0, []
    while t < T0 + 3600 * S:
        slow.append((t, Path(f"g{len(slow)}.png")))
        t += int(rng.uniform(4.82, 5.10) * S)
    cp_s = pm.CamPower(cam="PD1M1", full_spans=[(T0, T0 + 3600 * S)],
                       lit_spans=[(T0, T0 + 3600 * S)], judged_spans=j, has_energy=True,
                       dips=[])
    kept_s, _n = pm.plan_reading(slow, cp_s, p, None)
    check(len(kept_s) == len(slow), f"5 s cadence: every frame read ({len(kept_s)})")


def test_energy_note() -> None:
    """The log says what the archive holds: sparse energy is not 'not archived'."""
    win = [(T0, T0 + 3600 * S)]
    every = {"s": 5}

    def fake_volts(_pc, windows, _notes):
        a, b = windows[0]
        return [(t, 100.0) for t in range(a, b, S)]

    def fake_energy(_ch, spans, _chunk):
        if every["s"] == 0:
            return []
        out = []
        for a, b in spans:
            out += [(t, 1.0) for t in range(a, b, every["s"] * S)]
        return out

    old_v, old_e = pm._dumpbus_samples, pm._cpva_samples_chunked
    pm._dumpbus_samples, pm._cpva_samples_chunked = fake_volts, fake_energy
    try:
        p = pm.AnalysisParams()
        n1 = pm._cam_power("PD1M1", win, p).note
        print("     " + n1)
        check("too sparsely" in n1 and "one per 5.0 s" in n1,
              "sparse energy is named as sparse, with its spacing")
        check("not archived" not in n1, "sparse energy is not called 'not archived'")
        n2 = pm._cam_power("PD2M1", win, p).note
        check("file size" not in n2, "DA2: no word of file-size reading any more")
        every["s"] = 0
        n0 = pm._cam_power("PD1M1", win, p).note
        check("energy not archived" in n0, "no samples at all: 'energy not archived'")
        every["s"] = 1
        cp = pm._cam_power("PD1M1", win, p)
        check(cp.has_energy, "one sample per second: the energy is used")
    finally:
        pm._dumpbus_samples, pm._cpva_samples_chunked = old_v, old_e


def test_share_names() -> None:
    for root in pm.IMAGES_ROOT_OPTIONS.values():
        check(pm._is_on_images_share(root), f"archive root recognised: {root}")
        check(pm._is_on_images_share(pm._images_root_for_year(root, 2025) / "2025" / "x"),
              "another year's share recognised")
    for other in (Path(tempfile.gettempdir()), Path(r"C:\Dev\out"),
                  Path(r"\\users-L3.tier0.lcs.local\scratch")):
        check(not pm._is_on_images_share(other), f"not the archive: {other}")


def _snapshot(folder: Path) -> dict:
    out = {}
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            st = p.stat()
            out[str(p.relative_to(folder))] = (st.st_size, st.st_mtime_ns,
                                               hashlib.sha1(p.read_bytes()).hexdigest())
    return out


def test_read_only() -> None:
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    src = sorted(HERE.parent.glob("C03-019-PD2M1DF-*.png"))[:2]
    if not src:
        check(False, "reference frames next to the program (needed for the read-only test)")
        return
    work = Path(tempfile.mkdtemp(prefix="pm_readonly_"))
    try:
        root = work / "archive"
        cam = pm.CAMERAS["PD2M1"]
        t = T0
        dt = datetime.fromtimestamp(t / 1e9, tz=timezone.utc)
        hour = root / str(dt.year) / str(dt.month) / str(dt.day) / str(dt.hour) / cam
        hour.mkdir(parents=True)
        for k in range(6):
            shutil.copyfile(src[k % len(src)], hour / f"{cam}_-_{t + k * int(0.3 * S)}.png")
        before = _snapshot(root)

        got, sizes = [], {}
        sig = pm._FileScanSignals()
        sig.files_ready.connect(lambda f: got.extend(f))
        sig.sizes.connect(lambda sz: sizes.update(sz))
        pm._FileScanWorker(sig, root, cam, t - 10 * S, t + 10 * S, pm.MIN_IMAGE_BYTES,
                           [0], 0, None).run()
        check(len(got) == 6 and len(sizes) == 6, f"listing found the frames with sizes "
                                                  f"({len(got)} frames, {len(sizes)} sizes)")
        rects = [(100, 200, 40, 40), (300, 600, 40, 40)]
        res = pm_measure.measure_chunk(rects, [(ts, str(p)) for ts, p in got])
        check(all(r[1] is not None for r in res), "every frame measured")
        cache = pm_measure.MeasureCache(cam, rects, root=work / "cache")
        for ts, means, fm, cons in res:
            cache.put(ts, means, fm, cons)
        cache.flush()
        after = _snapshot(root)
        check(before == after, "the image folder is unchanged: same files, sizes, times, "
                               "content")
        check(not any((root / k).suffix == ".npz" for k in after),
              "nothing of the cache landed in the image folder")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def test_scan_eta():
    """4. The time left weighs each camera by its frame size: the network caps bytes/s,
    the computer caps frames/s, and a camera not reached yet gets the slower of the two."""
    print("\n_ScanEta")
    mb = 1_000_000
    eta = pm._ScanEta(window_s=30)
    # DA1: 0.4 MB frames; DA2: 2.1 MB; DA3: 0.4 MB.
    eta.set_plan([("DA1", 10_000, 10_000 * 0.4 * mb), ("DA2", 100_000, 100_000 * 2.1 * mb),
                  ("DA3", 10_000, 10_000 * 0.4 * mb)])
    check(eta.seconds_left(0.0, 0) is None, "no rate yet: no time left shown")
    eta.start_camera("DA1", 0.0)
    for s in range(1, 31):                     # DA1 at 150 frames/s (computer-bound, 60 MB/s)
        eta.update(float(s), 150 * s)
    left = eta.seconds_left(30.0, 4500)
    # DA1 rest 5500/150; DA2 at 60 MB/s / 2.1 MB ≈ 28.6 f/s; DA3 at 150 f/s.
    want = 5500 / 150 + 100_000 / (60 / 2.1) + 10_000 / 150
    check(left is not None and abs(left - want) < 1.0,
          f"during DA1, DA2 is expected at the byte rate seen so far ({left:.0f} s vs {want:.0f} s)")
    plain = (5500 + 100_000 + 10_000) / 150
    check(left > 2 * plain, "much longer than the plain DA1 frames/s would say")

    eta.start_camera("DA2", 40.0)
    for s in range(1, 31):                     # DA2 at 42 frames/s (network-bound, 88 MB/s)
        eta.update(40.0 + s, 42 * s)
    left = eta.seconds_left(70.0, 1260)
    want = (100_000 - 1260) / 42 + 10_000 / 150   # DA3 back at the computer's 150 f/s
    check(abs(left - want) < 1.0,
          f"during DA2, DA3 is expected at DA1's speed again ({left:.0f} s vs {want:.0f} s)")

    # Cached frames cost nothing: half of DA3 from the cache.
    eta.start_camera("DA3", 3000.0)
    eta.set_cached(range(0, 10_000, 2))
    left = eta.seconds_left(3000.0, 0)
    check(abs(left - 5000 / 150) < 1.0, f"cached frames left out of the time left ({left:.0f} s)")
    for s in range(1, 11):                     # 150 read frames/s = 300 handed on per second
        eta.update(3000.0 + s, 300 * s)
    left = eta.seconds_left(3010.0, 3000)
    check(abs(left - 3500 / 150) < 1.0, f"read rate ignores cached frames ({left:.0f} s)")

    nosize = pm._ScanEta()
    nosize.set_plan([("A", 1000, None), ("B", 1000, None)])
    nosize.start_camera("A", 0.0)
    for s in range(1, 11):
        nosize.update(float(s), 50 * s)
    check(abs(nosize.seconds_left(10.0, 500) - 1500 / 50) < 1.0,
          "without sizes: plain frames/s, as before")


if __name__ == "__main__":
    test_plan()
    test_energy_note()
    test_share_names()
    test_read_only()
    test_scan_eta()
    print(f"\n{'ALL PASSED' if not failures else f'{len(failures)} FAILED'}")
    sys.exit(1 if failures else 0)
