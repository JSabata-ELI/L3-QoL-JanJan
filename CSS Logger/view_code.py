"""
view_code.py  —  "Copy view code" / "Open view code" of the CSS Logger.

A view code carries everything one setting tab shows, so that someone else —
on another PC — gets exactly the same picture: the channels, their names,
colours, lines and Y ranges, the custom PVs (formulas included), conditions,
the ramp settings, reference lines, graph settings, the fixed period that was
on screen (a Live tab is frozen at the moment of copying), the zoom, the blue
selection and the inner tab (Graph, XY, …).

Normally the code is short — ``CSSL-7K4QX2`` — and the whole view is a small
file on the scratch share (shared_store.py):

    <scratch>\\Software\\CSS Logger\\shared\\views\\CSSL-7K4QX2.json

When the share cannot be reached, the code is the whole view itself, packed:
``CSSL:`` followed by compressed base64 — long, but it works anywhere.

The payload itself is built and applied by CSSLoggerWidget (main.py:
``_view_code_payload`` / ``_open_view_payload``); this module only stores,
finds and packs it.
"""

from __future__ import annotations

import base64
import json
import re
import secrets
import zlib

import shared_store

VIEWS_SUBDIR = "views"
PREFIX_SHORT = "CSSL-"
PREFIX_LONG = "CSSL:"
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"      # no 0/O, 1/I/L
_CODE_LEN = 6
_SHORT_RE = re.compile(r"CSSL-([" + _ALPHABET + r"]{" + str(_CODE_LEN) + r"})",
                       re.IGNORECASE)
# The long code's body: base64url characters, line breaks allowed in between
# (a chat wraps a long line), spaces not — a space ends the code.
_LONG_RE = re.compile(r"CSSL:\s*([A-Za-z0-9_\-=]+(?:\r?\n[A-Za-z0-9_\-=]+)*)",
                      re.IGNORECASE)
FORMAT_VERSION = 1

shared_store.start()


class ViewCodeError(Exception):
    """A code that cannot be opened; the message says why, in plain words."""


def _new_code() -> str:
    return PREFIX_SHORT + "".join(secrets.choice(_ALPHABET) for _ in range(_CODE_LEN))


def pack(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return PREFIX_LONG + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode("ascii")


def unpack(text: str) -> dict:
    body = text.strip()[len(PREFIX_LONG):]
    body = "".join(body.split())
    try:
        raw = zlib.decompress(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        raise ViewCodeError("The long code is damaged — copy it again whole.")
    if not isinstance(data, dict):
        raise ViewCodeError("That is not a CSS Logger view code.")
    return data


def save(payload: dict) -> "tuple[str, bool]":
    """Store ``payload`` and return (code, short). ``short`` False means the
    share was not reachable and the code is the packed payload itself."""
    payload = dict(payload)
    payload["format"] = FORMAT_VERSION
    root = shared_store.folder()
    if root is not None:
        folder = root / VIEWS_SUBDIR
        for _ in range(20):
            code = _new_code()
            path = folder / f"{code}.json"
            if path.exists():
                continue
            payload["code"] = code
            try:
                shared_store.write_json(path, payload)
                return code, True
            except OSError:
                break
    payload.pop("code", None)
    return pack(payload), False


def find_code(text: str) -> str:
    """The code inside ``text`` (pasted from a chat, with words around it),
    upper-cased; "" when there is none."""
    if not text:
        return ""
    t = text.strip()
    # A long code can sit anywhere in the text too ("here you go: CSSL:…"),
    # and a chat may have wrapped it over several lines.
    m = _LONG_RE.search(t)
    if m:
        wrapped = PREFIX_LONG + m.group(1)
        single = PREFIX_LONG + m.group(1).split()[0] if m.group(1).split() else ""
        for cand in (wrapped, single):
            try:
                unpack(cand)
                return cand
            except ViewCodeError:
                pass
        return single or wrapped
    m = _SHORT_RE.search(t)
    return (PREFIX_SHORT + m.group(1).upper()) if m else ""


def load(text: str) -> dict:
    """The payload for a code (short or long). Raises ViewCodeError."""
    code = find_code(text)
    if not code:
        raise ViewCodeError("No view code found. A code looks like CSSL-7K4QX2.")
    if code.upper().startswith(PREFIX_LONG):
        return unpack(code)
    root = shared_store.folder()
    if root is None:
        raise ViewCodeError("The scratch share is not reachable, so the short "
                            f"code {code} cannot be looked up. Ask for the long "
                            "code (it is given when the share is down).")
    data = shared_store.read_json(root / VIEWS_SUBDIR / f"{code}.json")
    if not isinstance(data, dict):
        raise ViewCodeError(f"No view with the code {code} was found.")
    return data
