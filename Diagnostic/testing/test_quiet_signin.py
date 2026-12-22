"""An expired canteen sign-in is renewed by the program itself.

WHY
    2026-10-29: `/food` answered with a menu a week old and "The OKbase sign-in
    has expired, so this cannot get any newer until it is renewed in Settings".
    The company sign-on lapses after about a day whatever the keepalive does,
    and nothing renewed it until somebody pressed "Sign in with Edge" by hand.
    That press is silent (~5 s, no clicks) because Microsoft's own cookies stay
    in the profile — so the program now does it itself when somebody asks.

    The unattended window must never take the keyboard (off screen, opened
    without activation), must never close a window a person is signing in in,
    and must give up quickly when Microsoft wants a person.

Nothing here opens a browser, touches the network or writes the real
okbase.json.
"""
from __future__ import annotations

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import edge_cdp  # noqa: E402
import okbase_menu as om  # noqa: E402

FRESH = "JSESSIONID=new; _shibsession_1=today"


@pytest.fixture(autouse=True)
def no_real_disk(monkeypatch):
    saved: dict = {}
    monkeypatch.setattr(om, "save_user_settings",
                        lambda values: (saved.update(values), "")[1])
    monkeypatch.setattr(edge_cdp, "_quiet_last", 0.0)
    return saved


# --------------------------------------------------------------------------- #
# The window
# --------------------------------------------------------------------------- #

def test_a_quiet_window_is_off_screen_and_not_throttled():
    args = edge_cdp.launch_args("msedge.exe", "C:/p", 1, "https://x/y", quiet=True)
    assert f"--window-position={edge_cdp.QUIET_POSITION}" in args
    for flag in edge_cdp.QUIET_FLAGS:
        assert flag in args
    assert not any("headless" in a for a in args)
    assert args[-1] == "https://x/y"


def test_the_settings_button_window_is_unchanged():
    args = edge_cdp.launch_args("msedge.exe", "C:/p", 1, "https://x/y")
    assert not any(a.startswith("--window-position") for a in args)


def test_a_quiet_window_asks_not_to_be_activated():
    info = edge_cdp._no_activate_startupinfo()
    if info is None:
        pytest.skip("not Windows")
    assert info.wShowWindow == edge_cdp.SW_SHOWNOACTIVATE


class _Proc:
    def poll(self):
        return None

    def terminate(self):
        pass


class _Ws:
    def __init__(self, url="ws://test", timeout=20.0):
        pass

    def call(self, method, params=None, timeout=20.0):
        return {}, ""

    def close(self):
        pass


def _stub_window(monkeypatch, page: str):
    front = []
    monkeypatch.setattr(edge_cdp, "POLL_S", 0.0)
    monkeypatch.setattr(edge_cdp, "launch",
                        lambda url, port, quiet=False: (_Proc(), ""))
    monkeypatch.setattr(edge_cdp, "browser_socket_url",
                        lambda port, wait_s=0.0, proc=None: ("ws://test", ""))
    monkeypatch.setattr(edge_cdp, "_Ws", _Ws)
    monkeypatch.setattr(edge_cdp, "bring_to_front",
                        lambda port: front.append(port) or "")
    monkeypatch.setattr(edge_cdp, "browser_is_up", lambda port: True)
    monkeypatch.setattr(edge_cdp, "all_cookies", lambda ws: ([], ""))
    monkeypatch.setattr(edge_cdp, "page_url", lambda ws: page)
    monkeypatch.setattr(edge_cdp, "navigate", lambda port, url: "")
    monkeypatch.setattr(edge_cdp, "pick_account",
                        lambda port, account: ("not-offered", ""))
    # Never the real one: it would ask Windows for processes and kill them.
    _SWEPT[:] = []
    monkeypatch.setattr(edge_cdp, "close_profile_edges",
                        lambda folder=None: _SWEPT.append(1) or 1)
    return front


_SWEPT: list = []


def test_a_prompt_for_a_person_ends_the_quiet_walk(monkeypatch):
    front = _stub_window(monkeypatch,
                         "https://login.microsoftonline.com/x/oauth2/authorize")
    monkeypatch.setattr(edge_cdp, "QUIET_PROMPT_S", 0.05)
    line, err = edge_cdp.renew(account="me@x", timeout_s=5.0, quiet=True)
    assert line == ""
    assert err == edge_cdp.NEEDS_PERSON
    assert front == [], "a quiet window was brought to the front"
    # Its own window still answering after Browser.close is a leftover that
    # would block every later quiet sign-in: it is closed.
    assert _SWEPT == [1]


def test_the_settings_button_window_is_never_swept(monkeypatch):
    _stub_window(monkeypatch, "https://login.microsoftonline.com/x")
    edge_cdp.renew(account="me@x", timeout_s=0.2)
    assert _SWEPT == []


def test_the_settings_button_still_waits_for_the_person(monkeypatch):
    front = _stub_window(monkeypatch,
                         "https://login.microsoftonline.com/x/oauth2/authorize")
    monkeypatch.setattr(edge_cdp, "QUIET_PROMPT_S", 0.0)
    line, err = edge_cdp.renew(account="me@x", timeout_s=0.3)
    assert err != edge_cdp.NEEDS_PERSON
    assert front, "the visible window must come to the front"


def test_a_quiet_walk_never_closes_a_browser_already_open(monkeypatch):
    closed = []
    monkeypatch.setattr(edge_cdp, "launch",
                        lambda url, port, quiet=False: (_Proc(), ""))
    monkeypatch.setattr(edge_cdp, "browser_socket_url",
                        lambda port, wait_s=0.0, proc=None:
                        ("", edge_cdp.HANDED_OFF))
    monkeypatch.setattr(edge_cdp, "close_profile_edges",
                        lambda folder=None: closed.append(1) or 1)
    line, err = edge_cdp.renew(quiet=True)
    assert line == "" and err == edge_cdp.HANDED_OFF
    assert closed == []


# --------------------------------------------------------------------------- #
# quiet_renew
# --------------------------------------------------------------------------- #

@pytest.fixture
def renew_calls(monkeypatch):
    calls = []

    def fake_renew(**kw):
        calls.append(kw)
        return FRESH, ""

    monkeypatch.setattr(edge_cdp, "renew", fake_renew)
    monkeypatch.setattr(edge_cdp, "profile_edge_pids", lambda folder=None: [])
    import secrets_util
    monkeypatch.setattr(secrets_util, "encrypt_secret", lambda s: "enc:" + s)
    return calls


def test_a_renewed_sign_in_is_saved_and_used_at_once(renew_calls, no_real_disk):
    settings = {"okbase_account": "me@eli-laser.eu"}
    line, why = edge_cdp.quiet_renew(settings)
    assert (line, why) == (FRESH, "")
    assert renew_calls[0]["quiet"] is True
    assert renew_calls[0]["account"] == "me@eli-laser.eu"
    assert renew_calls[0]["timeout_s"] == edge_cdp.QUIET_TIMEOUT_S
    assert settings["okbase_session_cookie"] == "enc:" + FRESH
    assert no_real_disk["okbase_session_cookie"] == "enc:" + FRESH


def test_not_twice_in_a_row(renew_calls):
    edge_cdp.quiet_renew({})
    line, why = edge_cdp.quiet_renew({})
    assert line == "" and why
    assert len(renew_calls) == 1


def test_stands_aside_while_a_person_is_signing_in(renew_calls, monkeypatch):
    monkeypatch.setattr(edge_cdp, "profile_edge_pids", lambda folder=None: [42])
    line, why = edge_cdp.quiet_renew({})
    assert line == "" and "already open" in why
    assert renew_calls == []


# --------------------------------------------------------------------------- #
# retry_signed_in
# --------------------------------------------------------------------------- #

def test_a_working_sign_in_is_left_alone(monkeypatch):
    monkeypatch.setattr(edge_cdp, "quiet_renew",
                        lambda s: pytest.fail("signed in for nothing"))
    assert edge_cdp.retry_signed_in({}, lambda s: ("menu", "")) == \
        ("menu", "", "")


def test_an_unreachable_portal_is_not_a_reason_to_sign_in(monkeypatch):
    monkeypatch.setattr(edge_cdp, "quiet_renew",
                        lambda s: pytest.fail("signed in for nothing"))
    err = om.PORTAL_UNREACHABLE + " (HTTP 502)"
    assert edge_cdp.retry_signed_in({}, lambda s: ({}, err))[2] == ""


def test_an_expired_sign_in_is_renewed_and_the_read_repeated(monkeypatch):
    monkeypatch.setattr(edge_cdp, "quiet_renew", lambda s: (FRESH, ""))
    answers = [({}, om.SESSION_EXPIRED), ("menu", "")]
    result = edge_cdp.retry_signed_in({}, lambda s: answers.pop(0))
    assert result == ("menu", "", edge_cdp.SIGNED_IN_AGAIN)
    assert "signed in again" in edge_cdp.renewal_note(result[2])


def test_a_failed_renewal_says_what_a_person_must_do(monkeypatch):
    monkeypatch.setattr(edge_cdp, "quiet_renew",
                        lambda s: ("", edge_cdp.NEEDS_PERSON))
    result = edge_cdp.retry_signed_in({}, lambda s: ({}, om.SESSION_EXPIRED))
    assert result == ({}, om.SESSION_EXPIRED, edge_cdp.NEEDS_PERSON)
    note = edge_cdp.renewal_note(result[2])
    assert "Sign in with Edge" in note and "microsoft wants a person" in note
