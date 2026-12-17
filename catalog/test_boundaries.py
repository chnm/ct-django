import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.test import TestCase

from catalog import boundaries
from catalog.boundaries import MATCHES, PATH, STATUS, apply_boundaries, build
from catalog.models import Place, PlaceGeometry


def square(x, y, size=1.0):
    return [[[x, y], [x + size, y], [x + size, y + size], [x, y + size], [x, y]]]


def write_layers(tmp, su=(), a1=()):
    for filename, key, feats in [
        ("ne_50m_admin_0_map_subunits.geojson", "SU_A3", su),
        ("ne_10m_admin_1_states_provinces.geojson", "adm1_code", a1),
    ]:
        features = [
            {"type": "Feature", "properties": {key: k}, "geometry": g} for k, g in feats
        ]
        (tmp / filename).write_text(
            json.dumps({"type": "FeatureCollection", "features": features})
        )


class TmpDirTestCase(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)


class BuildTest(TmpDirTestCase):
    def test_merges_units_and_rounds(self):
        write_layers(self.tmp, a1=[
            ("A-1", {"type": "Polygon", "coordinates": square(10.123456, 20.0)}),
            ("A-2", {"type": "MultiPolygon", "coordinates": [square(12, 20), square(14, 20, 0.001)]}),
        ])  # fmt: skip
        with mock.patch.dict(
            boundaries.MATCHES,
            {"PL-9": ("Both", "a1", ["A-1", "A-2"], "Rough.")},
            clear=True,
        ):
            [feature] = build(self.tmp)["features"]
        self.assertEqual(feature["properties"]["place_id"], "PL-9")
        self.assertIn("A-1, A-2. Rough.", feature["properties"]["source"])
        polygons = feature["geometry"]["coordinates"]
        self.assertEqual(len(polygons), 2)  # the 0.001-degree square rounds away
        self.assertEqual(polygons[0][0][0], [10.12, 20.0])

    def test_unknown_id_is_an_error(self):
        write_layers(self.tmp)
        with mock.patch.dict(
            boundaries.MATCHES, {"PL-9": ("X", "su", ["NOPE"], "")}, clear=True
        ):
            with self.assertRaisesMessage(ValueError, "NOPE"):
                build(self.tmp)


class ApplyTest(TmpDirTestCase):
    def test_writes_shape_and_reports_missing_rows(self):
        india = Place.objects.create(place_id="PL-1", name_preferred="Gujarat", place_type="region",
                                     coord_status="not_applicable", map_level="area")  # fmt: skip
        PlaceGeometry.objects.create(place=india, geometry_type="bounding_box", status="draft",
                                     label_latitude=22, label_longitude=71)  # fmt: skip
        geometry = {"type": "MultiPolygon", "coordinates": [square(68, 20, 6)]}
        path = self.tmp / "boundaries.geojson"
        path.write_text(json.dumps({"features": [
            {"properties": {"place_id": "PL-1", "name": "Gujarat", "source": "NE: IND-3264."}, "geometry": geometry},
            {"properties": {"place_id": "PL-2", "name": "Kent", "source": "NE"}, "geometry": geometry},
        ]}))  # fmt: skip
        report = apply_boundaries(path)
        g = PlaceGeometry.objects.get(pk="PL-1")
        self.assertEqual(
            (g.geometry_type, g.status, g.geometry_source),
            ("polygon", STATUS, "NE: IND-3264."),
        )
        self.assertEqual(json.loads(g.geojson), geometry)
        self.assertEqual(
            (g.bbox_west, g.bbox_south, g.bbox_east, g.bbox_north), (68, 20, 74, 26)
        )
        self.assertEqual(g.label_latitude, 22)  # label point kept
        self.assertIn("No place_geometry row for PL-2 Kent", report[0])
        self.assertEqual(report[-1], "Boundaries applied to 1 places.")

    def test_committed_file_matches_the_table(self):
        features = json.loads(PATH.read_text())["features"]
        self.assertEqual({f["properties"]["place_id"] for f in features}, set(MATCHES))
        self.assertTrue(all(f["geometry"]["coordinates"] for f in features))


class AdminButtonTest(TestCase):
    def test_superuser_applies_boundaries(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        self.client.force_login(
            get_user_model().objects.create_superuser("a", "a@example.invalid", "x")
        )
        html = self.client.post(reverse("admin:catalog_item_load_package"), {"apply_boundaries": "1"},
                                follow=True).content.decode()  # fmt: skip
        self.assertIn("Region boundaries applied.", html)
        self.assertIn(
            "Boundaries applied to 0 places.", html
        )  # no catalog loaded in tests
