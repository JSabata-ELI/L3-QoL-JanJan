"""`sf_t._find_image_in_day` around midnight and at hour edges (03.11.2026).

The archive's hour folders are UTC and sit in the folder of their UTC day. Two
mistakes are pinned here, on a fake folder tree in a temp folder:

  * the neighbour of a midnight hour was looked for as (hour ± 1) % 24 inside the
    Prague day's folder — the wrong day — and Prague 00:00–01:59 (the day before,
    in UTC) was never looked for at all;
  * of the three probed hours the FIRST one with a frame inside 30 s won, not the
    frame nearest to the moment.

Both with and without the shared `DayScanCache`. No window, no Qt.

    python testing/test_sf_find_image_midnight.py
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

FAILURES: "list[str]" = []
CAM = "C01-001-TESTCAM-_-IMG"


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def ns_of(utc: datetime) -> int:
    return int(utc.replace(tzinfo=timezone.utc).timestamp()) * 1_000_000_000


def put_frame(root: Path, utc: datetime) -> Path:
    """An (empty) archive frame at that UTC moment, in its UTC day/hour folder."""
    share = root.parent / f"cpva-image-{utc.year}"
    folder = share / str(utc.year) / str(utc.month) / str(utc.day) / str(utc.hour) / CAM
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{CAM}_-_{ns_of(utc)}.png"
    p.write_bytes(b"x")
    return p


def prague_naive(y, mo, d, h, mi, s=0) -> datetime:
    return datetime(y, mo, d, h, mi, s)


def utc_of(naive_prague: datetime) -> datetime:
    return (naive_prague.replace(tzinfo=sf_t.PRAGUE).astimezone(timezone.utc)
            .replace(tzinfo=None))


def find(root: Path, day: date, moment: datetime, cached: bool, use_day_dir: bool):
    day_dir = sf_t._day_image_folder(day, root) if use_day_dir else None
    return sf_t._find_image_in_day(
        day, CAM, moment, None, {}, images_root=root, day_dir=day_dir,
        scan_cache=sf_t.DayScanCache() if cached else None)


def run_cases(root: Path, cached: bool):
    label = "cache" if cached else "no cache"

    # 1. Prague 00:20 on 3 Nov = 23:20 UTC on 2 Nov, filed under 2 Nov.
    m1 = prague_naive(2026, 11, 3, 0, 20)
    f1 = put_frame(root, utc_of(m1) + timedelta(seconds=3))
    # The Prague day's own folder exists too (it has later hours).
    put_frame(root, datetime(2026, 11, 3, 9, 0, 0))
    for use_dd in (True, False):
        img, folder = find(root, date(2026, 11, 3), m1, cached, use_dd)
        check(f"[{label}{', day folder given' if use_dd else ''}] Prague 00:20 "
              f"found in the day before's UTC folder", img == f1, str(img))

    # 2. Prague 01:00:05 on 4 Nov = 00:00:05 UTC on 4 Nov: the frame 7 s before
    #    sits in 3 Nov / 23, a worse one 15 s after in 4 Nov / 0.
    m2 = prague_naive(2026, 11, 4, 1, 0, 5)
    t2 = utc_of(m2)
    f2_before = put_frame(root, t2 - timedelta(seconds=7))
    put_frame(root, t2 + timedelta(seconds=15))
    img, _f = find(root, date(2026, 11, 4), m2, cached, True)
    check(f"[{label}] at UTC midnight the nearer frame of the day before wins",
          img == f2_before, str(img))

    # 3. Mid-day hour edge: Prague 12:00:01 on 5 Nov = 11:00:01 UTC; 2 s before in
    #    hour 10, 24 s after in hour 11 → the hour-10 frame, not the first hit.
    m3 = prague_naive(2026, 11, 5, 12, 0, 1)
    t3 = utc_of(m3)
    f3_before = put_frame(root, t3 - timedelta(seconds=2))
    put_frame(root, t3 + timedelta(seconds=24))
    img, _f = find(root, date(2026, 11, 5), m3, cached, True)
    check(f"[{label}] nearest of the three hours, not the shot's own hour first",
          img == f3_before, str(img))

    # 4. Year edge: Prague 00:30 on 1 Jan 2027 = 23:30 UTC on 31 Dec 2026, in the
    #    2026 share.
    m4 = prague_naive(2027, 1, 1, 0, 30)
    f4 = put_frame(root, utc_of(m4) - timedelta(seconds=1))
    img, _f = find(root, date(2027, 1, 1), m4, cached, False)
    check(f"[{label}] New Year's 00:30 found in the previous year's share",
          img == f4, str(img))

    # 5. The 30 s tolerance still holds; the camera folder is still named.
    m5 = prague_naive(2026, 11, 6, 14, 30)
    f5 = put_frame(root, utc_of(m5) + timedelta(seconds=40))
    img, folder = find(root, date(2026, 11, 6), m5, cached, True)
    check(f"[{label}] a frame 40 s away is no match", img is None, str(img))
    check(f"[{label}] but the camera folder of that hour is returned",
          folder == f5.parent, str(folder))


def test_neighbour_frames_not_read_mid_hour(root: Path):
    """Mid-hour, a neighbour hour's camera folder is not even asked; and no
    camera folder is listed whole — the frame is asked for by name (22.12.2026)."""
    read: "list[str]" = []
    asked: "list[str]" = []

    class Spy(sf_t.DayScanCache):
        def _list_frames(self, cam_folder):
            read.append(Path(cam_folder).parent.name)
            return super()._list_frames(cam_folder)

        def _bucket(self, cam_folder, width_ns, b, closed):
            asked.append(Path(cam_folder).parent.name)
            return super()._bucket(cam_folder, width_ns, b, closed)

    m = prague_naive(2026, 11, 7, 10, 30)
    t = utc_of(m)
    put_frame(root, t - timedelta(hours=1))
    f = put_frame(root, t)
    put_frame(root, t + timedelta(hours=1))
    img, _f = sf_t._find_image_in_day(date(2026, 11, 7), CAM, m, None, {},
                                      images_root=root, scan_cache=Spy())
    check("mid-hour moment found", img == f, str(img))
    check("no camera folder listed whole", read == [], str(read))
    check("only the shot's own hour was asked", set(asked) == {str(t.hour)},
          str(asked))


def test_first_frame_of_day_few_lookups(root: Path):
    """The day's first image (the TotalPower background) is asked for from the
    folder's own hour on, not from midnight in 100 s steps (22.12.2026: ~280
    empty look-ups per camera and day)."""
    asked: "list[int]" = []

    class Spy(sf_t.DayScanCache):
        def _bucket(self, cam_folder, width_ns, b, closed):
            asked.append(b)
            return super()._bucket(cam_folder, width_ns, b, closed)

    first = utc_of(prague_naive(2026, 11, 8, 7, 10, 20))
    put_frame(root, first)
    put_frame(root, first + timedelta(minutes=20))

    def hour_dir_of(h):
        return (root.parent / f"cpva-image-{h.year}" / str(h.year) / str(h.month)
                / str(h.day) / str(h.hour))

    got = sf_t.first_frame_of_day_ns(CAM, date(2026, 11, 8), Spy(), hour_dir_of)
    check("the day's first image found", got == ns_of(first), str(got))
    # From 5 min before the folder's hour to 10 min into it, 100 s a step: ~10.
    # Asked from midnight it was ~260.
    check("from the folder's hour, not hundreds from midnight", len(asked) <= 12,
          f"{len(asked)} look-ups")


def main():
    if sf_t.PRAGUE is None:
        print("no Prague time zone available — skipped")
        return 0
    tmp = Path(tempfile.mkdtemp(prefix="sf_midnight_"))
    root = tmp / "cpva-image-2026"
    root.mkdir()
    print("\nWithout the scan cache")
    run_cases(root, cached=False)
    print("\nWith the scan cache")
    run_cases(root, cached=True)
    print("\nNeighbour hours read only near an edge")
    test_neighbour_frames_not_read_mid_hour(root)
    print("\nThe day's first image")
    test_first_frame_of_day_few_lookups(root)
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED:")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
