"""Copy images uploaded to the old textile records (material.Image) onto their catalog records.

Catalog records keep the old record's numeric ID in legacy_id, so each old image finds its
record; images on a merged record go to the record it was merged into. The files stay where
they are in storage: only Media rows pointing at them are created. Safe to run again.
"""

from django.db.models import Q

from catalog.models import Item, Media
from material.models import Image


def link_legacy_images():
    """Returns a short report: lines of text for the admin page or the command output."""
    items = {
        i.legacy_id: i.merged_into_id or i.pk
        for i in Item.objects.filter(legacy_system="TextileRecord")
    }
    already = set(
        Media.objects.exclude(storage_key=None).values_list("item_id", "storage_key")
    )
    has_primary = set(
        Media.objects.filter(media_type="image", is_primary=True).values_list(
            "item_id", flat=True
        )
    )
    linked, existing, unmatched = [], 0, []
    for old in Image.objects.order_by("id"):
        target = items.get(str(old.textile_record_id))
        if target is None:
            unmatched.append(f"old record {old.textile_record_id} ({old.image.name})")
            continue
        if (target, old.image.name) in already:
            existing += 1
            continue
        Media.objects.create(
            item_id=target,
            media_type="image",
            storage_key=old.image.name,
            is_primary=target not in has_primary,
            is_public=old.is_image_public,
            caption=old.caption or None,
            alt_text=old.alt_text or None,
            description=old.description or None,
            rights_document=old.image_rights_documentation.name or None,
        )
        has_primary.add(target)
        already.add((target, old.image.name))
        linked.append(target)
    needs_rights = sorted(
        Item.objects.filter(pk__in=linked, media__is_public=True)
        .filter(Q(rights_statement__isnull=True) | Q(rights_statement=""))
        .values_list("pk", flat=True)
        .distinct()
    )
    report = [
        f"Images on the old records: {Image.objects.count()}",
        f"Linked now: {len(linked)} (to {len(set(linked))} records)",
        f"Already linked: {existing}",
    ]
    if unmatched:
        report.append(f"No catalog record for {len(unmatched)}:")
        report += [f"  {u}" for u in unmatched]
    if needs_rights:
        report.append(
            f"Public images on {len(needs_rights)} records with no rights statement "
            "(they stay hidden until one is added):"
        )
        report.append("  " + ", ".join(needs_rights))
    return report
