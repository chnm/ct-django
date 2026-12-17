import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase

from catalog import regions


def unit(su, adm0, subregion, continent, x, y):
    ring = [[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1], [x, y]]
    return {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]},
            "properties": {"SU_A3": su, "ADM0_A3": adm0, "SUBREGION": subregion, "CONTINENT": continent}}  # fmt: skip


class BuildRegionsTest(SimpleTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        features = [unit("INX", "IND", "Southern Asia", "Asia", 78, 20), unit("JAM", "JAM", "Caribbean", "North America", -77, 18),
                    unit("BRB", "BRB", "Caribbean", "North America", -60, 13), unit("RUS", "RUS", "Eastern Europe", "Europe", 40, 55)]  # fmt: skip
        (self.tmp / regions.UNITS).write_text(json.dumps({"features": features}))

    def test_members_hull_and_exclusions(self):
        specs = {
            "india": dict(label="India", places=["PL-1"], at=(23, 78), gateway=(5, 79), countries=["IND"]),
            "wi": dict(label="West Indies", places=["PL-2"], at=(20, -70), gateway=(15, -57), subregions=["Caribbean"], hull=True),
            "eu": dict(label="Europe", places=["PL-3"], at=(47, 25), gateway=(46, -6), subregions=["Eastern Europe", "Caribbean"], exclude=["RUS", "JAM", "BRB"]),
        }  # fmt: skip
        with mock.patch.dict(
            regions.REGIONS, {k: specs[k] for k in ("india", "wi")}, clear=True
        ):
            built = regions.build(self.tmp)
        self.assertEqual(
            built["india"]["haze"][0][0], [20.0, 78.0]
        )  # matched by country though the unit is INX
        self.assertEqual(
            len(built["wi"]["haze"]), 1
        )  # two islands, one hull spanning the sea between
        lngs = [lng for _, lng in built["wi"]["haze"][0]]
        self.assertEqual((min(lngs), max(lngs)), (-77.0, -59.0))
        self.assertEqual(built["india"]["gateway"], [5, 79])
        with mock.patch.dict(regions.REGIONS, {"eu": specs["eu"]}, clear=True):
            with self.assertRaisesMessage(
                ValueError, "eu"
            ):  # everything matched was excluded
                regions.build(self.tmp)

    def test_committed_file_matches_the_table(self):
        built = regions.broad_regions()
        self.assertEqual(set(built), set(regions.REGIONS))
        for key, spec in regions.REGIONS.items():
            self.assertEqual(built[key]["places"], spec["places"])
            self.assertTrue(built[key]["haze"])
