import json
from types import SimpleNamespace

from django.db.models import Max, Min, Prefetch, Q
from django.db.models.functions import Coalesce
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django_filters.views import FilterView
from django_tables2 import SingleTableMixin

from catalog.filters import REGIONS, SOURCE_TYPES, ItemFilter
from catalog.models import (
    Collection,
    CollectionItem,
    Item,
    ItemPlace,
    ItemTerm,
    ItemText,
    Media,
    Movement,
    Relationship,
)
from catalog.regions import broad_regions, region_of_place
from catalog.sea_routes import sea_path
from catalog.tables import ItemTable
from catalog.templatetags.database_tags import phase_codes, terms
from catalog.timeline import PHASE_BY_LABEL, PHASES, build_timeline, is_approximate

PREFETCH = [
    Prefetch("itemterm_set", queryset=ItemTerm.objects.select_related("term")),
    Prefetch(
        "itemplace_set",
        queryset=ItemPlace.objects.select_related("place").order_by("sequence"),
    ),
    Prefetch("media_set", queryset=Media.objects.filter(media_type="image")),
]


def public_items():
    return Item.objects.public().prefetch_related(*PREFETCH)


def timeline_rows(items):
    """One row per record per circulation phase (records with no phase get one unassigned row)."""
    stages = {}
    for item_id, label in ItemTerm.objects.filter(
        role="circulation_stage", item__in=items
    ).values_list("item_id", "term__label"):
        stages.setdefault(item_id, []).append(PHASE_BY_LABEL.get(label))
    fields = ["item_id", "date_start", "date_end", "date_precision", "date_certainty",
              "date_display"]  # fmt: skip
    rows = []
    for values in items.values_list(*fields):
        item = SimpleNamespace(**dict(zip(fields, values)))
        for code in stages.get(item.item_id, [None]):
            rows.append(
                SimpleNamespace(
                    id=item.item_id,
                    start=item.date_start,
                    end=item.date_end,
                    approximate=is_approximate(item),
                    date_display=item.date_display,
                    circulation=code,
                )
            )
    return rows


class DatabaseView(SingleTableMixin, FilterView):
    paginate_by = 25
    table_class = ItemTable
    filterset_class = ItemFilter

    def get_queryset(self):
        return public_items().order_by(
            Coalesce("date_start", 9999), "item_id"
        )  # undated last

    def get_template_names(self):
        if self.request.htmx:
            return ["database/single_table.html"]
        return ["database/textiles.html"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        bounds = Item.objects.public().aggregate(
            lo=Min("date_start"), hi=Max(Coalesce("date_end", "date_start"))
        )
        # Round out to centuries for a cleaner slider.
        min_year = ((bounds["lo"] or 1500) // 100) * 100
        max_year = ((bounds["hi"] or 2000) // 100 + 1) * 100
        try:
            current_min, current_max = map(
                int, self.request.GET.get("year_range", "").split("-")
            )
            selected = (current_min, current_max)
        except ValueError:
            current_min, current_max = min_year, max_year
            selected = None
        # The chart shows every year the other filters allow, so the brush has context.
        others = self.request.GET.copy()
        others.pop("year_range", None)
        chart_items = ItemFilter(others, queryset=self.get_queryset()).qs
        context.update(
            circulation_types=[(code, p.label) for code, p in PHASES.items()],
            regions=REGIONS,
            source_types=SOURCE_TYPES,
            textile_selects=[
                (self.filterset.form["textile_type"], "All cloths"),
                (self.filterset.form["textile_form"], "All forms"),
            ],
            region_selects=[
                (
                    "from_region",
                    "From region",
                    "Any origin",
                    self.request.GET.get("from_region"),
                ),
                (
                    "to_region",
                    "To region",
                    "Any destination",
                    self.request.GET.get("to_region"),
                ),
            ],
            min_year=min_year,
            max_year=max_year,
            current_min_year=current_min,
            current_max_year=current_max,
            timeline=build_timeline(timeline_rows(chart_items), selected=selected),
        )
        return context


def _public_item_or_redirect(item_id):
    """Old URLs used TextileRecord's numeric id; send them to the record that replaced it."""
    if item_id.isdigit():
        old = Item.objects.filter(
            legacy_system="TextileRecord", legacy_id=item_id
        ).first()
        if old is None:
            raise Http404
        return None, (old.merged_into_id or old.pk)
    return get_object_or_404(public_items(), pk=item_id), None


def record(request, item_id):
    item, moved_to = _public_item_or_redirect(item_id)
    if moved_to:
        return redirect("textile_single", item_id=moved_to, permanent=True)

    public = Item.objects.public()
    related = Relationship.objects.filter(status="confirmed").filter(
        Q(from_item=item) | Q(to_item=item)
    )
    related_ids = {
        r.to_item_id if r.from_item_id == item.pk else r.from_item_id for r in related
    }
    linked = list(public_items().filter(pk__in=related_ids).order_by("item_id")[:4])
    linked_reason = "related records" if linked else ""
    keyword = (terms(item, "keyword") or [None])[0]
    if keyword and len(linked) < 4:
        extra = list(
            public_items()
            .filter(itemterm__role="keyword", itemterm__term=keyword)
            .exclude(pk=item.pk)
            .exclude(pk__in=[r.pk for r in linked])
            .order_by("item_id")
            .distinct()[: 4 - len(linked)]
        )
        if extra and not linked:
            linked_reason = f"shares keyword “{keyword.label}”"
        linked += extra

    if item.date_start is None:
        date_certainty = "undated"
    elif is_approximate(item):
        date_certainty = "approximate"
    else:
        date_certainty = "exact year"

    placeable = item.date_start is not None and any(
        code in PHASES for code in phase_codes(item)
    )
    subjects = [
        link.agent
        for link in item.itemagent_set.filter(role="subject").select_related("agent")
    ]
    subjects += terms(item, "subject")

    return render(
        request,
        "database/textile_records_single.html",
        {
            "item": item,
            "timeline": build_timeline(
                timeline_rows(public),
                highlight_id=item.pk if placeable else None,
                compact=True,
            ),
            "timeline_label": (
                "This record highlighted"
                if placeable
                else "This record is not placed on the timeline"
            ),
            "transcriptions": ItemText.objects.filter(
                item=item, text_role="transcription", status="present"
            ),
            "subjects": subjects,
            "linked": linked,
            "linked_reason": linked_reason,
            "date_certainty": date_certainty,
        },
    )


def quick_view(request, item_id):
    item = get_object_or_404(public_items(), pk=item_id)
    return render(request, "database/_quick_view.html", {"item": item})


def _map_place(p, places):
    """Add a place to the map's place table; return its id, or None when it has no position."""
    if p is None or p.map_level == "unmapped":
        return None
    if p.pk not in places:
        g = getattr(p, "placegeometry", None)
        lat, lng = (
            (p.latitude, p.longitude)
            if p.latitude is not None
            else ((g.label_latitude, g.label_longitude) if g else (None, None))
        )
        if lat is None or lng is None:
            return None
        places[p.pk] = {
            "name": p.name_preferred, "lat": lat, "lng": lng, "place_type": p.place_type,
            "country_modern": p.country_modern, "coord_status": p.coord_status,
            "map_level": p.map_level,
        }  # fmt: skip
        if region := region_of_place().get(
            p.pk
        ):  # drawn as the region's label and haze, not a point
            places[p.pk]["region"] = region
        # Draft rows only hold rough bounding boxes, so those areas stay a label point.
        if (
            g
            and g.geojson
            and g.geometry_type == "polygon"
            and not (g.status or "").startswith("draft")
        ):
            places[p.pk]["shape"] = json.loads(g.geojson)
            places[p.pk]["shape_source"] = g.geometry_source
    return p.pk


def map_data(request):
    """Places, place events, route legs and collection markers for published, dated records."""
    items = Item.objects.public().filter(
        is_context_record=False, date_start__isnull=False
    )
    in_collection = set(
        CollectionItem.objects.filter(item__in=items).values_list("item_id", flat=True)
    )
    shown = items.exclude(pk__in=in_collection)
    places = {}
    textiles = {}
    for item_id, label in (
        ItemTerm.objects.filter(item__in=items, role="textile_type")
        .order_by("term__label")
        .values_list("item_id", "term__label")
    ):
        textiles.setdefault(item_id, []).append(label)

    def when(i):
        return {"item": i.pk, "title": i.title, "date_start": i.date_start,
                "date_end": i.date_end, "date_display": i.date_display,
                "textile_types": textiles.get(i.pk, [])}  # fmt: skip

    events = []
    links = (
        ItemPlace.objects.filter(item__in=shown)
        .exclude(role="textile_place_named")
        .select_related("item", "place__placegeometry")
    )
    for link in links:
        if (place_id := _map_place(link.place, places)) is not None:
            events.append({**when(link.item), "place": place_id, "activity": link.activity,
                           "role": link.role, "certainty": link.certainty})  # fmt: skip

    routes = []
    legs = Movement.objects.filter(item__in=shown).select_related(
        "item", "from_place__placegeometry", "to_place__placegeometry"
    )
    for m in legs.order_by("item_id", "leg"):
        start, end = _map_place(m.from_place, places), _map_place(m.to_place, places)
        if start is not None and end is not None:
            # A broad region's end is its sea gateway: the route fades there rather than reaching a made-up point.
            fades = [places[i].get("region") for i in (start, end)]
            ends = [tuple(broad_regions()[r]["gateway"]) if r else (places[i]["lat"], places[i]["lng"])
                    for i, r in zip((start, end), fades)]  # fmt: skip
            path = sea_path(*ends, m.item.date_start)
            if path is None and any(fades):
                path = [list(e) for e in ends]
            routes.append({**when(m.item), "from": start, "to": end, "leg": m.leg,
                           "order_status": m.order_status, "certainty": m.certainty, "path": path,
                           "fade_start": bool(fades[0]), "fade_end": bool(fades[1])})  # fmt: skip

    collections = []
    for c in (
        Collection.objects.filter(collectionitem__item__in=items)
        .distinct()
        .select_related("marker_place__placegeometry")
    ):
        if (place_id := _map_place(c.marker_place, places)) is not None:
            members = items.filter(collectionitem__collection=c).order_by("item_id")
            collections.append({"name": c.name, "place": place_id, "activity": c.activity,
                                "items": [when(i) for i in members]})  # fmt: skip

    used = {p["region"] for p in places.values() if "region" in p}
    regions = {k: r for k, r in broad_regions().items() if k in used}
    return JsonResponse({"places": places, "events": events, "routes": routes,
                         "collections": collections, "regions": regions})  # fmt: skip


def map_page(request):
    activity_chips = [
        ("production", "Production", "bg-tag-green text-madras-green"),
        ("circulation", "Circulation", "bg-tag-gold text-madras-gold"),
        ("consumption", "Consumption", "bg-tag-red text-madras-red"),
        ("other", "Depicted or discussed", "bg-paper-2 text-sub"),
        ("routes", "Routes", "bg-tag-gold text-madras-gold"),
    ]
    return render(request, "database/map.html", {"activity_chips": activity_chips})
