"""
Low-level CPVA archiver client for the PV Monitor tab.

These functions are copied verbatim from the standalone PV Monitor app so the
whole toolchain shares one proven implementation.

CPVA host uses a self-signed cert -> TLS verification is disabled for the
archiver session only. (The notifier clients in alerting.py keep TLS ON.)
"""

from __future__ import annotations

import json
import re
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
import urllib3
from requests.adapters import HTTPAdapter

TZ_PRAGUE = ZoneInfo("Europe/Prague")
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

def get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent


APP_DIR = get_app_dir()

# ---------------------------------------------------------------------------
# CPVA archiver API constants
# ---------------------------------------------------------------------------

CPVA_BASE_URL          = "https://10.78.0.57:8443/api/1.0/cpva"
CPVA_SAMPLES_ENDPOINT  = "/samples"
CPVA_CHANNELS_ENDPOINT = "/channels"
CPVA_HTTP_TIMEOUT      = 10.0

# The backup. The CPVA archiver is only a front end: the L3 proxy on .64 (twin
# .65) serves the very same L3 Cassandra - measured 15.10.2026, an identical
# channel list, identical rows, the same speed. So when the CPVA service cannot
# be reached at all (connection refused or reset, HTTP 502/503/504) the same
# question goes there instead, and for the next CPVA_DOWN_S seconds every
# question goes straight to it. Never on a read timeout (same slow database
# behind both) and never on HTTP 500 (the archiver's "too big", which the
# splitter answers). Copied from CSS Logger/cpva_core.py.
L3_PROXY_BASE_URLS = (
    "http://10.78.0.64:8080/l3proxy/archive-access/api/1.0/archive/1",
    "http://10.78.0.65:8080/l3proxy/archive-access/api/1.0/archive/1",
)
CPVA_DOWN_S = 60.0
_UNREACHABLE_HTTP = (502, 503, 504)

# The archives the CPVA archiver does not have. Same hosts, same URL shape.
# L3BT: beam transport and the experimental halls' safety channels (4336 names
# on 15.10.2026, 196 also on CPVA). FCT: facility channels - cooling, power,
# PSI, leak detection (7636 names, 48 also on CPVA). A channel is read from one
# of these only when it lists it and the CPVA archiver does not; the shared
# names stay where they always were. Looked up in this order.
EXTRA_ARCHIVES = {
    "l3bt": ("http://10.78.0.64:8080/l3btproxy/archive-access/api/1.0/archive/1",
             "http://10.78.0.65:8080/l3btproxy/archive-access/api/1.0/archive/1"),
    "fct":  ("http://10.78.0.64:8080/fctproxy/archive-access/api/1.0/archive/1",
             "http://10.78.0.65:8080/fctproxy/archive-access/api/1.0/archive/1"),
}

# The default query window. It is NOT a hard limit of the archiver: what the
# archiver refuses is a response that carries too many samples (measured: fine
# up to roughly 110 000, HTTP 500 above that), so a slowly archived channel
# answers a whole day in one request while a fast one struggles with two hours.
# One hour is simply the span that is safe for every channel without asking
# first. chart_history.py measures the channel's rate and picks a bigger span.
CHUNK_SIZE_NS = int(3600 * 1e9)   # 1 hour in nanoseconds

# The ceiling on ONE answer, and the reason this module has one at all.
#
# A reading is not a number and a timestamp: the archiver sends severity,
# status, quality and a metaData block with every one of them. Measured
# 2026-09-02 on two utility channels: 345 bytes per reading on the wire, and
# about 1.7 KB per reading once json.loads has built the dictionaries - a
# five-fold expansion. So an answer covering a whole day of a channel written
# thirty times a second is ~900 MB on the wire and ~4.5 GB in RAM, and ten of
# those in flight is more memory than the PC has.
#
# That is not theory: on 2026-09-02 a 180-day plot took the laptop down that
# way (Diagnostic at 24 GB of a 31 GB commit limit, desktop frozen, hard power
# off). Nothing refused the oversized answer, because the archiver had happily
# agreed to send it.
#
# So the size is refused HERE, while the body is still arriving: the download
# is abandoned the moment it passes the ceiling, and the caller is told to ask
# for a shorter range instead - which the splitter below already knows how to
# do.
#
# 32 MB is about 93 000 readings, or ~160 MB of RAM once parsed. That leaves
# room above the 60 000 readings chart_history aims for per request (~21 MB),
# so an ordinary plot never trips the ceiling, while ten requests in flight
# cannot cost more than roughly 1.6 GB however wrong the plan was.
MAX_RESPONSE_BYTES = 32 * 1024 * 1024

# The channel list is one big answer by nature (thousands of names) and carries
# no per-reading overhead, so it gets its own, looser ceiling.
MAX_CHANNELS_RESPONSE_BYTES = 64 * 1024 * 1024

# A whole answer must arrive within this many times the request timeout.
DOWNLOAD_DEADLINE_FACTOR = 3.0


class ResponseTooLarge(Exception):
    """The answer passed MAX_RESPONSE_BYTES and was abandoned mid-download.

    Treated exactly like the archiver's own size refusal: ask for less time.
    """

    def __init__(self, n_bytes: int, limit: int):
        self.n_bytes = n_bytes
        self.limit = limit
        super().__init__(f"answer exceeded {limit // (1024 * 1024)} MB "
                         f"and was abandoned - asking for a shorter range")

# Halving a refused request is the only thing that helps - retrying the same
# range never does. Below the floor a failure is a real failure, not a size
# problem.
SPLIT_MIN_SPAN_NS = int(60 * 1e9)          # 1 minute
# Deep enough to get from a whole-day request down to a few minutes. Four
# halvings only reach 1.5 h, which a busy channel still answers with far too
# much - the chunk was then given up on and left a hole in the plot.
SPLIT_MAX_DEPTH   = 8                      # <= 256 pieces per chunk
MAX_CHUNK_SPAN_NS = int(24 * 3600 * 1e9)   # never ask for more than a day at once

_SESSION = requests.Session()
_SESSION.verify = False
# The PV Monitor polls many channels concurrently. urllib3's default pool
# (10 connections) throttles that and forces connection churn -- each evicted
# connection means a fresh TLS handshake on the next request, which is slower
# than the fetch itself. Size the pool to the largest poll concurrency the UI
# allows (poll_max_workers, capped at 64) so the pool is never the bottleneck.
_adapter = HTTPAdapter(pool_connections=64, pool_maxsize=64)
_SESSION.mount("https://", _adapter)
_SESSION.mount("http://", _adapter)


# ---------------------------------------------------------------------------
# CPVA API - HTTP
# ---------------------------------------------------------------------------

def _http_get_json(url: str, timeout: float = CPVA_HTTP_TIMEOUT,
                   max_bytes: int = MAX_RESPONSE_BYTES):
    """GET one JSON answer, refusing to hold more than `max_bytes` of it.

    Streamed rather than taken in one piece so an oversized answer is dropped
    while it is still arriving: `resp.content` would have the whole thing in
    memory before anyone could object, which is exactly how a single plot once
    reached 24 GB. Content-Length is honoured when the server sends one, so an
    answer that announces itself as too big costs no download at all.
    """
    resp = _SESSION.get(
        url,
        timeout=timeout,
        headers={"Accept": "application/json"},
        stream=True,
    )
    try:
        resp.raise_for_status()
        declared = resp.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            raise ResponseTooLarge(int(declared), max_bytes)
        buf = bytearray()
        # `timeout` only limits each socket read, so a server that trickles a
        # few bytes at a time could keep one request (and its pool slot and
        # connection) alive for ever. The whole body gets a deadline too.
        deadline = time.monotonic() + max(1.0, float(timeout)) * DOWNLOAD_DEADLINE_FACTOR
        for part in resp.iter_content(chunk_size=256 * 1024):
            buf += part
            if len(buf) > max_bytes:
                raise ResponseTooLarge(len(buf), max_bytes)
            if time.monotonic() > deadline:
                raise requests.Timeout(
                    f"answer still arriving after "
                    f"{DOWNLOAD_DEADLINE_FACTOR * float(timeout):.0f} s - abandoned")
    finally:
        # Closing a streamed response mid-body is what actually abandons the
        # download; without it the connection stays busy delivering an answer
        # nobody will read.
        resp.close()
    return json.loads(buf)


class ArchiveUnreachable(requests.RequestException):
    """Neither the archiver nor its backup could be reached.

    Deliberately not a ConnectionError: those are split into smaller windows,
    and halving a range never brings a server back.
    """


def _cannot_reach(exc) -> bool:
    """The service is not there at all - as opposed to slow, or answering."""
    if isinstance(exc, requests.ConnectionError):   # refused, reset, SSL, connect timeout
        return True
    code = getattr(getattr(exc, "response", None), "status_code", None)
    return code in _UNREACHABLE_HTTP


_cpva_down_until = 0.0
_DOWN_LOCK = threading.Lock()
BACKUP_STATS = {"backup": 0}


def _cpva_is_down() -> bool:
    with _DOWN_LOCK:
        return time.monotonic() < _cpva_down_until


def _mark_cpva_down() -> None:
    global _cpva_down_until
    with _DOWN_LOCK:
        _cpva_down_until = time.monotonic() + CPVA_DOWN_S


def _get_json_or_backup(cpva_url: str, proxy_path: str,
                        timeout: float = CPVA_HTTP_TIMEOUT):
    """The CPVA archiver, or the L3 proxy when the archiver cannot be reached.

    `proxy_path` is the same question in the proxy's URL shape. The backup gets
    the caller's whole timeout and the same size ceiling. An error from the
    proxy is raised as it is (its HTTP 500 still means "split"); only when
    neither can be reached is it one ArchiveUnreachable naming both.
    """
    first = None
    if not _cpva_is_down():
        try:
            return _http_get_json(cpva_url, timeout=timeout)
        except Exception as exc:
            if not _cannot_reach(exc):
                raise
            _mark_cpva_down()
            first = exc
    with _DOWN_LOCK:
        BACKUP_STATS["backup"] += 1
    try:
        return _proxy_get_json(L3_PROXY_BASE_URLS, proxy_path, timeout)
    except requests.ConnectionError as last:
        if first is None:
            raise
        raise ArchiveUnreachable(
            f"archiver unreachable ({first}); backup L3 proxy: {last}") from last


def _proxy_get_json(base_urls, path: str, timeout: float,
                    max_bytes: int = MAX_RESPONSE_BYTES):
    """GET on a proxy: the first host, and the twin only when the first one
    cannot be reached. Any other error is an answer and is raised as it is."""
    last = None
    for base in base_urls:
        try:
            return _http_get_json(base + path, timeout=timeout, max_bytes=max_bytes)
        except Exception as exc:
            if not isinstance(exc, requests.ConnectionError):
                raise                   # an answer, or a slow one: not the twin's job
            last = exc
    raise last


# ---------------------------------------------------------------------------
# Which archive holds a channel
# ---------------------------------------------------------------------------
# The channel lists are cheap (0.02 s each) and held for the session; every
# cpva_fetch_channels (a picker opening) refreshes them.
_ALL_CHANNELS_PATH = "/channels-by-pattern/" + urllib.parse.quote("*", safe="")
_cpva_names: "set[str] | None" = None
_proxy_names: dict = {}                 # extra archive key -> its names
_lists_tried_at = 0.0
_ROUTE_LOCK = threading.Lock()
# Held for the FIRST load only, so the first polls wait for the lists instead
# of all going to the CPVA archiver while the first one is fetching.
_LOAD_LOCK = threading.Lock()
# A list that failed is tried again after this long, on a background thread
# (see _load_lists); opening the PV picker still refreshes the lists at once
# (cpva_fetch_channels).
_LIST_RETRY_S = 600.0


def _names_of(raw) -> "set[str]":
    return {str(x) for x in raw if isinstance(x, str)} \
        if isinstance(raw, list) else set()


_first_load_done = False
_retry_running = False


def _load_lists(timeout: float = 6.0) -> None:
    """Fill the name lists that are not held yet. Never raises.

    Only the FIRST load makes callers wait (so the first polls do not all go to
    the CPVA archiver while the lists are on their way). A later retry of a
    list that failed runs on a daemon thread: with a proxy host down it takes
    up to ~30 s, and every poll used to sit on the lock for all of it."""
    global _lists_tried_at, _first_load_done, _retry_running
    if _first_load_done:
        with _ROUTE_LOCK:
            if (_cpva_names is not None
                    and all(k in _proxy_names for k in EXTRA_ARCHIVES)):
                return
            if _retry_running or (
                    _lists_tried_at
                    and time.monotonic() - _lists_tried_at < _LIST_RETRY_S):
                return
            _lists_tried_at = time.monotonic()
            _retry_running = True

        def retry():
            global _retry_running
            try:
                _fetch_missing_lists(timeout)
            finally:
                with _ROUTE_LOCK:
                    _retry_running = False

        threading.Thread(target=retry, daemon=True,
                         name="cpva-list-retry").start()
        return
    with _LOAD_LOCK:
        if _first_load_done:
            return
        with _ROUTE_LOCK:
            _lists_tried_at = time.monotonic()
        try:
            _fetch_missing_lists(timeout)
        finally:
            _first_load_done = True


def _fetch_missing_lists(timeout: float) -> None:
    """Read every list not held yet; each one is swapped in under the lock as
    it arrives. Never raises."""
    global _cpva_names
    if _cpva_names is None:
        try:
            names = _names_of(_get_json_or_backup(
                f"{CPVA_BASE_URL}{CPVA_CHANNELS_ENDPOINT}",
                _ALL_CHANNELS_PATH, timeout=timeout))
            with _ROUTE_LOCK:
                _cpva_names = names
        except Exception:
            pass
    for key, urls in EXTRA_ARCHIVES.items():
        if key in _proxy_names:
            continue
        try:
            names = _names_of(_proxy_get_json(urls, _ALL_CHANNELS_PATH, timeout,
                                              MAX_CHANNELS_RESPONSE_BYTES))
            with _ROUTE_LOCK:
                _proxy_names[key] = names
        except Exception:
            pass


def archive_of(channel: str):
    """The extra archive ("l3bt" / "fct") this channel is read from, or None
    for the CPVA archiver (and its backup)."""
    _load_lists()
    with _ROUTE_LOCK:
        lists, cpva = dict(_proxy_names), _cpva_names
    # Without the CPVA list nobody can say the name is ALSO there; the proxies
    # answer the shared names with identical samples, so it is safe.
    if cpva is not None and channel in cpva:
        return None
    for key in EXTRA_ARCHIVES:
        if channel in lists.get(key, ()):
            return key
    return None


def cpva_fetch_samples(channel: str, start_ns: int, end_ns: int,
                       timeout: float = CPVA_HTTP_TIMEOUT) -> list[dict]:
    params = urllib.parse.urlencode({
        "channelName": channel,
        "start": str(start_ns),
        "end":   str(end_ns),
    })
    url  = f"{CPVA_BASE_URL}{CPVA_SAMPLES_ENDPOINT}?{params}"
    proxy_params = urllib.parse.urlencode({"start": str(start_ns),
                                           "end":   str(end_ns)})
    proxy_path = (f"/samples/{urllib.parse.quote(channel, safe='')}"
                  f"?{proxy_params}")
    extra = archive_of(channel)
    if extra is not None:
        data = _proxy_get_json(EXTRA_ARCHIVES[extra], proxy_path, timeout)
    else:
        data = _get_json_or_backup(url, proxy_path, timeout=timeout)
    if not isinstance(data, list):
        raise ValueError(f"Unexpected response shape: {type(data).__name__}")
    return data


def cpva_is_splittable_error(exc: BaseException) -> bool:
    """True when asking for a shorter time range is likely to help.

    The archiver answers HTTP 500 when one response would carry too many
    samples, and a very large response can also die as a read timeout or a
    dropped connection. Everything else - a bad channel name (4xx), a malformed
    answer - would fail again just as hard on half the range.

    Our own size refusal counts too, and is the common case now: the archiver
    is willing to send far more than this program is willing to hold.
    """
    if isinstance(exc, ResponseTooLarge):
        return True
    if isinstance(exc, (requests.Timeout, requests.ConnectionError)):
        return True
    if isinstance(exc, requests.HTTPError):
        resp = getattr(exc, "response", None)
        code = getattr(resp, "status_code", 0) or 0
        return 500 <= code < 600
    return False


def cpva_fetch_samples_split(channel: str, start_ns: int, end_ns: int,
                             timeout: float = CPVA_HTTP_TIMEOUT,
                             min_span_ns: int = SPLIT_MIN_SPAN_NS,
                             max_depth: int = SPLIT_MAX_DEPTH,
                             on_split=None) -> list[dict]:
    """Fetch one range, halving it when the archiver refuses the size, and
    return the readings of the whole range as one list.

    ONLY FOR A RANGE THAT IS MEANT TO FIT IN MEMORY. Splitting makes each
    *answer* smaller; this function then joins them back together, so the
    *result* is as big as the range asked for however finely it was cut. That
    is what filled 24 GB on 2026-09-02: whole-day requests for a busy channel
    were refused, split into pieces the archiver would answer, and every piece
    kept. For a long window use cpva_fetch_samples_piecewise, which hands each
    piece over and forgets it.

    `on_split(channel, span_ns)`, if given, is told the span that failed, so the
    caller can shrink the rest of its plan instead of collecting the same
    refusal a few thousand more times.
    """
    out: list[dict] = []
    cpva_fetch_samples_piecewise(
        channel, start_ns, end_ns, timeout,
        on_piece=lambda s, e, samples: out.extend(samples),
        min_span_ns=min_span_ns, max_depth=max_depth, on_split=on_split)
    return out


@dataclass(frozen=True)
class ChunkTask:
    """One planned request: a channel and the time range to ask it for."""
    channel: str
    start_ns: int
    end_ns: int
    index: int = 0        # the caller's own ordering, echoed back untouched


def cpva_fetch_samples_piecewise(channel: str, start_ns: int, end_ns: int,
                                 timeout: float = CPVA_HTTP_TIMEOUT, *,
                                 on_piece,
                                 on_piece_error=None,
                                 min_span_ns: int = SPLIT_MIN_SPAN_NS,
                                 max_depth: int = SPLIT_MAX_DEPTH,
                                 on_split=None,
                                 cancel_fn=None) -> None:
    """Fetch one range, halving what is refused, handing over each piece as it
    arrives instead of collecting them.

    This is the difference between a bounded read and an unbounded one.
    `cpva_fetch_samples_split` returns `left + right`, so cutting a request up
    makes each *answer* smaller but the *result* just as large - a day of a
    busy channel is millions of readings however it was fetched. Here every
    piece goes to `on_piece(start_ns, end_ns, samples)` and is then dropped, so
    a range costs what its largest piece costs and nothing more.

    A piece that cannot be read is reported to `on_piece_error(start, end,
    exc)` and the rest are still fetched; without that callback the failure is
    raised, as the old function did. `cancel_fn` is asked before every request,
    so a plot given up on stops halfway through a split too.
    """
    def go(cs: int, ce: int, depth: int, after_timeout: bool) -> None:
        if cancel_fn is not None and cancel_fn():
            return
        try:
            samples = cpva_fetch_samples(channel, cs, ce, timeout)
        except Exception as exc:                  # noqa: BLE001 - reported below
            span = ce - cs
            # A timeout or a dropped connection MAY be a too-big answer, so it
            # earns one split. A second one in a row means the archiver (or a
            # proxy host) is slow or gone, and halving further only multiplies
            # the waiting: a 1-hour task once became ~127 requests x 10 s.
            slow = _is_timeout_like(exc)
            if (depth <= 0 or span <= min_span_ns
                    or not cpva_is_splittable_error(exc)
                    or (slow and after_timeout)):
                if on_piece_error is None:
                    raise
                on_piece_error(cs, ce, exc)
                return
            if on_split:
                try:
                    on_split(channel, span)
                except Exception:                 # noqa: BLE001 - advisory only
                    pass
            mid = cs + span // 2
            nxt = after_timeout or slow
            go(cs, mid, depth - 1, nxt)
            # Both ends of the archiver's range are inclusive, so the second
            # half starts one nanosecond later or the boundary sample arrives
            # twice.
            go(mid + 1, ce, depth - 1, nxt)
            return
        on_piece(cs, ce, samples)

    go(start_ns, end_ns, max_depth, False)


def _is_timeout_like(exc: BaseException) -> bool:
    """A timeout or a lost connection - not a size refusal."""
    return isinstance(exc, (requests.Timeout, requests.ConnectionError)) \
        and not isinstance(exc, ResponseTooLarge)


def _fetch_task(task: "ChunkTask", timeout: float, span_hint, on_split, *,
                on_piece, on_piece_error=None, cancel_fn=None) -> None:
    """Fetch one task's range, honouring a span the channel is known to choke on."""
    hint = span_hint.get(task.channel) if span_hint is not None else None
    span = task.end_ns - task.start_ns
    kw = dict(on_piece=on_piece, on_piece_error=on_piece_error,
              on_split=on_split, cancel_fn=cancel_fn)
    if not hint or hint >= span:
        cpva_fetch_samples_piecewise(task.channel, task.start_ns, task.end_ns,
                                     timeout, **kw)
        return
    cs = task.start_ns
    while cs < task.end_ns:
        ce = min(cs + hint, task.end_ns)
        cpva_fetch_samples_piecewise(task.channel, cs, ce, timeout, **kw)
        cs = ce + 1


def cpva_run_chunks(tasks: list["ChunkTask"], *,
                    timeout: float = CPVA_HTTP_TIMEOUT,
                    max_workers: int = 12,
                    on_result=None,
                    on_error=None,
                    progress_fn=None,
                    cancel_fn=None,
                    span_hint: dict | None = None) -> tuple[int, int]:
    """Run every task on one shared pool. Returns (done, failed).

    One pool for all (channel x chunk) pairs, not a pool per channel, so several
    PVs are read at the same time instead of one after the other.

    `on_result(task, samples)` and `on_error(task, exc)` are called **in the
    worker thread**. That is deliberate: a full response can be tens of
    megabytes of dictionaries, so it has to be reduced and dropped where it was
    received. Collecting them all first is what makes a long window run the
    machine out of memory.

    A failing task never stops the others - that is the whole point. The caller
    decides what a gap means.
    """
    total = len(tasks)
    if not total:
        if progress_fn:
            progress_fn(0, 0)
        return 0, 0

    lock = threading.Lock()

    def _note_split(channel: str, span_ns: int) -> None:
        if span_hint is None:
            return
        with lock:
            prev = span_hint.get(channel)
            new = max(SPLIT_MIN_SPAN_NS, span_ns // 2)
            if prev is None or new < prev:
                span_hint[channel] = new

    counts = {"done": 0, "failed": 0}

    def _run(task: "ChunkTask") -> None:
        if cancel_fn is not None and cancel_fn():
            return
        bad = []

        def piece(cs: int, ce: int, samples: list) -> None:
            # Handed over here, in this thread, while the response is still
            # local: the caller reduces it and lets it go. Passing it back to
            # the main loop would keep every answer alive at once. The task is
            # re-cut to the piece's own bounds, so a caller that tracks which
            # stretches were read stays right even when a request was split.
            if on_result:
                on_result(ChunkTask(task.channel, cs, ce, task.index), samples)

        def piece_failed(cs: int, ce: int, exc: BaseException) -> None:
            bad.append(exc)
            if on_error:
                on_error(ChunkTask(task.channel, cs, ce, task.index), exc)

        try:
            _fetch_task(task, timeout, span_hint, _note_split,
                        on_piece=piece, on_piece_error=piece_failed,
                        cancel_fn=cancel_fn)
        except Exception as exc:                  # noqa: BLE001 - reported, not raised
            piece_failed(task.start_ns, task.end_ns, exc)
        with lock:
            if bad:
                counts["failed"] += 1
            else:
                counts["done"] += 1
            seen = counts["done"] + counts["failed"]
        if progress_fn:
            progress_fn(seen, total)

    workers = max(1, min(max_workers, total))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = [ex.submit(_run, t) for t in tasks]
        try:
            for fut in as_completed(futures):
                fut.result()          # re-raise a bug in on_result/on_error
        finally:
            if cancel_fn is not None and cancel_fn():
                # Drop everything still queued instead of paying for requests
                # whose answer nobody wants.
                ex.shutdown(wait=False, cancel_futures=True)
    return counts["done"], counts["failed"]


def cpva_fetch_samples_chunked(channel: str, start_ns: int, end_ns: int,
                               timeout: float = CPVA_HTTP_TIMEOUT,
                               log_fn=None,
                               max_workers: int = 12,
                               progress_fn=None,
                               chunk_ns: int = CHUNK_SIZE_NS,
                               errors: dict | None = None,
                               cancel_fn=None) -> list[dict]:
    """Fetch a channel's samples in parallel time-chunks.

    progress_fn, if given, is called as progress_fn(done, total) after each
    chunk completes so callers can drive a progress bar.

    `cancel_fn`, if given, is asked before every chunk whether the answer is
    still wanted; once it says yes, the chunks still queued are skipped instead
    of being fetched. A year-long window is hundreds of requests, and without
    this there is no way to take back a query that was asked by mistake.

    `errors` decides what a failed chunk means. Left out, the first failure is
    raised and nothing is returned - the historical behaviour. Pass a dict and
    the failure is recorded there instead (`{channel: message}`) while the
    remaining chunks are still fetched, so one unreadable hour costs an hour and
    not the whole query.
    """
    chunks = []
    cs = start_ns
    i = 0

    while cs < end_ns:
        ce = min(cs + chunk_ns, end_ns)
        chunks.append(ChunkTask(channel, cs, ce, i))
        i += 1
        cs = ce

    if not chunks:
        if progress_fn:
            progress_fn(0, 0)
        return []

    if log_fn and len(chunks) > 1:
        log_fn(f"      {channel}: {len(chunks)} chunks")

    results_map = {}
    lock = threading.Lock()
    first_error: list[BaseException] = []

    def _keep(task, samples):
        # Keyed by (chunk, where the piece starts), not by chunk alone: a chunk
        # the archiver refused arrives as several pieces sharing one index, and
        # keying by index would keep only the last of them.
        with lock:
            results_map[(task.index, task.start_ns)] = samples

    def _note(task, exc):
        with lock:
            if not first_error:
                first_error.append(exc)
            if errors is not None:
                errors.setdefault(channel, str(exc))

    cpva_run_chunks(chunks, timeout=timeout, max_workers=max_workers,
                    on_result=_keep, on_error=_note, progress_fn=progress_fn,
                    cancel_fn=cancel_fn)

    if cancel_fn is not None and cancel_fn():
        return []

    if first_error and errors is None:
        raise first_error[0]

    results = []
    for idx in sorted(results_map):
        results.extend(results_map[idx])

    return results


class FetchCancelled(Exception):
    """A reduced read was stopped part-way: the operator cancelled it, or the
    memory guard said the PC is running out. `str(exc)` says which."""


def cpva_fetch_values_reduced(channel: str, start_ns: int, end_ns: int,
                              timeout: float = CPVA_HTTP_TIMEOUT, *,
                              log_fn=None, progress_fn=None,
                              errors: dict | None = None,
                              cancel_fn=None, mem_guard=None,
                              max_workers: int = 6,
                              chunk_ns: int = CHUNK_SIZE_NS):
    """Every finite numeric reading of `channel` over the window, as one
    float64 array in time order, plus the units. For Learn, which needs the
    numbers and nothing else.

    Unlike cpva_fetch_samples_chunked this never holds the window's readings
    as dictionaries: each answer (~1.7 KB per reading once parsed) is turned
    into an 8-bytes-per-reading array in the worker that received it and then
    dropped, so 90 days of a 1 Hz channel costs ~60 MB instead of ~13 GB.

    `errors` works as in cpva_fetch_samples_chunked (left out: the first
    failure is raised; given: recorded as {channel: message}, the rest is still
    read). `cancel_fn` and `mem_guard` (any callable answering True = stop,
    e.g. chart_history._MemoryGuard) are asked before every request; once
    either says stop, FetchCancelled is raised and nothing is returned.
    """
    import numpy as np

    def stop() -> bool:
        return bool((cancel_fn is not None and cancel_fn())
                    or (mem_guard is not None and mem_guard()))

    chunks = []
    cs, i = start_ns, 0
    while cs < end_ns:
        ce = min(cs + chunk_ns, end_ns)
        chunks.append(ChunkTask(channel, cs, ce, i))
        i += 1
        cs = ce
    if not chunks:
        if progress_fn:
            progress_fn(0, 0)
        return np.empty(0, dtype=np.float64), ""
    if log_fn and len(chunks) > 1:
        log_fn(f"      {channel}: {len(chunks)} chunks")

    parts: dict = {}
    units_by_key: dict = {}
    lock = threading.Lock()
    first_error: list = []

    def reduce(task, samples):
        vals = []
        units = ""
        for s in samples:
            v = cpva_decode_value(s)
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                continue
            fv = float(v)
            if fv != fv or fv in (float("inf"), float("-inf")):
                continue
            vals.append(fv)
            if not units:
                units = cpva_decode_units(s)
        arr = np.asarray(vals, dtype=np.float64)
        key = (task.index, task.start_ns)
        with lock:
            parts[key] = arr
            if units:
                units_by_key[key] = units

    def note(task, exc):
        with lock:
            if not first_error:
                first_error.append(exc)
            if errors is not None:
                errors.setdefault(channel, str(exc))

    cpva_run_chunks(chunks, timeout=timeout, max_workers=max_workers,
                    on_result=reduce, on_error=note, progress_fn=progress_fn,
                    cancel_fn=stop)

    if stop():
        why = getattr(mem_guard, "reason", "") if mem_guard is not None else ""
        raise FetchCancelled(why or "cancelled")
    if first_error and errors is None:
        raise first_error[0]

    keys = sorted(parts)
    units = ""
    for k in reversed(keys):          # the newest units win, as before
        if k in units_by_key:
            units = units_by_key[k]
            break
    if not keys:
        return np.empty(0, dtype=np.float64), units
    return np.concatenate([parts[k] for k in keys]), units


def cpva_decode_value(sample: dict):
    val = sample.get("value")

    if val is None:
        return None

    if isinstance(val, (int, float, str)):
        return val

    if isinstance(val, list):
        if len(val) == 1:
            return val[0]

        # Try ASCII decode only for shorter lists
        if len(val) <= 512 and val and all(isinstance(x, int) and 0 <= x < 128 for x in val):
            try:
                decoded = "".join(map(chr, val))
                if decoded.strip():
                    return decoded
            except Exception:
                pass

        return val

    return val


def cpva_decode_units(sample: dict) -> str:
    """Extract the engineering units string from a sample."""
    return (sample.get("metaData") or {}).get("units", "") or ""


def cpva_fetch_channels(timeout: float = CPVA_HTTP_TIMEOUT) -> list[str]:
    url  = f"{CPVA_BASE_URL}{CPVA_CHANNELS_ENDPOINT}"
    data = _get_json_or_backup(url, "/channels-by-pattern/" +
                               urllib.parse.quote("*", safe=""), timeout=timeout)
    if not isinstance(data, list):
        raise ValueError(f"Unexpected response from /channels: {type(data).__name__}")
    global _cpva_names
    out = [str(x) for x in data]
    seen = set(out)
    with _ROUTE_LOCK:
        _cpva_names = set(seen)
    # The L3BT and FCT proxies' names too, so their channels can be picked; the
    # same lists route the reads. A proxy that does not answer adds nothing.
    for key, urls in EXTRA_ARCHIVES.items():
        try:
            extra = _names_of(_proxy_get_json(urls, _ALL_CHANNELS_PATH, timeout,
                                              MAX_CHANNELS_RESPONSE_BYTES))
        except Exception:
            continue
        with _ROUTE_LOCK:
            _proxy_names[key] = set(extra)
        out.extend(sorted(extra - seen))
        seen |= extra
    return out


# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------

def now_ns() -> int:
    return int(datetime.now(timezone.utc).timestamp() * 1e9)


def ns_to_prague(ts_ns: int) -> datetime:
    return datetime.fromtimestamp(ts_ns / 1e9, tz=timezone.utc).astimezone(TZ_PRAGUE)


def ns_to_local_str(ts_ns: int) -> str:
    sec = ts_ns // 1_000_000_000
    ms  = (ts_ns % 1_000_000_000) // 1_000_000
    dt  = datetime.fromtimestamp(sec)
    return f"{dt:%Y-%m-%d %H:%M:%S}.{ms:03d}"


def ns_to_prague_str(ts_ns: int) -> str:
    return ns_to_prague(ts_ns).strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------------------
# PV name shortening
# ---------------------------------------------------------------------------

# Segments stripped from PV names for display (case-insensitive).
_STRIP_PATTERNS = re.compile(
    r"HAPLS[-_]?|"
    r"ENER[-_]?|"
    r"[-_]?IN[-_]?|"
    r"[-_]?LT\d[-_]?|"
    r"[-_]?DIAG\d?[-_]?|"
    r"[-_]{2,}",
    re.IGNORECASE,
)


def shorten_pv_name(full_name: str) -> str:
    """
    Return a compact display label, e.g.:
      HAPLS-ENER-IN-PFM8-LT1-DIAG2:Energy.value  ->  PFM8 - Energy
    """
    if ":" in full_name:
        device_part, field_part = full_name.split(":", 1)
    else:
        device_part, field_part = full_name, ""

    device = _STRIP_PATTERNS.sub("_", device_part)
    device = re.sub(r"_+", "_", device).strip("_")

    field = field_part.split(".")[0] if field_part else ""

    if device and field:
        return f"{device} - {field}"
    return device or field or full_name
