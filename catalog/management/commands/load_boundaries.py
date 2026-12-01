"""Apply catalog/data/place_boundaries.geojson to place_geometry (load_catalog runs this too).

With --build NE_DIR, first rebuild that file from Natural Earth downloads (see catalog/boundaries.py).
"""

import json

from django.core.management.base import BaseCommand
from django.db import transaction

from catalog.boundaries import PATH, apply_boundaries, build


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument(
            "--build",
            metavar="NE_DIR",
            help="Folder holding the Natural Earth GeoJSON files.",
        )

    def handle(self, **options):
        if options["build"]:
            PATH.write_text(
                json.dumps(build(options["build"]), separators=(",", ":")) + "\n"
            )
            self.stdout.write(f"Wrote {PATH}")
        with transaction.atomic():
            for line in apply_boundaries():
                self.stdout.write(line)
