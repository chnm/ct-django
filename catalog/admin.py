import io
import tempfile
import zipfile
from pathlib import Path

from django import forms
from django.contrib import admin, messages
from django.core.management import CommandError, call_command
from django.db import models, transaction
from django.shortcuts import redirect, render
from django.urls import path
from django.utils import timezone
from reversion.admin import VersionAdmin
from unfold.admin import ModelAdmin, StackedInline, TabularInline
from unfold.decorators import display
from unfold.widgets import (
    UnfoldAdminFileFieldWidget,
    UnfoldAdminSelectWidget,
    UnfoldAdminTextareaWidget,
    UnfoldAdminTextInputWidget,
    UnfoldAdminURLInputWidget,
)

from catalog import models as m
from catalog.boundaries import apply_boundaries
from catalog.legacy_images import link_legacy_images
from catalog.linking import DEFAULT_RIGHTS, LinkError, inspect_link
from config.admin_utils import admin_thumbnail, admin_thumbnail_placeholder

LINKED_SYSTEM = "Linked record"


class AddFromLinkForm(forms.Form):
    url = forms.URLField(
        label="Link",
        max_length=2000,
        assume_scheme="https",
        widget=UnfoldAdminURLInputWidget,
        help_text="A IIIF manifest is best. An image link, a IIIF image service (info.json) "
        "or the object's web page also work.",
    )
    item_type = forms.ChoiceField(
        label="Record type",
        choices=m.Item._meta.get_field("item_type").choices,
        initial="object",
        widget=UnfoldAdminSelectWidget,
        help_text="Object for a physical thing; visual work for a painting, print or "
        "photograph; document for a text.",
    )


class LoadPackageForm(forms.Form):
    package = forms.FileField(
        label="Database package (.zip)",
        widget=UnfoldAdminFileFieldWidget,
        help_text="A zip of the build package's CSV files (one per table, e.g. item.csv, "
        "place.csv). Zipping the whole build folder works too.",
    )


MAX_PACKAGE_BYTES = 100 * 1024 * 1024  # unzipped; the 2026-11 package is about 2 MB


def unpack_package(upload, dest):
    """Extract the CSVs from an uploaded zip into dest; return the folder holding item.csv."""
    try:
        archive = zipfile.ZipFile(upload)
    except zipfile.BadZipFile:
        raise CommandError("That file is not a zip.") from None
    csvs = [i for i in archive.infolist() if i.filename.lower().endswith(".csv")
            and not i.filename.startswith("__MACOSX/")]  # fmt: skip
    if sum(i.file_size for i in csvs) > MAX_PACKAGE_BYTES:
        raise CommandError("That zip is too large to be a database package.")
    folders = {
        Path(i.filename).parent for i in csvs if Path(i.filename).name == "item.csv"
    }
    if len(folders) != 1:
        raise CommandError(
            "The zip needs exactly one item.csv, with the other tables beside it."
        )
    (folder,) = folders
    for info in csvs:
        path = Path(info.filename)
        if (
            path.parent == folder
        ):  # only the package's own folder; names can't climb out of dest
            (dest / path.name).write_bytes(archive.read(info))
    return dest


# Every text column is a TextField; only these hold prose, the rest are short values.
LONG_TEXT = {
    "summary", "source_citation", "rights_statement", "date_note", "review_notes", "notes",
    "citation", "item_ids", "detail", "suggested_action", "comments_and_notes_to_take_action",
    "text_body", "textile_term_as_written", "change_note", "basis", "variant_labels",
    "scope_note", "price_text_original", "physical_description", "object_history",
    "marks_inscriptions", "payload_text", "geojson", "original_value", "becomes",
    "caption", "alt_text", "description",
}  # fmt: skip


class TextWidgets:
    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if isinstance(db_field, models.TextField) and not db_field.choices:
            # Unfold's widgets, not Django's plain ones, or the fields lose their styling.
            kwargs["widget"] = (
                UnfoldAdminTextareaWidget(attrs={"rows": 3})
                if db_field.name in LONG_TEXT
                else UnfoldAdminTextInputWidget
            )
        return super().formfield_for_dbfield(db_field, request, **kwargs)


class Tabular(TextWidgets, TabularInline):
    extra = 0
    tab = True


class Stacked(TextWidgets, StackedInline):
    extra = 0
    tab = True


class Admin(TextWidgets, VersionAdmin, ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        # Changing a text primary key in the admin would save a copy under the new ID.
        fields = super().get_readonly_fields(request, obj)
        return [*fields, self.model._meta.pk.name] if obj else fields


# --- Item ---------------------------------------------------------------


class DocumentDetailInline(Stacked):
    model = m.DocumentDetail


class ObjectDetailInline(Stacked):
    model = m.ObjectDetail


class VisualDetailInline(Stacked):
    model = m.VisualDetail


class ItemTextileInline(Stacked):
    model = m.ItemTextile


class ItemPlaceInline(Tabular):
    model = m.ItemPlace
    autocomplete_fields = ["place"]


class ItemAgentInline(Tabular):
    model = m.ItemAgent
    autocomplete_fields = ["agent"]


class ItemTermInline(Tabular):
    model = m.ItemTerm
    autocomplete_fields = ["term"]


class ItemTextInline(Stacked):
    model = m.ItemText


class MediaInline(Tabular):
    model = m.Media


class MovementInline(Tabular):
    model = m.Movement
    autocomplete_fields = ["from_place", "to_place"]


class TradeObservationInline(Stacked):
    model = m.TradeObservation


class RelationshipInline(Tabular):
    model = m.Relationship
    fk_name = "from_item"
    autocomplete_fields = ["to_item"]
    verbose_name_plural = "relationships (from this record)"


class CollectionItemInline(Tabular):
    model = m.CollectionItem


class DataIssueInline(Stacked):
    model = m.DataIssue
    fields = ["issue_type", "severity", "status", "field", "detail", "suggested_action",
              "comments_and_notes_to_take_action"]  # fmt: skip


class SourcePayloadInline(Stacked):
    model = m.SourcePayload
    readonly_fields = ["source_system", "fetched_at", "payload_text"]
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.action(description="Publish selected records (published and public)")
def publish(modeladmin, request, queryset):
    queryset.exclude(record_status="merged").update(
        record_status="published", is_public=True
    )


@admin.action(description="Mark selected records as reviewed")
def mark_reviewed(modeladmin, request, queryset):
    n = queryset.update(review_status="reviewed")
    messages.success(request, f"{n} records marked as reviewed.")


@admin.action(description="Make selected records private")
def make_private(modeladmin, request, queryset):
    queryset.update(is_public=False)


class RecordAdmin(Admin):
    """The record form shared by Records and the crawler queue."""

    ordering = ["item_id"]
    list_display = ["item_id", "title", "item_type", "record_status", "is_public",
                    "date_display", "review_status"]  # fmt: skip
    list_filter = ["item_type", "record_status", "is_public", "review_status",
                   "is_context_record", "evidence_level", "legacy_system"]  # fmt: skip
    search_fields = ["item_id", "title", "summary", "legacy_id", "source_identifier"]
    autocomplete_fields = ["merged_into", "source"]
    fieldsets = [
        (None, {"fields": ["item_id", "item_type", "record_status", "is_public", "title",
                           "title_status", "summary", "content_warning", "is_context_record"]}),
        ("Date", {"fields": ["date_display", "date_start", "date_end", "date_precision",
                             "date_basis", "date_certainty", "date_as_recorded", "date_note"]}),
        ("Source", {"fields": ["source", "evidence_level", "holding_institution",
                               "source_identifier", "source_citation", "source_url",
                               "rights_statement"]}),
        ("Review", {"fields": ["review_status", "review_notes", "created_by", "ingest_method",
                               "ingested_at", "updated_at"]}),
        ("Legacy and merges", {"classes": ["collapse"],
                               "fields": ["legacy_system", "legacy_id", "merged_into", "merged_ids"]}),
    ]  # fmt: skip
    inlines = [
        DocumentDetailInline, ObjectDetailInline, VisualDetailInline, ItemTextileInline,
        ItemTermInline, ItemPlaceInline, ItemAgentInline, MovementInline, ItemTextInline,
        MediaInline, RelationshipInline, TradeObservationInline, CollectionItemInline,
        DataIssueInline, SourcePayloadInline,
    ]  # fmt: skip


@admin.register(m.Item)
class ItemAdmin(RecordAdmin):
    change_list_template = "admin/catalog/item/change_list.html"  # Add from link button
    actions = [publish, mark_reviewed, make_private]

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        # Staged crawler items live in the Web Crawler queue until promoted. Only the list
        # leaves them out: autocomplete and links still reach them (e.g. proposed links).
        match = request.resolver_match
        if match and match.url_name == "catalog_item_changelist":
            qs = qs.exclude(record_status="staged")
        return qs

    def add_from_link(self, request):
        """Create a private draft record for an object held elsewhere, from a pasted link."""
        if not self.has_add_permission(request):
            return redirect("admin:catalog_item_changelist")
        form = AddFromLinkForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            url = form.cleaned_data["url"]
            existing = m.Item.objects.filter(
                legacy_system=LINKED_SYSTEM, legacy_id=url
            ).first()
            if existing:
                messages.warning(
                    request, f"{existing.pk} was already made from this link."
                )
                return redirect("admin:catalog_item_change", existing.pk)
            try:
                source = inspect_link(url)
            except LinkError as e:
                form.add_error("url", str(e))
            else:
                item = self._create_linked(
                    request, source, form.cleaned_data["item_type"]
                )
                for note in source.notes:
                    messages.info(request, note)
                messages.success(
                    request,
                    f"Created {item.pk} from the link. It is private: check the image and "
                    "rights, then fill in the metadata.",
                )
                return redirect("admin:catalog_item_change", item.pk)
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Add a record from a link",
            "form": form,
            "default_rights": DEFAULT_RIGHTS.format(holder="the holding institution"),
        }
        return render(request, "admin/catalog/item/add_from_link.html", context)

    def _create_linked(self, request, source, item_type):
        holder = source.holder or ""
        item = m.Item.objects.create(
            item_type=item_type, record_status="internal", is_public=False,
            is_context_record=False, title=source.title or None, title_status="draft",
            summary=source.summary or None, source_url=source.source_url or None,
            holding_institution=holder or None,
            rights_statement=source.rights or DEFAULT_RIGHTS.format(holder=holder or "the holding institution"),
            ingest_method="linked_record", created_by=request.user.get_username(),
            review_status="unreviewed", review_notes=f"Added from link ({source.kind}): {source.url}",
            legacy_system=LINKED_SYSTEM, legacy_id=source.url,
        )  # fmt: skip
        media = [("image", source.image_url, True), ("thumbnail", source.thumbnail_url, False),
                 ("iiif_manifest", source.manifest_url, False)]  # fmt: skip
        for media_type, url, primary in media:
            if url:
                m.Media.objects.create(item=item, media_type=media_type, external_url=url,
                                       is_primary=primary)  # fmt: skip
        if source.raw:
            m.SourcePayload.objects.create(item=item, source_system=LINKED_SYSTEM,
                                           payload_text=source.raw, fetched_at=timezone.now())  # fmt: skip
        return item

    def load_package(self, request):
        """Load the catalog from an uploaded build package, into an empty catalog only."""
        if not request.user.is_superuser:
            return redirect("admin:catalog_item_changelist")
        if request.method == "POST" and "link_images" in request.POST:
            with transaction.atomic():
                report = link_legacy_images()
            messages.success(request, "Images from the old records checked and linked.")
            form, output = LoadPackageForm(), "\n".join(report)
        elif request.method == "POST" and "apply_boundaries" in request.POST:
            with transaction.atomic():
                report = apply_boundaries()
            messages.success(request, "Region boundaries applied.")
            form, output = LoadPackageForm(), "\n".join(report)
        else:
            form = LoadPackageForm(request.POST or None, request.FILES or None)
            output = None
        if (
            request.method == "POST"
            and "link_images" not in request.POST
            and "apply_boundaries" not in request.POST
            and form.is_valid()
        ):
            out = io.StringIO()
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    folder = unpack_package(form.cleaned_data["package"], Path(tmp))
                    call_command("load_catalog", folder, stdout=out)
            except CommandError as e:
                form.add_error("package", str(e))
            else:
                messages.success(request, "Catalog loaded.")
            output = out.getvalue()
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Load the catalog from a database package",
            "form": form,
            "output": output,
            "catalog_has_rows": m.Item.objects.exists(),
        }
        return render(request, "admin/catalog/item/load_package.html", context)

    def get_urls(self):
        extra = [
            path("add-from-link/", self.admin_site.admin_view(self.add_from_link),
                 name="catalog_item_add_from_link"),
            path("load-package/", self.admin_site.admin_view(self.load_package),
                 name="catalog_item_load_package"),
        ]  # fmt: skip
        return extra + super().get_urls()


@admin.action(description="Promote selected reviewed items to Records (private)")
def promote_to_records(modeladmin, request, queryset):
    staged = queryset.filter(record_status="staged")
    unreviewed = staged.exclude(review_status="reviewed").count()
    n = staged.filter(review_status="reviewed").update(record_status="internal")
    if n:
        messages.success(
            request, f"{n} items promoted to Records. Publish them from Records."
        )
    if unreviewed:
        messages.warning(
            request, f"{unreviewed} items skipped: mark them reviewed first."
        )


@admin.register(m.CrawledItem)
class CrawledItemAdmin(RecordAdmin):
    """Web crawler queue: fetch, review, then promote into Records."""

    change_list_template = "admin/catalog/crawleditem/change_list.html"  # fetch buttons
    list_display = ["thumbnail", "item_id", "title", "holding_institution", "source_identifier",
                    "record_status", "review_status", "ingested_at"]  # fmt: skip
    list_filter = ["record_status", "review_status", "holding_institution"]
    actions = [mark_reviewed, promote_to_records]

    def get_queryset(self, request):
        return (
            super().get_queryset(request).filter(ingest_method__startswith="crawler_")
        )

    @display(description="Image")
    def thumbnail(self, obj):
        media = next(
            (x for x in obj.media_set.all() if x.media_type == "thumbnail"), None
        )
        return (
            admin_thumbnail(media.url)
            if media and media.url
            else admin_thumbnail_placeholder()
        )

    def changelist_view(self, request, extra_context=None):
        from crawler.admin import status_badge
        from crawler.models import CrawlSource

        sources = [(source, status_badge(source.runs.first()))
                   for source in CrawlSource.objects.filter(enabled=True)]  # fmt: skip
        return super().changelist_view(
            request, {**(extra_context or {}), "crawl_sources": sources}
        )


# --- Authorities --------------------------------------------------------


class PlaceGeometryInline(Stacked):
    model = m.PlaceGeometry


class PlaceAliasInline(Tabular):
    model = m.PlaceAlias


@admin.register(m.Place)
class PlaceAdmin(Admin):
    ordering = ["name_preferred"]
    # The columns the PI uses for mapping; macro_region stays a filter only.
    list_display = ["place_id", "name_preferred", "country_modern", "latitude", "longitude",
                    "coord_status", "place_type"]  # fmt: skip
    list_filter = [
        "place_type",
        "coord_status",
        "map_level",
        "country_modern",
        "macro_region",
    ]
    search_fields = ["place_id", "name_preferred", "name_modern", "placealias__alias"]
    autocomplete_fields = ["broader_place"]
    inlines = [PlaceGeometryInline, PlaceAliasInline]


@admin.register(m.Agent)
class AgentAdmin(Admin):
    ordering = ["name_preferred"]
    list_display = ["agent_id", "name_preferred", "agent_type", "life_dates"]
    list_filter = ["agent_type"]
    search_fields = ["agent_id", "name_preferred", "name_variants"]


class TermAliasInline(Tabular):
    model = m.TermAlias


@admin.register(m.Term)
class TermAdmin(Admin):
    ordering = ["vocabulary", "label"]
    list_display = ["term_id", "label", "vocabulary", "term_group", "default_form",
                    "madras_family", "status"]  # fmt: skip
    list_filter = ["vocabulary", "status", "term_group", "madras_family"]
    search_fields = ["term_id", "label", "variant_labels", "termalias__alias"]
    inlines = [TermAliasInline]


@admin.register(m.Source)
class SourceAdmin(Admin):
    ordering = ["source_id"]
    list_display = ["source_id", "citation", "holding_institution"]
    search_fields = ["source_id", "citation"]


class CollectionItemByCollectionInline(Tabular):
    model = m.CollectionItem
    autocomplete_fields = ["item"]
    tab = False


@admin.register(m.Collection)
class CollectionAdmin(Admin):
    ordering = ["collection_id"]
    list_display = ["collection_id", "name", "marker_place"]
    autocomplete_fields = ["marker_place"]
    inlines = [CollectionItemByCollectionInline]


# --- Evidence across records ---------------------------------------------


@admin.action(description="Confirm selected links (shown on the public site)")
def confirm_links(modeladmin, request, queryset):
    n = queryset.update(status="confirmed")
    messages.success(request, f"{n} links confirmed.")


@admin.register(m.Relationship)
class RelationshipAdmin(Admin):
    ordering = ["relationship_id"]
    list_display = [
        "relationship_id",
        "from_item",
        "rel_type",
        "to_item",
        "status",
        "confidence",
    ]
    list_filter = ["status", "rel_type", "confidence"]
    search_fields = [
        "from_item__item_id",
        "from_item__title",
        "to_item__item_id",
        "to_item__title",
    ]
    autocomplete_fields = ["from_item", "to_item"]
    actions = [confirm_links]


@admin.register(m.TradeObservation)
class TradeObservationAdmin(Admin):
    ordering = ["observation_id"]
    list_display = ["observation_id", "item", "observation_type", "textile_description",
                    "quantity", "quantity_unit", "amount_value", "currency_std", "needs_review"]  # fmt: skip
    list_filter = ["observation_type", "needs_review", "currency_std"]
    search_fields = ["item__item_id", "textile_description", "price_text_original"]
    autocomplete_fields = ["item"]


@admin.register(m.Movement)
class MovementAdmin(Admin):
    ordering = ["item", "leg", "movement_id"]
    list_display = [
        "movement_id",
        "item",
        "leg",
        "from_place",
        "to_place",
        "order_status",
        "certainty",
    ]
    list_filter = ["order_status", "certainty"]
    search_fields = [
        "item__item_id",
        "from_place__name_preferred",
        "to_place__name_preferred",
    ]
    autocomplete_fields = ["item", "from_place", "to_place"]


@admin.register(m.Media)
class MediaAdmin(Admin):
    ordering = ["item", "media_id"]
    list_display = [
        "media_id",
        "item",
        "media_type",
        "is_primary",
        "storage_key",
        "external_url",
    ]
    list_filter = ["media_type", "is_primary"]
    search_fields = ["item__item_id", "storage_key", "external_url"]
    autocomplete_fields = ["item"]


# --- Review queue and logs ----------------------------------------------


@admin.register(m.DataIssue)
class DataIssueAdmin(Admin):
    ordering = ["issue_id"]
    list_display = ["issue_id", "item", "issue_type", "severity", "status"]
    list_filter = ["status", "severity", "issue_type"]
    search_fields = ["item__item_id", "legacy_id", "detail"]
    autocomplete_fields = ["item"]


@admin.register(m.NormalizationLog)
class NormalizationLogAdmin(ModelAdmin):
    ordering = ["log_id"]
    list_display = ["log_id", "field", "original_value", "becomes", "kind", "n_records"]
    list_filter = ["kind", "field"]
    search_fields = ["original_value", "becomes"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
