"""The operator's own camera names: where they are kept and how they travel.

cam_names_store.py on its own (no Qt). The share and %APPDATA% are replaced by
temp folders; the real ones are never touched. What this checks:

* a name is written to this computer's file AND to
  <share>\\Image Tools\\shared\\<COMPUTERNAME>\\camera_names.json;
* names found only in the old <share>\\Image Tools settings folder are copied
  into the new place (the old file stays);
* another station's folder is a different file;
* with the share out of reach the name is kept on this computer, and the next
  read that reaches the share puts it there;
* names on the share win over older local ones, and are copied down;
* an empty name takes the own name away;
* a dead share root does not hold anything up past the deadline.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cam_names_store as S       # noqa: E402

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def setup(tmp: Path, share_ok: bool = True):
    share = tmp / "share"
    if share_ok:
        share.mkdir(parents=True, exist_ok=True)
    local = tmp / "appdata" / "camera_names.json"
    S.SHARE_CANDIDATES = (str(share),)
    S.local_path = lambda: local
    S._reset_for_tests()
    return share, local


def main():
    os.environ["COMPUTERNAME"] = "TESTSTATION1"
    tmp = Path(tempfile.mkdtemp(prefix="cam_names_test_"))

    print("-- saving reaches both places --")
    share, local = setup(tmp / "a")
    S.set_name("C03-081-PCW3NF", "PCW3 near field", wait=True)
    sp = share / "Image Tools" / "shared" / "TESTSTATION1" / "camera_names.json"
    check("per-station file on the share", sp.is_file(), str(sp))
    check("local copy written", local.is_file())
    if sp.is_file():
        payload = json.loads(sp.read_text(encoding="utf-8"))
        check("share holds the name",
              payload["names"].get("C03-081-PCW3NF") == "PCW3 near field", str(payload))
        check("share file names its station", payload.get("station") == "TESTSTATION1")
    check("get returns it", S.get("C03-081-PCW3NF") == "PCW3 near field")

    print("-- another station has its own folder --")
    os.environ["COMPUTERNAME"] = "OTHERPC"
    check("different file", S.share_path(str(share)) != sp, str(S.share_path(str(share))))
    os.environ["COMPUTERNAME"] = "TESTSTATION1"

    print("-- empty takes the name away --")
    S.set_name("C03-081-PCW3NF", "  ", wait=True)
    check("gone", S.get("C03-081-PCW3NF") == "")
    check("gone on the share too",
          "C03-081-PCW3NF" not in json.loads(sp.read_text(encoding="utf-8"))["names"])

    print("-- share out of reach: kept here, put on the share later --")
    share, local = setup(tmp / "b", share_ok=False)
    t0 = time.monotonic()
    S.set_name("L3-OM1NF-C311", "OM1 NF", timeout_s=1.0, wait=True)
    check("set returns quickly", time.monotonic() - t0 < 2.5, f"{time.monotonic() - t0:.1f} s")
    check("kept on this computer",
          json.loads(local.read_text(encoding="utf-8"))["names"].get("L3-OM1NF-C311") == "OM1 NF")
    share.mkdir(parents=True)        # the share is back
    S._reset_for_tests()
    S.refresh_from_share(timeout_s=1.0)
    sp = share / "Image Tools" / "shared" / "TESTSTATION1" / "camera_names.json"
    check("pushed to the share on the next read", sp.is_file()
          and json.loads(sp.read_text(encoding="utf-8"))["names"].get("L3-OM1NF-C311") == "OM1 NF")

    print("-- share names win over older local ones --")
    share, local = setup(tmp / "c")
    S._write(local, {"CAM-A": "old local"})
    old = time.time() - 3600
    os.utime(local, (old, old))
    sp = S.share_path(str(share))
    S._write(sp, {"CAM-A": "from the share", "CAM-B": "second"})
    S._reset_for_tests()
    changed = S.refresh_from_share(timeout_s=1.0)
    check("names changed", changed is True)
    check("share wins", S.get("CAM-A") == "from the share" and S.get("CAM-B") == "second")
    check("copied down", json.loads(local.read_text(encoding="utf-8"))["names"]
          == {"CAM-A": "from the share", "CAM-B": "second"})

    print("-- newer local names (renamed offline) go up instead --")
    share, local = setup(tmp / "d")
    sp = S.share_path(str(share))
    S._write(sp, {"CAM-A": "stale share"})
    old = time.time() - 3600
    os.utime(sp, (old, old))
    S._write(local, {"CAM-A": "renamed offline"})
    S._reset_for_tests()
    S.refresh_from_share(timeout_s=1.0)
    check("local kept", S.get("CAM-A") == "renamed offline")
    check("share updated", json.loads(sp.read_text(encoding="utf-8"))["names"]
          .get("CAM-A") == "renamed offline")

    print("-- names in the old folder are copied into the new one --")
    share, local = setup(tmp / "e")
    old_sp = share / "Image Tools settings" / "TESTSTATION1" / "camera_names.json"
    S._write(old_sp, {"CAM-OLD": "from the old folder"})
    S._reset_for_tests()
    S.refresh_from_share(timeout_s=1.0)
    sp = S.share_path(str(share))
    check("old names used", S.get("CAM-OLD") == "from the old folder")
    check("copied into the new place", sp.is_file()
          and json.loads(sp.read_text(encoding="utf-8"))["names"]
          .get("CAM-OLD") == "from the old folder", str(sp))
    check("old file left alone", old_sp.is_file())

    print("-- a dead root is given up on time --")
    S.SHARE_CANDIDATES = (r"\\no-such-host-for-test.invalid\scratch\Software",)
    S._reset_for_tests()
    t0 = time.monotonic()
    S.refresh_from_share(timeout_s=1.0)
    dt = time.monotonic() - t0
    check("bounded by the deadline", dt < 2.5, f"{dt:.1f} s")

    print("\n" + ("ALL PASS" if not FAILURES else f"{len(FAILURES)} FAILURE(S): "
                  + "; ".join(FAILURES)))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
