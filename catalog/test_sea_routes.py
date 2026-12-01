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
