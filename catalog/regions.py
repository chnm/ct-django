"""Broad regions on the map (issue 75): places like "India (area)" or "Americas (unspecified)".

A broad region means "somewhere in here", so the map shows it as an atlas-style label with a soft haze
over its extent, not as a point. Routes to or from it end at a sea gateway and fade, instead of running
to a made-up spot. The extents are merged Natural Earth countries (modern, and blurred on the map, so
they stand in loosely for the period's sense of each region). Gateways are points at sea, chosen by hand.
"""

import json
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).parent / "data" / "broad_regions.json"
UNITS = "ne_50m_admin_0_map_subunits.geojson"

# key: label, the place_ids recorded as it, where its label goes, its sea gateway (lat, lng), and which
# Natural Earth map subunits make up its extent. hull: draw one shape around the members (island groups,
# where the sea between the islands is the region too).
REGIONS = {
    "americas": dict(label="The Americas", places=["PL-103", "PL-122"], at=(-24, -62), gateway=(13.5, -50.0),
                     subregions=["Northern America", "Central America", "South America", "Caribbean"], exclude=["GRL"]),
    "westindies": dict(label="The West Indies", places=["PL-063", "PL-064", "PL-121"], at=(21.5, -71), gateway=(15.5, -57.5),
                       subregions=["Caribbean"], hull=True),
    "india": dict(label="India", places=["PL-117"], at=(23, 78), gateway=(5.5, 79.5),
                  countries=["IND", "PAK", "BGD", "LKA"]),
    "britain": dict(label="Britain", places=["PL-118"], at=(56, -4.5), gateway=(49.3, -6.5),
                    units=["ENG", "SCT", "WLS"]),
    "europe": dict(label="Europe", places=["PL-119", "PL-120"], at=(47, 25), gateway=(46.0, -6.5),
                   subregions=["Western Europe", "Southern Europe", "Northern Europe", "Eastern Europe"],
                   exclude=["ENG", "SCT", "WLS", "NIR", "RUS", "ISL", "SJM"]),
    "africa": dict(label="Africa", places=["PL-123"], at=(6, 21), gateway=(6.0, -14.5), continents=["Africa"]),
}  # fmt: skip


def _member(spec, props):
    if props["SU_A3"] in spec.get("exclude", []):
        return False
    return (props["SU_A3"] in spec.get("units", []) or props["ADM0_A3"] in spec.get("countries", [])
            or props["SUBREGION"] in spec.get("subregions", []) or props["CONTINENT"] in spec.get("continents", []))  # fmt: skip


def _outer_rings(geometry, step=0.5):
    """Outer rings only, snapped to half a degree: the haze is blurred, so detail is wasted bytes."""
    polygons = (
        [geometry["coordinates"]]
        if geometry["type"] == "Polygon"
        else geometry["coordinates"]
    )
    rings = []
    for polygon in polygons:
        ring = []
        for lng, lat in polygon[0]:
            point = [round(lat / step) * step, round(lng / step) * step]
            if not ring or point != ring[-1]:
                ring.append(point)
        if len(ring) >= 4:
            rings.append(ring)
    return rings


def _hull(points):
    """Convex hull (monotone chain) of [lat, lng] points."""
    points = sorted(set(map(tuple, points)))

    def turn(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in points:
        while len(lower) >= 2 and turn(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(points):
        while len(upper) >= 2 and turn(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return [list(p) for p in lower[:-1] + upper[:-1]]


def build(ne_dir):
    """The regions with their hazes (lists of [lat, lng] rings), from the Natural Earth subunits in ne_dir."""
    units = json.loads((Path(ne_dir) / UNITS).read_text())["features"]
    out = {}
    for key, spec in REGIONS.items():
        rings = [
            r
            for f in units
            if _member(spec, f["properties"])
            for r in _outer_rings(f["geometry"])
        ]
        if not rings:
            raise ValueError(f"{key}: no Natural Earth units matched")
        if spec.get("hull"):
            rings = [_hull([p for r in rings for p in r])]
        out[key] = {"label": spec["label"], "places": spec["places"], "at": list(spec["at"]),
                    "gateway": list(spec["gateway"]), "haze": rings}  # fmt: skip
    return out


@lru_cache(maxsize=1)
def broad_regions():
    """The committed regions file, keyed by region."""
    return json.loads(PATH.read_text())


def region_of_place():
    return {pid: key for key, r in broad_regions().items() for pid in r["places"]}
