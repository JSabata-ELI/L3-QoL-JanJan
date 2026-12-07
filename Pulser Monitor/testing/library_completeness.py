"""Which library days were read only in part (the guided reading before 3 Dec 2026)?

Reads only the library index and the days' archiver answers (seconds, no share access,
nothing written). Lists, month by month, the days whose frames held / shots expected is
below `DayLibrary.THIN_BELOW` — the days to scan again — and each array's share.

    python testing/library_completeness.py                  (2026-01-01 .. today)
    python testing/library_completeness.py 2026-03-01 2026-03-31
"""
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import pm_library as L  # noqa: E402

CAMS = {"PD1M1": "DA1", "PD2M1": "DA2", "PD3M1": "DA3", "PD4M1": "DA4"}


def main():
    d0 = sys.argv[1] if len(sys.argv) > 1 else "2026-01-01"
    d1 = sys.argv[2] if len(sys.argv) > 2 else datetime.now().strftime("%Y-%m-%d")
    lib = L.DayLibrary(labels=CAMS)
    lo, hi = L.day_bounds(d0)[0], L.day_bounds(d1)[1]
    thin = lib.thin_days(list(CAMS), lo, hi)
    by_day = defaultdict(dict)
    for day, cam, r in thin:
        by_day[day][cam] = r
    held = [d for d in L.days_between(lo, hi)
            if any((lib.index().get(d) or {}).get(c, {}).get("frames") for c in CAMS)]
    print(f"library {lib.folder}")
    print(f"{d0} – {d1}: {len(held)} day(s) hold frames, {len(by_day)} of them read only in "
          f"part (below {L.DayLibrary.THIN_BELOW:.0%} of the shots)\n")
    month = None
    for day in sorted(by_day):
        if day[:7] != month:
            month = day[:7]
            n = sum(1 for d in by_day if d[:7] == month)
            print(f"{month}: {n} day(s)")
        parts = "  ".join(f"{CAMS[c]} {by_day[day][c]:.0%}" if c in by_day[day]
                          else f"{CAMS[c]}  ok " for c in CAMS)
        print(f"  {day}  {parts}")


if __name__ == "__main__":
    main()
