"""Slow down password guessing: a short wait after several failed logins.

The counts are kept in memory (one set per app), so they reset when the server
restarts. That is enough to make guessing slow without a database table.
"""

import time

from flask import current_app

MAX_FAILURES = 5
WAIT_S = 60


def _failures():
    """{username: (number of failures, time of the last one)}"""
    return current_app.extensions.setdefault("login_failures", {})


def seconds_to_wait(username):
    """How long this username must wait before another try; 0 when it may try."""
    count, last = _failures().get(username, (0, 0))
    if count < MAX_FAILURES:
        return 0
    return max(0, round(last + WAIT_S - time.monotonic()))


def record_failure(username):
    failures = _failures()
    now = time.monotonic()
    # Forget old entries, so the counts expire and the dict cannot keep growing.
    for name, (_, last) in list(failures.items()):
        if now - last >= WAIT_S:
            failures.pop(name, None)
    count, _ = failures.get(username, (0, 0))
    failures[username] = (count + 1, now)


def clear_failures(username):
    _failures().pop(username, None)
