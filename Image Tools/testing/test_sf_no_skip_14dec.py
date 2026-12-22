"""Shot Finder search: nothing skipped, less work (14.12.2026).

Pins, on a fake folder tree in a temp folder and with a fake archiver:

  * a share error while listing a folder is NOT remembered (the next ask reads
    again); a folder that does not exist IS remembered;
  * an hour that has not ended is never "closed", and an hour is closed only an
    hour after its end;
  * listings keep plain path strings (`FramePaths`) yet answer like a list of Path;
  * `_find_image_in_day(tol_ns=None)` returns the nearest frame however far away
    (Image Finder), the default still keeps the 30 s rule (Shot Finder);
  * "this camera has no folder in that hour" is not remembered for an open hour;
  * `_pick_lit_frame` no longer skips a shot just because a shot 20 s earlier had
    no frame within 30 s;
  * the archiver window read in parallel pieces gives exactly the serial result;
  * the fast Prague conversion equals the zone conversion, across a DST change.

No window, no share, no archiver:

    python testing/test_sf_no_skip_14dec.py
"""
import os
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import sf_t                                            # noqa: E402
import cpva_client                                     # noqa: E402

FAILURES: "list[str]" = []
CAM = "C01-001-TESTCAM-_-IMG"


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def ns_of(utc: datetime) -> int:
    return int(utc.replace(tzinfo=timezone.utc).timestamp()) * 1_000_000_000


def put_frame(root: Path, utc: datetime) -> Path:
    share = root.parent / f"cpva-image-{utc.year}"
    folder = share / str(utc.year) / str(utc.month) / str(utc.day) / str(utc.hour) / CAM
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{CAM}_-_{ns_of(utc)}.png"
    p.write_bytes(b"x")
    return p


def test_share_error_not_cached(tmp: Path):
    print("[1] share error not remembered, missing folder remembered")
    c = sf_t.DayScanCache()
    missing = tmp / "nope" / "7"
    c.cam_folder(missing, CAM, closed=True)
    check("a missing hour folder is remembered",
          ("H|" + str(missing).lower()) in c._hours)

    real = os.scandir

    def boom(path):
        err = OSError(64, "The specified network name is no longer available")
        err.winerror = 64
        raise err
    os.scandir = boom
    try:
        hour = tmp / "share-down" / "8"
        got = c.cam_folder(hour, CAM, closed=True)
        check("a share error answers nothing for now", got is None)
        check("…and is not remembered", ("H|" + str(hour).lower()) not in c._hours)
        st, pa = c.frames(tmp / "share-down" / "8" / CAM, closed=True)
        check("frames: empty for now", not st and not pa)
        check("frames: not remembered",
              ("C|" + str(tmp / "share-down" / "8" / CAM).lower()) not in c._cams)
        check("the failures are counted", c.read_errors == 2, str(c.read_errors))
    finally:
        os.scandir = real


def test_hour_closed():
    print("[2] an hour is closed only an hour after its end, never ahead")
    now = datetime.now(timezone.utc)
    fut = now + timedelta(hours=20)
    check("20 h ahead is not closed", not sf_t._hour_is_closed(fut.date(), fut.hour))
    r = now - timedelta(minutes=90)        # that hour ended 30–90 min ago
    ended = r.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    expect = now > ended + timedelta(minutes=60)
    check("recent hour follows the 60 min grace",
          sf_t._hour_is_closed(r.date(), r.hour) == expect)
    old = now - timedelta(hours=3)
    check("3 h ago is closed", sf_t._hour_is_closed(old.date(), old.hour))


def test_frame_paths(tmp: Path):
    print("[3] FramePaths reads like a list of Path")
    t = datetime(2026, 11, 3, 9, 0, 0)
    files = [put_frame(tmp, t + timedelta(seconds=s)) for s in (0, 10, 20)]
    c = sf_t.DayScanCache()
    st, pa = c.frames(files[0].parent, closed=True)
    check("a FramePaths came back", isinstance(pa, sf_t.FramePaths), type(pa).__name__)
    check("index gives Path", pa[1] == files[1] and isinstance(pa[1], Path))
    check("slice and iterate", list(pa[:2]) == files[:2])
    check("truth and len", bool(pa) and len(pa) == 3)
    check("known_size answers from the listing", c.known_size(files[2]) == 1)
    near = c.nearest_frame(files[0].parent, ns_of(t) + 11 * 10**9, None, True)
    check("nearest frame (no limit)", near == files[1], str(near))


def test_unlimited_match(tmp: Path):
    print("[4] tol_ns=None finds a frame hours away; default keeps 30 s")
    # Moment at 12:30 UTC, the only frame at 09:10 UTC (3 h 20 min earlier).
    f = put_frame(tmp, datetime(2026, 11, 5, 9, 10, 0))
    moment_utc = datetime(2026, 11, 5, 12, 30, 0)
    ts = ns_of(moment_utc)
    dt_p = (moment_utc.replace(tzinfo=timezone.utc).astimezone(sf_t.PRAGUE)
            .replace(tzinfo=None))
    day = date(2026, 11, 5)
    day_dir = sf_t._day_image_folder(day, tmp)
    img, _fo = sf_t._find_image_in_day(day, CAM, dt_p, ts, {}, images_root=tmp,
                                       day_dir=day_dir, scan_cache=sf_t.DayScanCache())
    check("default: no frame within 30 s", img is None, str(img))
    img, fo = sf_t._find_image_in_day(day, CAM, dt_p, ts, {}, images_root=tmp,
                                      day_dir=day_dir, scan_cache=sf_t.DayScanCache(),
                                      tol_ns=None)
    check("no limit: the frame 3 h earlier", img == f, str(img))
    off = sf_t.frame_offset_ns(img, ts)
    check("offset is signed (frame earlier → negative)",
          off == -(3 * 3600 + 20 * 60) * 10**9, str(off))


def test_open_hour_miss_not_kept(tmp: Path):
    print("[5] 'no camera folder' not remembered for an open hour")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    day = now.date()
    hour_cache: dict = {}
    moment = now - timedelta(seconds=5)
    ts = ns_of(moment.replace(tzinfo=None))
    dt_p = moment.astimezone(sf_t.PRAGUE).replace(tzinfo=None)
    day_dir = sf_t._day_image_folder(dt_p.date(), tmp)
    sf_t._find_image_in_day(dt_p.date(), CAM, dt_p, ts, hour_cache, images_root=tmp,
                            day_dir=day_dir, scan_cache=sf_t.DayScanCache())
    key = (moment.date(), moment.hour)
    check("the open hour's miss is not in the hour cache", key not in hour_cache,
          str(list(hour_cache)))
    _ = day


def test_pick_near_a_miss():
    print("[6] a shot near a missed shot is still looked up")
    # A at t=0 has no frame within 30 s; B at t=20 s has one 25 s later (t=45 s).
    frames = {45 * 10**9: Path("f45.png")}

    def find(row):
        ns = row["_ns"]
        for t, p in frames.items():
            if abs(t - ns) < sf_t.IMG_MATCH_TOL_NS:
                return p, Path("folder"), None
        return None, Path("folder"), "no image within 30 s of the shot"
    rows = [{"_ns": 0}, {"_ns": 20 * 10**9}]
    row, path, _f, problem, _n = sf_t._pick_lit_frame(
        rows, find, lambda r: False, lambda p: False)
    check("B's frame is taken", path == Path("f45.png") and problem is None,
          f"{path} {problem}")


def test_pieces_parallel():
    print("[7] parallel pieces = serial pieces")
    calls = []

    def fake_ex(ch, lo, hi, timeout=None, try_value_suffix=True):
        calls.append((lo, hi))
        # one sample per 10 units plus a carry-over sample stamped after the piece
        got = [(t, float(t)) for t in range(lo - lo % 10, hi + 1, 10) if t >= lo]
        return got + [(hi + 5, -1.0)], ch
    class _FreePool:
        def __init__(self, n):
            self.n = n

        def qsize(self):
            return self.n
    real_ex = cpva_client.fetch_values_ex
    real_pool = cpva_client._pool
    cpva_client.fetch_values_ex = fake_ex
    try:
        cpva_client._pool = _FreePool(0)            # no free connection: serial
        serial, _ = cpva_client._fetch_values_pieced("X", 0, 999, 100)
        cpva_client._pool = _FreePool(8)            # all free: side by side
        par, _ = cpva_client._fetch_values_pieced("X", 0, 999, 100)
        check("same samples, same order", serial == par and len(par) == 100,
              f"{len(serial)} vs {len(par)}")
        check("strictly increasing", all(a[0] < b[0] for a, b in zip(par, par[1:])))
        check("every piece asked once per read", len(calls) == 20, str(len(calls)))
    finally:
        cpva_client.fetch_values_ex = real_ex
        cpva_client._pool = real_pool


def test_prague_fast():
    print("[8] fast Prague conversion = zone conversion (DST change included)")
    memo: dict = {}
    bad = []
    start = datetime(2026, 10, 24, 22, tzinfo=timezone.utc)     # DST ends 25.10.
    for k in range(0, 48 * 3600, 997):
        t = start + timedelta(seconds=k, microseconds=123456)
        ns = int(t.timestamp()) * 10**9 + 123_456_000
        want = (datetime.fromtimestamp(ns / 1e9, tz=timezone.utc)
                .astimezone(sf_t.PRAGUE).replace(tzinfo=None))
        got = sf_t._ns_to_prague_naive(ns, memo)
        if abs((got - want).total_seconds()) > 2e-6:
            bad.append((t, got, want))
    check("every sample equal within 2 µs", not bad, str(bad[:2]))


def main():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "cpva-image-2026"
        root.mkdir()
        test_share_error_not_cached(Path(d))
        test_hour_closed()
        test_frame_paths(root)
        test_unlimited_match(root)
        test_open_hour_miss_not_kept(root)
    test_pick_near_a_miss()
    test_pieces_parallel()
    test_prague_fast()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()
