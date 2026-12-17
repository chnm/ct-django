"""Natural Earth boundaries for area places (issue 75).

These are modern boundaries standing in for period ones; each note says how far the stand-in is from
the place the sources mean. Places with no fair modern stand-in (Madras Presidency, Flanders, the
macro-regions...) are left out and stay drawn at their label point.
"""

import json
from pathlib import Path

from catalog.models import PlaceGeometry

PATH = Path(__file__).parent / "data" / "place_boundaries.geojson"
STATUS = "checked: Natural Earth modern boundary standing in for the period one"
LAYERS = {
    "su": ("ne_50m_admin_0_map_subunits.geojson", "SU_A3", "Natural Earth 1:50m map subunits"),
    "a1": ("ne_10m_admin_1_states_provinces.geojson", "adm1_code", "Natural Earth 1:10m states and provinces"),
}  # fmt: skip

# place_id: (name, layer, Natural Earth ids, note)
MATCHES = {
    "PL-040": ("France", "su", ["FXX", "FXC"], "Metropolitan France with Corsica."),
    "PL-090": ("United States", "su", ["USB"], "The contiguous states; not Alaska or Hawaii."),
    "PL-054": ("Netherlands", "su", ["NLD"], "European Netherlands."),
    "PL-056": ("Denmark", "su", ["DNK", "DNB"], "Denmark with Bornholm; not Greenland or the Faroes."),
    "PL-061": ("Switzerland", "su", ["CHE"], ""),
    "PL-099": ("Brazil", "su", ["BRA"], ""),
    "PL-106": ("Senegal", "su", ["SEN"], ""),
    "PL-039": ("England", "su", ["ENG"], ""),
    "PL-058": ("Spain", "su", ["ESX", "ESI"], "Mainland Spain and the Balearics."),
    "PL-096": ("Mexico", "su", ["MEX"], ""),
    "PL-107": ("Angola", "su", ["AGO"], ""),
    "PL-112": ("China", "su", ["CHI", "CHH"], "China with Hainan."),
    "PL-113": ("Indonesia", "su", ["IDN"], ""),
    "PL-128": ("Nigeria", "su", ["NGA"], ""),
    "PL-138": ("Egypt", "su", ["EGY"], ""),
    "PL-087": ("Saint-Domingue", "su", ["HTI"], "Modern Haiti, close to the French colony."),
    "PL-066": ("Danish Antilles", "su", ["VIR"], "The US Virgin Islands, the former Danish West Indies."),
    "PL-065": ("French Antilles", "su", ["GLP", "MTQ"], "Guadeloupe and Martinique."),
    "PL-024": ("Punjab", "a1", ["IND-3249", "PAK-1113"], "Modern Punjab in India and Pakistan; smaller than the historical region."),
    "PL-137": ("Gujarat", "a1", ["IND-3264"], "Modern state."),
    "PL-022": ("Karnataka", "a1", ["IND-2446"], "Modern state."),
    "PL-023": ("Andhra", "a1", ["IND-2441", "IND-20011"], "Modern Andhra Pradesh and Telangana."),
    "PL-038": ("Kent", "a1", ["GBR-3409"], "Modern administrative county."),
    "PL-049": ("Gironde", "a1", ["FRA-5295"], "Modern department."),
    "PL-050": ("Aquitaine", "a1", ["FRA-5295", "FRA-5313", "FRA-5319", "FRA-5286", "FRA-5336"],
               "The five departments of the 1982-2015 region, not the historical province."),
    "PL-095": ("Louisiana", "a1", ["USA-3535"], "The modern state, not the colony or the 1803 Purchase."),
    "PL-114": ("Sulawesi", "a1", ["IDN-1236", "IDN-556", "IDN-557", "IDN-1837", "IDN-513", "IDN-1237"],
               "The six modern provinces covering the island."),
    "PL-129": ("Pegu", "a1", ["MMR-3268"], "Modern Bago Region."),
    "PL-100": ("Demerara", "a1", ["GUY-678", "GUY-674"], "Rough: modern Demerara-Mahaica and Upper Demerara-Berbice."),
    "PL-101": ("Berbice", "a1", ["GUY-677", "GUY-671"], "Rough: modern East Berbice-Corentyne and Mahaica-Berbice."),
}  # fmt: skip


def _polygons(geometry):
    if geometry["type"] == "Polygon":
        return [geometry["coordinates"]]
    return geometry["coordinates"]


def _ring(ring):
    """Round to 0.01 degree (about 1 km), plenty at map scale, and drop the repeats that leaves."""
    out = []
    for x, y in ring:
        point = [round(x, 2), round(y, 2)]
        if not out or point != out[-1]:
            out.append(point)
    if out[0] != out[-1]:
        out.append(out[0])
    return out if len(out) >= 4 else None


def build(ne_dir):
    """Build the boundaries GeoJSON from the downloaded Natural Earth files in ne_dir."""
    features = {}
    for layer, (filename, key, _) in LAYERS.items():
        data = json.loads((Path(ne_dir) / filename).read_text())
        features[layer] = {f["properties"][key]: f for f in data["features"]}
    out = []
    for place_id, (name, layer, ids, note) in MATCHES.items():
        missing = [i for i in ids if i not in features[layer]]
        if missing:
            raise ValueError(
                f"{place_id} {name}: not in Natural Earth: {', '.join(missing)}"
            )
        polygons = []
        for i in ids:
            for polygon in _polygons(features[layer][i]["geometry"]):
                rings = [r for r in map(_ring, polygon) if r]
                if rings and len(rings[0]) >= 4:
                    polygons.append(rings)
        source = f"{LAYERS[layer][2]}: {', '.join(ids)}. {note}".strip()
        out.append({
            "type": "Feature",
            "properties": {"place_id": place_id, "name": name, "source": source},
            "geometry": {"type": "MultiPolygon", "coordinates": polygons},
        })  # fmt: skip
    return {"type": "FeatureCollection", "features": out}


def apply_boundaries(path=PATH):
    """Write the boundaries into place_geometry; return report lines."""
    lines, applied = [], 0
    for feature in json.loads(Path(path).read_text())["features"]:
        props, geometry = feature["properties"], feature["geometry"]
        points = [
            pt for polygon in geometry["coordinates"] for ring in polygon for pt in ring
        ]
        updated = PlaceGeometry.objects.filter(place_id=props["place_id"]).update(
            geometry_type="polygon", geojson=json.dumps(geometry), geometry_source=props["source"],
            status=STATUS, bbox_west=min(p[0] for p in points), bbox_east=max(p[0] for p in points),
            bbox_south=min(p[1] for p in points), bbox_north=max(p[1] for p in points),
        )  # fmt: skip
        applied += updated
        if not updated:
            lines.append(
                f"No place_geometry row for {props['place_id']} {props['name']}; boundary skipped."
            )
    lines.append(f"Boundaries applied to {applied} places.")
    return lines
