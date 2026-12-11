import json

from django.test import TestCase

from catalog.boundaries import STATUS
from catalog.models import (
    Collection,
    CollectionItem,
    ItemPlace,
    Movement,
    Place,
    PlaceGeometry,
)
from catalog.testing import add_place, add_term, make_item


def place(name, **fields):
    defaults = dict(place_type="city", coord_status="approximate", map_level="point",
                    latitude=13.08, longitude=80.27)  # fmt: skip
    defaults.update(fields)
    return Place.objects.create(name_preferred=name, **defaults)


def link(item, p, role="origin", activity="production"):
    return ItemPlace.objects.create(item=item, place=p, role=role, precision="place",
                                    certainty="certain", sequence=1, activity=activity)  # fmt: skip


class MapDataTest(TestCase):
    def get(self):
        response = self.client.get("/api/map/")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_public_dated_point_event(self):
        item = make_item(
            title="Ginghams", date_start=1790, date_end=1790, date_display="1790"
        )
        link(item, place("Madras", coord_status="uncertain"))
        add_term(item, "textile_type", "Ginghams")
        add_term(item, "textile_type", "Bandanas")
        data = self.get()
        [event] = data["events"]
        self.assertEqual(event["item"], item.pk)
        self.assertEqual(event["activity"], "production")
        self.assertEqual(event["date_display"], "1790")
        self.assertEqual(event["textile_types"], ["Bandanas", "Ginghams"])
        madras = data["places"][event["place"]]
        self.assertEqual(madras["name"], "Madras")
        self.assertEqual(madras["coord_status"], "uncertain")
        self.assertEqual([madras["lat"], madras["lng"]], [13.08, 80.27])

    def test_hidden_records_and_places_are_left_out(self):
        p = place("Madras")
        link(make_item(date_start=1790, is_public=False), p)
        link(make_item(date_start=1790, record_status="staged"), p)
        link(make_item(date_start=1790, is_context_record=True), p)
        link(make_item(), p)  # undated
        dated = make_item(date_start=1790)
        link(
            dated, place("Nowhere", map_level="unmapped", latitude=None, longitude=None)
        )
        link(dated, p, role="textile_place_named", activity=None)
        data = self.get()
        self.assertEqual(data["events"], [])
        self.assertEqual(data["places"], {})

    def test_area_drawn_at_its_label_point_not_its_box(self):
        india = place("India", place_type="country", map_level="area",
                      coord_status="not_applicable", latitude=None, longitude=None)  # fmt: skip
        PlaceGeometry.objects.create(place=india, geometry_type="polygon",
                                     label_latitude=22.0, label_longitude=79.0,
                                     bbox_west=68, bbox_south=6, bbox_east=97, bbox_north=36,
                                     status="draft: replace with real boundaries",
                                     geojson='{"type": "Polygon", "coordinates": []}')  # fmt: skip
        link(
            make_item(date_start=1800),
            india,
            role="destination",
            activity="consumption",
        )
        area = self.get()["places"][india.pk]
        self.assertEqual([area["lat"], area["lng"]], [22.0, 79.0])
        self.assertEqual(area["map_level"], "area")
        self.assertNotIn("bbox_west", area)
        self.assertNotIn("shape", area)  # the package's box is a draft

    def test_area_with_checked_boundary_sends_its_shape(self):
        kent = place("Kent", place_type="region", map_level="area",
                     coord_status="not_applicable", latitude=None, longitude=None)  # fmt: skip
        shape = {
            "type": "MultiPolygon",
            "coordinates": [[[[0, 51], [1, 51], [1, 52], [0, 51]]]],
        }
        PlaceGeometry.objects.create(place=kent, geometry_type="polygon", status=STATUS,
                                     label_latitude=51.2, label_longitude=0.7,
                                     geojson=json.dumps(shape), geometry_source="NE: GBR-3409.")  # fmt: skip
        link(
            make_item(date_start=1800), kent, role="destination", activity="consumption"
        )
        area = self.get()["places"][kent.pk]
        self.assertEqual(area["shape"], shape)
        self.assertEqual(area["shape_source"], "NE: GBR-3409.")
        self.assertEqual([area["lat"], area["lng"]], [51.2, 0.7])

    def test_route_legs(self):
        item = make_item(date_start=1790)
        madras, london = (
            place("Madras"),
            place("London", latitude=51.5, longitude=-0.12),
        )
        Movement.objects.create(item=item, leg=1, from_place=madras, to_place=london,
                                order_status="known", certainty="likely")  # fmt: skip
        data = self.get()
        [route] = data["routes"]
        self.assertEqual((route["from"], route["to"]), (madras.pk, london.pk))
        self.assertEqual(route["certainty"], "likely")
        self.assertEqual(route["path"][0], [13.08, 80.27])  # by sea, from Madras
        self.assertLess(
            min(lat for lat, _ in route["path"]), -30
        )  # round the Cape in 1790
        self.assertIn(london.pk, data["places"])

    def test_collection_items_become_one_marker(self):
        paris = place("Paris", latitude=48.86, longitude=2.35)
        expo = Collection.objects.create(name="1855 Paris Exposition", marker_place=paris,
                                         activity="production")  # fmt: skip
        madras = place("Madras")
        for title in ("Sample A", "Sample B"):
            item = make_item(title=title, date_start=1855)
            link(item, madras)
            CollectionItem.objects.create(collection=expo, item=item)
        CollectionItem.objects.create(
            collection=expo, item=make_item(date_start=1855, is_public=False)
        )
        data = self.get()
        self.assertEqual(data["events"], [])
        [marker] = data["collections"]
        self.assertEqual(marker["name"], "1855 Paris Exposition")
        self.assertEqual(marker["place"], paris.pk)
        self.assertEqual(
            sorted(i["title"] for i in marker["items"]), ["Sample A", "Sample B"]
        )


class BroadRegionTest(TestCase):
    def test_broad_region_place_and_route_end_at_its_gateway(self):
        india = Place.objects.create(place_id="PL-117", name_preferred="India (area)", place_type="macro_region",
                                     map_level="area", coord_status="not_applicable", latitude=21.0, longitude=82.75)  # fmt: skip
        london = place(
            "London", place_id="PL-901", latitude=51.5, longitude=-0.12
        )  # not a region's id
        item = make_item(date_start=1790)
        link(item, india, role="origin", activity="production")
        Movement.objects.create(
            item=item,
            leg=1,
            from_place=india,
            to_place=london,
            order_status="known",
            certainty="certain",
        )
        data = self.client.get("/api/map/").json()
        self.assertEqual(data["places"]["PL-117"]["region"], "india")
        self.assertNotIn("region", data["places"][london.pk])
        self.assertEqual(data["regions"]["india"]["label"], "India")
        self.assertIn("haze", data["regions"]["india"])
        [route] = data["routes"]
        self.assertEqual(
            route["path"][0], data["regions"]["india"]["gateway"]
        )  # leaves from the sea, not central India
        self.assertEqual(route["path"][-1], [51.5, -0.12])
        self.assertEqual((route["fade_start"], route["fade_end"]), (True, False))

    def test_ordinary_route_does_not_fade(self):
        item = make_item(date_start=1790)
        Movement.objects.create(
            item=item,
            leg=1,
            from_place=place("Madras"),
            to_place=place("Pulicat", latitude=13.42, longitude=80.32),
        )
        [route] = self.client.get("/api/map/").json()["routes"]
        self.assertEqual(
            (route["fade_start"], route["fade_end"], route["path"]),
            (False, False, None),
        )


class MapPageTest(TestCase):
    def test_map_page_and_record_link(self):
        response = self.client.get("/maps/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "/api/map/")
        item = make_item(date_start=1790, title="Ginghams")
        add_place(item, "origin", "Madras")
        html = self.client.get(f"/database/{item.pk}/").content.decode()
        self.assertIn(f"/maps/?item={item.pk}", html)
        self.assertNotIn("Map view arrives", html)
