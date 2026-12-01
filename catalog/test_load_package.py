import io
import zipfile
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError
from django.urls import reverse

from catalog.admin import unpack_package

URL = "admin:catalog_item_load_package"


def zipped(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return SimpleUploadedFile("package.zip", buf.getvalue(), "application/zip")


def test_unpack_takes_only_the_package_csvs(tmp_path):
    upload = zipped({"build/csv/item.csv": "a", "build/csv/place.csv": "b",
                     "build/notes.txt": "x", "build/other.csv": "not beside item.csv",
                     "__MACOSX/build/csv/._item.csv": "junk"})  # fmt: skip
    unpack_package(upload, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["item.csv", "place.csv"]


def test_unpack_explains_bad_uploads(tmp_path):
    with pytest.raises(CommandError, match="not a zip"):
        unpack_package(SimpleUploadedFile("x.zip", b"nope"), tmp_path)
    with pytest.raises(CommandError, match="exactly one item.csv"):
        unpack_package(zipped({"place.csv": "b"}), tmp_path)


@pytest.fixture
def superuser_client(client, db, settings):
    settings.STORAGES = {**settings.STORAGES, "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}  # fmt: skip
    client.force_login(
        get_user_model().objects.create_superuser("a", "a@example.invalid", "x")
    )
    return client


def test_superuser_loads_a_package(superuser_client):
    assert "Load database package" in superuser_client.get(
        reverse("admin:catalog_item_changelist")).content.decode()  # fmt: skip

    def fake_load(name, folder, stdout):
        assert name == "load_catalog" and (folder / "item.csv").read_text() == "a"
        stdout.write("item: 1\n")

    with patch("catalog.admin.call_command", side_effect=fake_load):
        html = superuser_client.post(reverse(URL), {"package": zipped({"csv/item.csv": "a"})},
                                     follow=True).content.decode()  # fmt: skip
    assert "Catalog loaded." in html and "item: 1" in html


def test_loader_errors_are_shown_not_raised(superuser_client):
    html = superuser_client.post(
        reverse(URL), {"package": zipped({"item.csv": "a"})}
    ).content.decode()
    assert "Missing CSVs" in html  # the real loader's own check


def test_staff_who_are_not_superusers_are_turned_away(client, db):
    client.force_login(
        get_user_model().objects.create_user("s", password="x", is_staff=True)
    )
    assert client.get(reverse(URL)).status_code == 302
