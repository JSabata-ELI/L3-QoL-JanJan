"""Probe: what the Image Finder prints for SBW4 / PTM1 at real moments, off the REAL
archiver.

The Finder's PV path is `_energy_api_for_day` (one day per PV) followed by
`_pv_values_for_ns` (nearest sample per PV, then the merged row, then - since
29.10.2026 - the last sample before the frame). This drives exactly those two over
a past day, at moments chosen to hit every case:

  * at a shot (a sample is right there),
  * a minute after the last shot of a burst (nothing within 30 s),
  * an hour before the first shot of the day (only an older day can answer).

  python testing/probe_finder_pv_real.py
  python testing/probe_finder_pv_real.py --day 2026-10-28
"""
import argparse
import types
from datetime import date, datetime, timedelta

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default=None, help="YYYY-MM-DD, default yesterday")
    ap.add_argument("--pv", action="append", default=None)
    ap.add_argument("--at", action="append", default=None,
                    help="HH:MM:SS Prague: also probe this frame time and print the "
                         "archiver's nearest sample of every PV next to it")
    args = ap.parse_args()
    m = load_finder()
    sl = m._get_slider_module()
    sl.pv_registry_load()
    cpva = m.cpva
    names = args.pv or ["SBW4", "PTM1"]
    day = (date.fromisoformat(args.day) if args.day
           else date.today() - timedelta(days=1))
    dt = datetime(day.year, day.month, day.day, 12, 0)

    rows, per_col, err = m._energy_api_for_day(dt, names, log=print)
    print(f"day {day}: {len(rows)} merged rows, error={err}")
    for n in names:
        print(f"  {n}: {len(per_col.get(n) or [])} samples, src={per_col.get('_src:' + n)}")

    shots = per_col.get(f"_ns:{names[0]}") or []
    probes: "list[tuple[str, int]]" = []
    if shots:
        probes.append(("at a shot", shots[len(shots) // 2]))
        # The biggest gap between two samples: a moment one minute into it.
        gaps = [(shots[i + 1] - shots[i], shots[i]) for i in range(len(shots) - 1)]
        if gaps:
            g, t0 = max(gaps)
            if g > 120e9:
                probes.append(("1 min after a burst", t0 + 60_000_000_000))
        probes.append(("1 h before the first shot", shots[0] - 3600_000_000_000))
    else:
        noon = int(datetime(day.year, day.month, day.day, 12, 0,
                            tzinfo=cpva.TZ_PRAGUE).timestamp() * 1e9)
        probes.append(("noon, no shots that day", noon))

    for hhmmss in args.at or []:
        hh, mm, ss = (int(x) for x in hhmmss.split(":"))
        ns = int(datetime(day.year, day.month, day.day, hh, mm, ss,
                          tzinfo=cpva.TZ_PRAGUE).timestamp() * 1e9)
        probes.append((f"frame {hhmmss}", ns))
        for n in names:
            ts = per_col.get(f"_ns:{n}") or []
            rws = per_col.get(n) or []
            if not ts:
                print(f"  {n}: no sample that day")
                continue
            import bisect
            i = bisect.bisect_left(ts, ns)
            near = [j for j in (i - 1, i) if 0 <= j < len(ts)]
            j = min(near, key=lambda k: abs(ts[k] - ns))
            t_s = datetime.fromtimestamp(ts[j] / 1e9, cpva.TZ_PRAGUE).strftime("%H:%M:%S")
            val = rws[j].values.get(n) if j < len(rws) else "?"
            print(f"  archiver nearest {n} to {hhmmss}: {val} at {t_s} "
                  f"({(ts[j] - ns) / 1e9:+.1f} s)")

    me = types.SimpleNamespace()
    rc = 0
    W = m.ImageFinderWidget
    for label, ns in probes:
        when = datetime.fromtimestamp(ns / 1e9, cpva.TZ_PRAGUE).strftime("%H:%M:%S")
        match, _b, _a = m._find_energy_match(rows, ns)
        out = W._pv_values_for_ns(me, ns, names, per_col, match=match,
                                  allow_network=True)
        txt = ", ".join(f"{c}={W._format_pv_state(c, r, s)}" for c, r, s in out)
        print(f"{label:28s} {when}   {txt}")
        if any(s not in ("ok", "held") for _c, _r, s in out):
            rc = 1
    print("\nevery PV answered" if rc == 0 else "\nSOME PV did not answer")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
