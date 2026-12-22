"""A scratch share that stops answering (WinError 121, 17.12.2026) must not
fail a build, lose the live version or stay unreported.

Run:  py -m pytest testing/test_share_outage.py -q
"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import dt_core as core  # noqa: E402
from test_core import _fake_build, env  # noqa: E402,F401


def _share_error():
    return OSError(22, "The semaphore timeout period has expired", None, 121)


def _flaky_copy(monkeypatch, under: Path, fails: int):
    """copy2 into `under` fails `fails` times with a share error, then works."""
    real = shutil.copy2
    left = {"n": fails}

    def copy2(src, dst, *a, **k):
        if Path(dst).is_relative_to(under) and left["n"] > 0:
            left["n"] -= 1
            raise _share_error()
        return real(src, dst, *a, **k)
    monkeypatch.setattr(core.shutil, "copy2", copy2)
    return left


def _no_sleep(monkeypatch):
    slept = []
    monkeypatch.setattr(core.time, "sleep", lambda s: slept.append(s))
    return slept


def test_scratch_hiccup_is_retried(env, monkeypatch):
    slept = _no_sleep(monkeypatch)
    _fake_build(env["dist"], "App", "v1.0.0")
    _flaky_copy(monkeypatch, env["scratch"], fails=3)
    log = []
    stats, _ = core.deploy_one_program(env["dist"] / "App", "v1.0.0",
                                       [env["scratch"], env["share"]], log=log.append)
    assert stats["scratch_failed"] == 0 and stats["dest_ok"] == 2
    assert (env["scratch"] / "App" / "App v1.0.0.exe").read_bytes() == b"MZv1.0.0"
    assert not list((env["scratch"] / "App").glob("*.partial"))
    assert slept[:3] == [5, 15, 30]
    assert any("not answering" in line for line in log)


def test_scratch_down_keeps_old_version_and_reports(env, monkeypatch):
    _no_sleep(monkeypatch)
    _fake_build(env["dist"], "App", "v1.0.0")
    core.deploy_one_program(env["dist"] / "App", "v1.0.0", [env["scratch"]])
    _fake_build(env["dist"], "App", "v1.0.1")
    _flaky_copy(monkeypatch, env["scratch"], fails=10 ** 6)
    monkeypatch.setattr(core, "SCRATCH_RETRY_SECONDS", 0.2)
    stats, _ = core.deploy_one_program(env["dist"] / "App", "v1.0.1",
                                       [env["scratch"], env["share"]])
    tgt = env["scratch"] / "App"
    # The old exe was never archived: the operators can still start it.
    assert (tgt / "App v1.0.0.exe").exists()
    assert not (tgt / "App v1.0.1.exe").exists()
    assert not list(tgt.glob("*.partial"))
    assert stats["scratch_failed"] == 1 and stats["exe_failed"] == 1
    # SharePoint still got it.
    assert (env["share"] / "App" / "App v1.0.1.exe").exists()

    per = [{"name": "App", "version": "v1.0.1", "dest_ok": stats["dest_ok"],
            "error": None, "scratch_failed": stats["scratch_failed"]}]
    text = core.overall_summary(per, [env["scratch"], env["share"]], 1.0, 1)
    assert "NOT ON SCRATCH" in text


def test_sharepoint_gets_one_try_only(env, monkeypatch):
    slept = _no_sleep(monkeypatch)
    _fake_build(env["dist"], "App", "v1.0.0")
    _flaky_copy(monkeypatch, env["share"], fails=1)
    stats, _ = core.deploy_one_program(env["dist"] / "App", "v1.0.0",
                                       [env["scratch"], env["share"]])
    assert slept == []
    assert stats["scratch_failed"] == 0 and stats["exe_failed"] == 1


def test_locked_file_is_not_waited_for(env, monkeypatch):
    slept = _no_sleep(monkeypatch)
    retry = core.ShareRetry(60, lambda m: None, "App", env["scratch"])

    def locked():
        raise PermissionError(13, "in use", None, 32)
    try:
        retry.run(locked, "EXE")
        raise AssertionError("should raise")
    except PermissionError:
        pass
    assert slept == []


def test_versions_txt_outage_never_fails_and_catches_up(env, monkeypatch):
    _no_sleep(monkeypatch)
    core.write_version_to_txt("Other", "2.0.0")
    real_read = core._read_versions_file

    def down():
        raise _share_error()
    monkeypatch.setattr(core, "_read_versions_file", down)
    log = []
    assert core.write_version_to_txt("App", "1.0.0", log.append) is False
    assert any("kept on this PC" in line for line in log)
    # The builder still sees the new version as the last one.
    assert core.read_versions_txt(force=True)["App"] == "v1.0.0"
    # Nothing was wiped while the share was down.
    vt = core.versions_txt_path()
    assert vt.read_text(encoding="utf-8") == "Other = v2.0.0\n"

    monkeypatch.setattr(core, "_read_versions_file", real_read)
    assert core.write_version_to_txt("Third", "0.1.0") is True
    assert vt.read_text(encoding="utf-8") == ("App = v1.0.0\nOther = v2.0.0\nThird = v0.1.0\n")
    assert not core.pending_versions_path().exists()
