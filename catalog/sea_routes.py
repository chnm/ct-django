"""Sea paths for the map's route legs, so long voyages follow sea lanes instead of crossing land (issue 75).

shortcut: searoute's network is modern shipping lanes standing in for period ones; only the canals
and the Atlantic wind routes under sail are dated. Upgrade if voyage tracks (CLIWOC, the EIC
logbooks) are ever matched to records.
"""

import math
from functools import lru_cache

import searoute

MIN_KM = (
    2000  # shorter legs (within Europe or the Caribbean) stay straight: often overland
)
SUEZ_OPEN, PANAMA_OPEN = 1870, 1915  # first full years each canal was open

# Under sail, Atlantic crossings followed the winds rather than the shortest line: out from Europe
# south past the Canaries to pick up the trade winds; home north on the westerlies by the Azores
# (from the Caribbean, up past Bermuda first). Steam made the direct lane usual from about 1850.
SAIL_UNTIL = 1850
CANARIES, AZORES, BERMUDA = (
    (27.5, -18.5),
    (37.0, -27.5),
    (31.5, -64.0),
)  # open sea near each


def _europe(p):
    return p[0] > 35 and -12 < p[1] < 30


def _south_atlantic_americas(p):
    """The Caribbean, Gulf and South America: reached by the trade-wind route."""
    return p[1] < -34 and -45 < p[0] < 30


def _waypoints(start, end, year):
    if year >= SAIL_UNTIL:
        return []
    if _europe(start) and _south_atlantic_americas(end):
        return [CANARIES]
    if _south_atlantic_americas(start) and _europe(end):
        caribbean = start[0] > 8 and start[1] < -58
        return [BERMUDA, AZORES] if caribbean else [AZORES]
    return []


def _km(a, b):
    """Great-circle distance between two (lat, lng) points."""
    lat1, lng1, lat2, lng2 = map(math.radians, [*a, *b])
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    )
    return 12742 * math.asin(math.sqrt(h))


@lru_cache(maxsize=None)
def _path(start, end, suez, panama):
    closed = ["northwest"] + ([] if suez else ["suez"]) + ([] if panama else ["panama"])
    route = searoute.searoute(
        [start[1], start[0]],
        [end[1], end[0]],
        append_orig_dest=True,
        restrictions=closed,
    )
    # searoute keeps longitudes continuous across the Pacific (up to 260), which Leaflet draws correctly.
    return tuple(
        (round(lat, 2), round(lng, 2)) for lng, lat in route["geometry"]["coordinates"]
    )


def sea_path(start, end, year):
    """[[lat, lng], ...] from start to end by sea, with the canals open in that year; None for a short leg."""
    if _km(start, end) < MIN_KM:
        return None
    stops = [tuple(start), *_waypoints(start, end, year), tuple(end)]
    path = []
    for a, b in zip(stops, stops[1:]):
        piece = _path(a, b, year >= SUEZ_OPEN, year >= PANAMA_OPEN)
        path.extend(
            piece if not path else piece[1:]
        )  # each piece starts where the last ended
    return [list(p) for p in path]
