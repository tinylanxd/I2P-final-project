"""Search for restaurants near a point on OpenStreetMap (Overpass API).

No Flask views here, and no packages beyond the standard library except for
translating the category and distance texts. Every result is a
dict with: name, address, category, distance_m, distance_text, latitude,
longitude, open_now (True = open, False = closed, None = no opening hours in
OpenStreetMap, so we cannot tell) and osm_id.
"""

import json
import queue
import re
import sys
import threading
import time
import zlib
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from . import places
from .i18n import t
from .picker import distance_m, format_distance

# Public Overpass servers, in order of preference. Each one is often busy, or
# limits how many queries one address may send, so the next one steps in (see
# fetch_elements). Every query sends the searched position to the servers asked.
OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)
REQUEST_TIMEOUT_S = 15
# Ask the next server too when there is no answer after this long.
NEXT_SERVER_AFTER_S = 4
# A server that failed is only a last resort for this long.
SKIP_FAILED_S = 3 * 60
RADIUS_M = 1500
# Where saved places can step in (see places.py), stop waiting after this long.
SAVED_AFTER_S = 8

# Found places are reused for searches this close to an earlier one. Only the
# position and the OpenStreetMap data are kept, in memory: no user, no disk, no log.
CACHE_DISTANCE_M = 100
CACHE_MAX_AGE_S = 24 * 60 * 60
CACHE_MAX_ENTRIES = 50
# OpenStreetMap "amenity" values we search for, and the label we show.
AMENITIES = {"restaurant": "餐廳", "cafe": "咖啡廳", "fast_food": "速食店"}
USER_AGENT = "I2P-final-project/1.0 (class project)"

# Taiwan has no daylight saving time, so a fixed UTC+8 is always right, and it
# needs no time zone database (which Windows does not ship with Python).
TAIWAN_TZ = timezone(timedelta(hours=8))


class OsmError(Exception):
    """The Overpass query failed (no connection, timeout, bad answer...)."""


# --------------------------------------------------------- opening hours

_DAYS = {"mo": 0, "tu": 1, "we": 2, "th": 3, "fr": 4, "sa": 5, "su": 6}
_RULE_RE = re.compile(
    r"^(?:(?P<days>[A-Za-z][A-Za-z,\-\s]*?)\s+)?"
    r"(?P<times>(?:\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2}(?:\s*,\s*)?)+|off|closed)$",
    re.IGNORECASE,
)
_RANGE_RE = re.compile(r"(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})")


def _parse_days(text):
    """'Mo-Fr,Su' -> {0, 1, 2, 3, 4, 6}; None if something is not understood."""
    result = set()
    for part in text.replace(" ", "").split(","):
        part = part.lower()
        if "-" in part:
            first, _, last = part.partition("-")
            if first not in _DAYS or last not in _DAYS:
                return None
            day = _DAYS[first]
            while True:
                result.add(day)
                if day == _DAYS[last]:
                    break
                day = (day + 1) % 7
        elif part in _DAYS:
            result.add(_DAYS[part])
        else:
            return None
    return result


def _parse_schedule(opening_hours):
    """{weekday: [(start minute, end minute), ...]}, or None if not understood."""
    schedule = {day: [] for day in range(7)}
    rules = [rule.strip() for rule in opening_hours.split(";") if rule.strip()]
    if not rules:
        return None
    for rule in rules:
        match = _RULE_RE.match(rule)
        if not match:
            return None
        days = set(range(7)) if not match.group("days") else _parse_days(match.group("days"))
        if days is None:
            return None
        times = match.group("times").lower()
        ranges = []
        if times not in ("off", "closed"):
            for h1, m1, h2, m2 in _RANGE_RE.findall(times):
                ranges.append((int(h1) * 60 + int(m1), int(h2) * 60 + int(m2)))
        for day in days:  # a later rule replaces an earlier one for the same day
            schedule[day] = ranges
    return schedule


def is_open_now(opening_hours, now):
    """Is a place with these OpenStreetMap opening_hours open at `now`?

    `now` must be a datetime in local time. Understands 24/7, ranges such as
    "Mo-Fr 09:00-18:00; Sa 10:00-14:00", several ranges a day, "off" and hours
    past midnight. Anything fancier (public holidays, sunrise...) gives None.
    """
    if not opening_hours:
        return None
    text = opening_hours.strip()
    if text == "24/7":
        return True
    schedule = _parse_schedule(text)
    if schedule is None:
        return None

    today = now.weekday()
    yesterday = (today - 1) % 7
    minute = now.hour * 60 + now.minute

    for start, end in schedule[today]:
        if end > start:
            if start <= minute < end:
                return True
        elif minute >= start:  # runs past midnight: the evening part
            return True
    for start, end in schedule[yesterday]:
        if end <= start and minute < end:  # the early-morning part of last night
            return True
    return False


# ------------------------------------------------------------- Overpass


def build_query(lat, lon, radius_m):
    amenities = "|".join(AMENITIES)
    return (
        "[out:json][timeout:15];"
        f'nwr["amenity"~"^({amenities})$"](around:{int(radius_m)},{lat:.6f},{lon:.6f});'
        "out center tags;"
    )


def _describe(error):
    """A short, position-free description such as "HTTP 429" or "TimeoutError"."""
    code = getattr(error, "code", None)  # set on HTTP errors
    return f"HTTP {code}" if code else type(error).__name__


_lock = threading.Lock()  # guards the two below
_failed_at = {}  # server URL -> time.monotonic() of its last failure
_cache = []  # (time.monotonic(), lat, lon, radius_m, compressed elements), oldest first


def clear_memory():
    """Forget the cached places and which servers failed (used by the tests)."""
    with _lock:
        _failed_at.clear()
        _cache.clear()


def _threads_work():
    """uWSGI (used by PythonAnywhere) does not run threads by default: a search
    that waits for one would hang. The uwsgi module only exists inside uWSGI."""
    return "uwsgi" not in sys.modules


def _ask(url, body, timeout=REQUEST_TIMEOUT_S):
    """(elements, None) from one server, or (None, description of the problem)."""
    request = Request(url, data=body, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("unexpected answer")
        # An overloaded server may answer 200 with an error note and no data.
        if "runtime error" in str(data.get("remark", "")):
            raise ValueError("the server reported an error")
    except (OSError, ValueError, HTTPException) as exc:
        with _lock:
            _failed_at[url] = time.monotonic()
        # Only the server name and the kind of error are kept, never the position.
        return None, f"{urlsplit(url).hostname}: {_describe(exc)}"
    with _lock:
        _failed_at.pop(url, None)
    return data.get("elements", []), None


def _ask_in_turn(urls, body, problems, deadline=None):
    """The first good answer, or None. Asks one server at a time."""
    for url in urls:
        timeout = REQUEST_TIMEOUT_S
        if deadline is not None:
            timeout = min(timeout, deadline - time.monotonic())
            if timeout <= 0:
                problems.append("time limit reached")
                return None
        elements, problem = _ask(url, body, timeout)
        if problem is None:
            return elements
        problems.append(problem)
    return None


def _ask_overlapping(urls, body, problems, deadline=None):
    """The first good answer, or None. The next server is asked as soon as one
    fails, or after NEXT_SERVER_AFTER_S, while the slow one may still answer."""
    answers = queue.Queue()

    def work(url):
        try:
            answers.put(_ask(url, body))
        except Exception as exc:  # a bug must not leave the search waiting forever
            answers.put((None, f"{urlsplit(url).hostname}: {_describe(exc)}"))

    waiting = list(urls)
    running = 0
    while waiting or running:
        if waiting:
            threading.Thread(target=work, args=(waiting.pop(0),), daemon=True).start()
            running += 1
        timeout = NEXT_SERVER_AFTER_S if waiting else None
        if deadline is not None:
            left = max(0, deadline - time.monotonic())
            timeout = left if timeout is None else min(timeout, left)
        try:
            elements, problem = answers.get(timeout=timeout)
        except queue.Empty:
            if deadline is not None and time.monotonic() >= deadline:
                problems.append("time limit reached")
                return None
            continue
        running -= 1
        if problem is None:
            return elements
        problems.append(problem)
    return None


def fetch_elements(lat, lon, radius_m=RADIUS_M, time_limit_s=None):
    """The OpenStreetMap elements around a point, from the first server that answers.

    Servers that failed in the last SKIP_FAILED_S are asked only when all the
    others fail too. With a time limit they are not asked at all, because the
    caller has something else to show.
    """
    body = urlencode({"data": build_query(lat, lon, radius_m)}).encode()
    now = time.monotonic()
    with _lock:
        failed = [
            url for url in OVERPASS_URLS
            if url in _failed_at and now - _failed_at[url] < SKIP_FAILED_S
        ]
    healthy = [url for url in OVERPASS_URLS if url not in failed]
    ask = _ask_overlapping if _threads_work() else _ask_in_turn
    problems = []
    deadline = None
    if time_limit_s is not None:
        deadline = now + time_limit_s
        if not healthy:
            problems.append("every server failed recently")
        failed = []
    for urls in (healthy, failed):
        elements = ask(urls, body, problems, deadline)
        if elements is not None:
            return elements
    raise OsmError("; ".join(problems))


def nearby_elements(lat, lon, radius_m=RADIUS_M, time_limit_s=None):
    """Like fetch_elements, but reuses an earlier answer for (almost) the same place.

    The elements may lie up to CACHE_DISTANCE_M outside the radius: the query asks
    for a slightly larger circle, so that it still covers a search nearby.
    """
    now = time.monotonic()
    with _lock:
        _cache[:] = [entry for entry in _cache if now - entry[0] < CACHE_MAX_AGE_S]
        for _, cached_lat, cached_lon, cached_radius, packed in reversed(_cache):
            if (
                cached_radius == radius_m
                and distance_m(lat, lon, cached_lat, cached_lon) <= CACHE_DISTANCE_M
            ):
                return json.loads(zlib.decompress(packed))
    elements = fetch_elements(
        lat, lon, radius_m + CACHE_DISTANCE_M, time_limit_s=time_limit_s
    )
    if elements:  # an empty answer may be a server problem, so ask again next time
        # Compressed, because a city centre has thousands of places.
        packed = zlib.compress(json.dumps(elements).encode())
        with _lock:
            _cache.append((now, lat, lon, radius_m, packed))
            del _cache[:-CACHE_MAX_ENTRIES]
    return elements


def _address(tags):
    if tags.get("addr:full"):
        return tags["addr:full"]
    # Taiwanese order: city + district + street + number.
    parts = [
        tags.get("addr:city", ""),
        tags.get("addr:district", ""),
        tags.get("addr:street", ""),
        tags.get("addr:housenumber", ""),
    ]
    return "".join(part for part in parts if part)


def _coordinates(element):
    if "lat" in element and "lon" in element:
        return element["lat"], element["lon"]
    center = element.get("center")  # ways and relations
    if center:
        return center["lat"], center["lon"]
    return None


def search_nearby(
    lat, lon, radius_m=RADIUS_M, open_now_only=False, now=None, time_limit_s=None
):
    """Restaurants within radius_m metres of (lat, lon), nearest first.

    `now` is local time (defaults to Taiwan time). With open_now_only, only
    places that are known to be open are kept. Raises OsmError when no server
    answers (within time_limit_s, if given).
    """
    elements = nearby_elements(lat, lon, radius_m, time_limit_s)
    return _to_results(elements, lat, lon, radius_m, open_now_only, now)


def search_saved(lat, lon, radius_m=RADIUS_M, open_now_only=False, now=None):
    """Like search_nearby, but from the saved places: (results, date they were saved).

    None if they do not cover the whole circle.
    """
    saved = places.find(lat, lon, radius_m)
    if saved is None:
        return None
    elements, saved_on = saved
    return _to_results(elements, lat, lon, radius_m, open_now_only, now), saved_on


def _to_results(elements, lat, lon, radius_m, open_now_only, now):
    now = now or datetime.now(TAIWAN_TZ)
    results = []
    for element in elements:
        tags = element.get("tags", {})
        name = tags.get("name") or tags.get("name:zh") or tags.get("name:en")
        coordinates = _coordinates(element)
        if not name or coordinates is None:
            continue
        metres = distance_m(lat, lon, *coordinates)
        if metres > radius_m:
            continue
        open_now = is_open_now(tags.get("opening_hours"), now)
        if open_now_only and open_now is not True:
            continue
        results.append(
            {
                "osm_id": f"{element.get('type', 'node')}/{element.get('id', '')}",
                "name": name,
                "address": _address(tags),
                "category": t(AMENITIES.get(tags.get("amenity"), "")),
                "distance_m": round(metres),
                "distance_text": format_distance(metres),
                "latitude": coordinates[0],
                "longitude": coordinates[1],
                "open_now": open_now,
            }
        )
    results.sort(key=lambda result: result["distance_m"])
    return results
