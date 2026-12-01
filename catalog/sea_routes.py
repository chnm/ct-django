"""Sea paths for the map's route legs, so long voyages follow sea lanes instead of crossing land (issue 75).

shortcut: searoute's network is modern shipping lanes standing in for period ones (only the canals
are dated); upgrade if voyage tracks (CLIWOC, the EIC logbooks) are ever matched to records.
"""

import math
from functools import lru_cache

import searoute

MIN_KM = (
    2000  # shorter legs (within Europe or the Caribbean) stay straight: often overland
)
SUEZ_OPEN, PANAMA_OPEN = 1870, 1915  # first full years each canal was open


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
    return [
        list(p)
        for p in _path(tuple(start), tuple(end), year >= SUEZ_OPEN, year >= PANAMA_OPEN)
    ]
