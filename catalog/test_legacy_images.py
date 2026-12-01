import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from catalog.legacy_images import link_legacy_images
from catalog.models import Media
from catalog.templatetags.database_tags import public_images
from catalog.testing import make_item
from material.models import Image, TextileRecord


def old_image(record, name, **kw):
    return Image.objects.create(textile_record=record, image=f"images/{name}", **kw)


@pytest.fixture
def old_records(db):
    a, b, gone = (
        TextileRecord.objects.create(year=1800, is_public=True) for _ in range(3)
    )
    kept = make_item(
        legacy_system="TextileRecord", legacy_id=str(a.pk), rights_statement="PD"
    )
    survivor = make_item(legacy_system="TextileRecord", legacy_id="999")
    make_item(legacy_system="TextileRecord", legacy_id=str(b.pk), merged_into=survivor,
              record_status="merged")  # fmt: skip
    old_image(a, "a1.jpg", is_image_public=True, caption="Headwrap", alt_text="A woman")
    old_image(
        a,
        "a2.jpg",
        is_image_public=False,
        image_rights_documentation="documentation/a2.pdf",
    )
    old_image(b, "b1.jpg", is_image_public=True)
    old_image(gone, "x.jpg")
    return kept, survivor, gone


def test_links_images_keeping_their_settings(old_records):
    kept, survivor, gone = old_records
    report = link_legacy_images()
    first, second = Media.objects.filter(item=kept).order_by("media_id")
    assert (first.storage_key, first.is_primary, first.is_public, first.caption, first.alt_text) == (
        "images/a1.jpg", True, True, "Headwrap", "A woman")  # fmt: skip
    assert (second.is_primary, second.is_public, second.rights_document) == (
        False, False, "documentation/a2.pdf")  # fmt: skip
    assert (
        Media.objects.get(item=survivor).storage_key == "images/b1.jpg"
    )  # merged: goes to survivor
    assert [m.storage_key for m in public_images(kept)] == [
        "images/a1.jpg"
    ]  # private one hidden
    text = "\n".join(report)
    assert "Linked now: 3" in text and f"old record {gone.pk}" in text
    assert survivor.pk in text  # public image but no rights statement
    assert "Already linked: 3" in "\n".join(link_legacy_images())  # safe to run again
    assert Media.objects.count() == 3


def test_admin_button_links_images(old_records, client, settings):
    settings.STORAGES = {**settings.STORAGES, "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}  # fmt: skip
    client.force_login(
        get_user_model().objects.create_superuser("a", "a@example.invalid", "x")
    )
    html = client.post(reverse("admin:catalog_item_load_package"), {"link_images": "1"},
                       follow=True).content.decode()  # fmt: skip
    assert "Linked now: 3" in html and Media.objects.count() == 3
