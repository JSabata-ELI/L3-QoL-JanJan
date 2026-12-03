"""DA2's size-guided reading, and the rule that the image archive is never written to.

1. `plan_reading` on an array without archived energy, given the listing's file sizes:
   every frame around a dip in the size, every frame of the stretch's first `ref_len_s`
   (its reference) and last `stop_dense_s`, one frame per `sparse_step_s` elsewhere;
   with the box off, or without sizes, every frame as before.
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
    # 10 minutes at 3.3 Hz, full power throughout; a blink-sized dip at 300 s.
    step = int(0.3 * S)
    files = [(T0 + i * step, Path(f"f{i}.png")) for i in range(int(600 / 0.3))]
    rng = np.random.default_rng(1)
    sizes = {}
    for ts, _p in files:
        s = 2_100_000 * (1 + rng.normal(0, 0.0001))
        if abs(ts - (T0 + 300 * S)) < step // 2:
            s *= 0.996                       # -0.4 %: a full blink on DA2
        sizes[ts] = int(s)
    p = pm.AnalysisParams()
    full = [(T0, T0 + 600 * S)]
    cp = pm.CamPower(cam="PD2M1", full_spans=full, lit_spans=full,
                     judged_spans=[(T0 + int(p.edge_start_s * S),
                                    T0 + 600 * S - int(p.edge_end_s * S))],
                     has_energy=False)
    kept, note = pm.plan_reading(files, cp, p, sizes)
    kt = {ts for ts, _p in kept}
    print("     " + note)
    check(len(kept) < len(files) * 0.4, f"size-guided reads far fewer frames ({len(kept)} "
                                        f"of {len(files)})")
    near = [ts for ts, _p in files if abs(ts - (T0 + 300 * S)) <= int(p.dip_window_s * S)]
    check(all(t in kt for t in near), "every frame within 1.5 s of the size dip is read")
    j0 = cp.judged_spans[0][0]
    ref = [ts for ts, _p in files if j0 <= ts <= j0 + int(p.ref_len_s * S)]
    check(all(t in kt for t in ref), "every frame of the stretch's reference minute is read")
    tail = [ts for ts, _p in files if ts >= T0 + 600 * S - int(p.stop_dense_s * S)]
    check(all(t in kt for t in tail), "every frame of the last 30 s before the stop is read")
    mid = sorted(t for t in kt if T0 + 120 * S <= t <= T0 + 280 * S)
    gaps = np.diff(mid) / S if len(mid) > 1 else np.array([99.0])
    check(float(gaps.max()) <= p.sparse_step_s + 0.31,
          f"away from dips one frame per {p.sparse_step_s:g} s (widest {gaps.max():.1f} s)")
    check("file-size dip" in note, "the log line names the file-size dips")

    # Off, or without sizes: the frame-by-frame plan as before — every judged frame (the
    # ramps either end were never read in full).
    judged = [ts for ts, _p in files
              if cp.judged_spans[0][0] <= ts <= cp.judged_spans[0][1]]
    p_off = pm.AnalysisParams(size_guided=False)
    kept_off, _n = pm.plan_reading(files, cp, p_off, sizes)
    ko = {ts for ts, _p in kept_off}
    check(all(t in ko for t in judged), "box off: every judged frame is read")
    kept_ns, _n = pm.plan_reading(files, cp, p, None)
    check(kept_ns == kept_off, "no sizes from the listing: the same plan as with the box off")

    cp_e = pm.CamPower(cam="PD1M1", full_spans=full, lit_spans=full,
                       judged_spans=cp.judged_spans, has_energy=True, dips=[])
    _k, note_e = pm.plan_reading(files, cp_e, p, sizes)
    check("energy dip" in note_e, "an array with energy is still read by its energy")

    # DA1 without usable energy: file size was never checked as a pointer there, so every
    # judged frame is read (Feb–Mar 2026: DA1 energy one sample per 5 s).
    cp_1 = pm.CamPower(cam="PD1M1", full_spans=full, lit_spans=full,
                       judged_spans=cp.judged_spans, has_energy=False)
    kept_1, note_1 = pm.plan_reading(files, cp_1, p, sizes)
    k1 = {ts for ts, _p in kept_1}
    check(all(t in k1 for t in judged), "DA1 without energy: every judged frame is read")
    check("file-size dip" not in note_1, "DA1 is never read by file size")


def test_five_second_jitter() -> None:
    """Frames saved once per ~5 s, a little early or late (4.8–5.1 s on the share): the
    one-per-5-s grid must read every one of them, not skip about a third."""
    rng = np.random.default_rng(2)
    t, files = T0, []
    while t < T0 + 3600 * S:
        files.append((t, Path(f"g{len(files)}.png")))
        t += int(rng.uniform(4.82, 5.10) * S)
    p = pm.AnalysisParams()
    full = [(T0, T0 + 3600 * S)]
    j = [(T0 + int(p.edge_start_s * S), T0 + 3600 * S - int(p.edge_end_s * S))]
    cp = pm.CamPower(cam="PD1M1", full_spans=full, lit_spans=full, judged_spans=j,
                     has_energy=True, dips=[])
    kept, _note = pm.plan_reading(files, cp, p, None)
    lit = [ts for ts, _p in files if full[0][0] <= ts < full[0][1]]
    check(len(kept) == len(lit), f"5 s cadence: every frame read ({len(kept)} of {len(lit)})")
    # At 3.3 Hz the grid still thins: about one frame per 5 s.
    fast = [(T0 + i * int(0.3 * S), Path(f"h{i}.png")) for i in range(12000)]
    kept_f, _n = pm.plan_reading(fast, cp, p, None)
    check(len(kept_f) < 900, f"3.3 Hz: still about one per 5 s ({len(kept_f)} of 12000)")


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
        check(n1.endswith("every frame at full power is read"), "DA1: every frame is read")
        n2 = pm._cam_power("PD2M1", win, p).note
        check(n2.endswith("frames picked by file size instead"), "DA2: picked by file size")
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
    test_five_second_jitter()
    test_energy_note()
    test_share_names()
    test_read_only()
    test_scan_eta()
    print(f"\n{'ALL PASSED' if not failures else f'{len(failures)} FAILED'}")
    sys.exit(1 if failures else 0)
