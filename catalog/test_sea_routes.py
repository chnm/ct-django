from django.test import SimpleTestCase

from catalog.sea_routes import sea_path

MADRAS, LONDON = (13.08, 80.27), (51.5, -0.12)


class SeaPathTest(SimpleTestCase):
    def test_short_leg_stays_straight(self):
        self.assertIsNone(
            sea_path((48.86, 2.35), (45.46, 9.19), 1800)
        )  # Paris to Milan

    def test_before_suez_rounds_the_cape(self):
        path = sea_path(MADRAS, LONDON, 1790)
        self.assertEqual((path[0], path[-1]), (list(MADRAS), list(LONDON)))
        self.assertLess(min(lat for lat, _ in path), -30)

    def test_after_suez_takes_the_canal(self):
        self.assertGreater(min(lat for lat, _ in sea_path(MADRAS, LONDON, 1880)), 0)

    def test_pacific_crossing_does_not_wrap(self):
        path = sea_path((14.6, 120.98), (16.85, -99.9), 1700)  # Manila to Acapulco
        self.assertTrue(all(abs(a[1] - b[1]) < 180 for a, b in zip(path, path[1:])))


NANTES, MARTINIQUE, BAHIA = (47.22, -1.55), (14.6, -61.0), (-12.97, -38.5)


def crossing(path, lng=-35):
    """Latitude where a path crosses a meridian."""
    for (lat1, lng1), (lat2, lng2) in zip(path, path[1:]):
        if (lng1 - lng) * (lng2 - lng) <= 0 and lng1 != lng2:
            return lat1 + (lat2 - lat1) * (lng - lng1) / (lng2 - lng1)


class SailingRouteTest(SimpleTestCase):
    def test_outbound_under_sail_runs_south_on_the_trades(self):
        self.assertLess(crossing(sea_path(NANTES, MARTINIQUE, 1780)), 28)

    def test_homebound_under_sail_runs_north_on_the_westerlies(self):
        self.assertGreater(crossing(sea_path(MARTINIQUE, NANTES, 1780)), 30)

    def test_brazil_homebound_swings_out_by_the_azores(self):
        # the volta do mar: well out into the Atlantic, not up the African coast
        path = [(lng, lat) for lat, lng in sea_path(BAHIA, NANTES, 1780)]
        self.assertLess(crossing(path, 25), -28)  # longitude where it crosses 25°N

    def test_steam_era_takes_the_direct_lane(self):
        self.assertGreater(crossing(sea_path(NANTES, MARTINIQUE, 1880)), 35)

    def test_ends_unchanged(self):
        path = sea_path(NANTES, MARTINIQUE, 1780)
        self.assertEqual((path[0], path[-1]), (list(NANTES), list(MARTINIQUE)))
