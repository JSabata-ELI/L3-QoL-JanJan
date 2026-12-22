"""Laser settings — a hiccup of the scratch share must not blank the DM line,
and a held reading must not claim a set-up the mirror may have left.

    python testing/test_share_hiccup.py

17.12.2026: one failed read of dm_state.json used to drop the last reading
("Not read yet" on the Overview) and keep the share untried for 60 s. Now a
read is retried, the share is looked for again after 10 s, and the engine
holds the last reading — believed for 15 s after OPR1 looked, then
"No fresh reading". No window is opened.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import ls_dm as D                                               # noqa: E402
import ls_engine as E                                           # noqa: E402

FAILED = []

HIGH = [tuple(c) for c in D.REFERENCE_SETUPS[D.POWER_HIGH]]


def check(what, got, want):
    if got != want:
        FAILED.append(f"{what}: got {got!r}, wanted {want!r}")
        print(f"  FAIL  {what}: got {got!r}, wanted {want!r}")
    else:
        print(f"  ok    {what}")


class _FakeEngine:
    """Just what `PollEngine._hold_dm` looks at."""

    def __init__(self, dm=None):
        self._dm = dm

    def take(self, view):
        self._dm = E.PollEngine._hold_dm(self, view)
        return self._dm


def _write_state(tmp, at):
    """OPR1's side: one look at the mirror on High power, written."""
    share = D.Share(roots=[tmp])
    local = D.DmRead(D.STATUS_OK, HIGH, at)
    view = D.exchange(share, local, [])
    check("OPR1 wrote", view.problem, None)


def test_retry_covers_one_miss():
    print("a read that fails once (file being replaced) is tried again")
    with tempfile.TemporaryDirectory() as tmp:
        _write_state(tmp, time.time())
        real = D.read_json
        calls = {"n": 0}

        def flaky(path):
            if Path(path).name == D.STATE_NAME and calls["n"] == 0:
                calls["n"] += 1
                raise PermissionError(32, "being used by another process")
            return real(path)

        D.read_json = flaky
        try:
            view = D.exchange(D.Share(roots=[tmp]), None, [])
        finally:
            D.read_json = real
        check("no problem", view.problem, None)
        check("state read", (view.state or {}).get("status"), D.STATUS_OK)
        check("Overview: the set-up's name",
              D.mirror_now(view)[0], D.POWER_HIGH)


def test_failed_pass_holds_the_reading():
    print("a whole pass fails: the last reading is held, for 15 s only")
    with tempfile.TemporaryDirectory() as tmp:
        at = time.time()
        _write_state(tmp, at)
        share = D.Share(roots=[tmp])
        eng = _FakeEngine()
        good = eng.take(D.exchange(share, None, []))
        check("first pass read", good.held, False)
        real = D.read_json

        def broken(path):
            raise OSError(64, "The specified network name is no longer "
                              "available")

        D.read_json = broken
        try:
            bad = eng.take(D.exchange(share, None, []))
        finally:
            D.read_json = real
        check("problem shown", bool(bad.problem), True)
        check("held", bad.held, True)
        check("still the set-up 5 s after OPR1 looked",
              D.mirror_now(bad, at + 5)[:2], (D.POWER_HIGH, D.TAG_HIGH))
        check("not 'Not read yet'",
              D.mirror_now(bad, at + 5)[0] != "Not read yet", True)
        check("16 s after OPR1 looked: No fresh reading, no tag",
              D.mirror_now(bad, at + 16)[:2], ("No fresh reading", None))
        check("an unheld reading of the same age is still believed",
              D.mirror_now(good, at + 16)[0], D.POWER_HIGH)
        # A second failed pass keeps holding the SAME (old) reading.
        D.read_json = broken
        try:
            share._missed_at = None
            bad2 = eng.take(D.exchange(share, None, []))
        finally:
            D.read_json = real
        check("second miss still held, same time",
              (bad2.held, bad2.state.get("at")), (True, at))
        # The share answers again: a real reading, nothing held.
        share._missed_at = None
        back = eng.take(D.exchange(share, None, []))
        check("back: fresh, not held", (back.held, back.problem), (False, None))


def test_mirror_changed_during_gap():
    print("the mirror changed while the share did not answer")
    with tempfile.TemporaryDirectory() as tmp:
        at = time.time()
        _write_state(tmp, at)
        share = D.Share(roots=[tmp])
        eng = _FakeEngine()
        eng.take(D.exchange(share, None, []))
        real = D.read_json
        D.read_json = lambda path: (_ for _ in ()).throw(OSError("gone"))
        try:
            eng.take(D.exchange(share, None, []))
        finally:
            D.read_json = real
        # OPR1 now reads Low power and the share answers again.
        low = [tuple(c) for c in D.REFERENCE_SETUPS[D.POWER_LOW]]
        D.exchange(D.Share(roots=[tmp]),
                   D.DmRead(D.STATUS_OK, low, at + 8), [])
        share._missed_at = None
        view = eng.take(D.exchange(share, None, []))
        check("the change is shown at the first good read",
              D.mirror_now(view, at + 9)[0], D.POWER_LOW)


def test_held_is_never_saved():
    print("a held reading cannot be saved as a set-up")
    import dm_t
    view = D.DmView({"at": 1000.0, "host": "OPR1", "status": D.STATUS_OK,
                     "colours": [list(c) for c in HIGH]},
                    D.with_references({}), None, "share failed", None,
                    1000.0, held=True)

    class Tab:
        _view = view
    check("no colours to save", dm_t.DmTab._fresh_colours(Tab()), None)
    check("no set-up grid to save",
          dm_t.DmTab._fresh_setup_colours(Tab()), None)


def test_share_looked_for_again_soon():
    print("after a miss the share is looked for again after 10 s, not 60 s")
    with tempfile.TemporaryDirectory() as tmp:
        share = D.Share(roots=[tmp])
        check("found", share.folder() is not None, True)
        share.lost()
        check("right after the miss: not yet", share.folder(), None)
        share._missed_at = time.monotonic() - (D.REPROBE_AFTER_S + 0.5)
        check("after REPROBE_AFTER_S: found again",
              share.folder() is not None, True)
        check("REPROBE_AFTER_S is 10 s", D.REPROBE_AFTER_S, 10.0)


def main():
    for test in (test_retry_covers_one_miss, test_failed_pass_holds_the_reading,
                 test_mirror_changed_during_gap, test_held_is_never_saved,
                 test_share_looked_for_again_soon):
        test()
    print()
    if FAILED:
        print(f"{len(FAILED)} FAILED")
        for f in FAILED:
            print("  " + f)
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()
