import os

import boto3
from botocore.config import Config
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.management import BaseCommand, CommandError, call_command
from django.db import connection, transaction
from reversion.models import Revision as ReversionRevision
from wagtail.models import Comment, ModelLogEntry, PageLogEntry, Site

from crawler.models import StagedMuseumItem
from material.models import TextileRecord


class Command(BaseCommand):
    help = "Migrate and configure the disposable CT development database."

    def handle(self, **options):
        if not settings.OBJ_STORAGE:
            raise CommandError(
                "Only the object-storage development site may be prepared."
            )
        if settings.AWS_STORAGE_BUCKET_NAME != "dev.connectingthreads.co.uk":
            raise CommandError(
                "Refusing to write outside the development media bucket."
            )
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database(), current_user")
            database, role = cursor.fetchone()
            if (
                database not in {"connectingthreads", "connectingthreads_next"}
                or role != "developer_connectingthreads"
            ):
                raise CommandError(
                    "Only developer_connectingthreads on connectingthreads or "
                    "connectingthreads_next may prepare development data."
                )

        password = os.environ.get("DEV_ADMIN_PASSWORD", "")
        if not password:
            raise CommandError("DEV_ADMIN_PASSWORD must be supplied by the dev Secret.")
        user_model = get_user_model()
        validate_password(password, user_model(username="dev-admin"))
        call_command("migrate", interactive=False, verbosity=0)

        with transaction.atomic():
            if database == "connectingthreads_next":
                StagedMuseumItem.objects.update(review_notes="", reviewed_by=None)
                TextileRecord.objects.update(record_creator="")
                ReversionRevision.objects.all().delete()
                Comment.objects.all().delete()
                PageLogEntry.objects.all().delete()
                ModelLogEntry.objects.all().delete()
            site = Site.objects.get(is_default_site=True)
            site.hostname = "dev.connectingthreads.co.uk"
            site.port = 443
            site.site_name = "Connecting Threads (development)"
            site.save()
            user_model.objects.update_or_create(
                username="dev-admin",
                defaults={
                    "email": "dev-admin@example.invalid",
                    "password": make_password(password),
                    "is_active": True,
                    "is_staff": True,
                    "is_superuser": True,
                },
            )

        self.sync_media()
        self.stdout.write("[refresh] development database and media prepared")

    def sync_media(self):
        # The dev key is read-only on the source and R/W only on the destination.
        client = boto3.client(
            "s3",
            endpoint_url=settings.AWS_S3_ENDPOINT_URL,
            region_name=settings.AWS_S3_REGION_NAME,
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
            config=Config(s3={"addressing_style": "path"}),
        )
        source = "connectingthreads.co.uk"
        destination = settings.AWS_STORAGE_BUCKET_NAME
        paginator = client.get_paginator("list_objects_v2")
        # shortcut: retain dev-only uploads; add retention if bucket growth warrants it.
        existing = {
            obj["Key"]: (obj["ETag"], obj["Size"])
            for page in paginator.paginate(Bucket=destination)
            for obj in page.get("Contents", [])
        }
        for page in paginator.paginate(Bucket=source):
            for obj in page.get("Contents", []):
                if existing.get(obj["Key"]) != (obj["ETag"], obj["Size"]):
                    client.copy_object(
                        Bucket=destination,
                        Key=obj["Key"],
                        CopySource={"Bucket": source, "Key": obj["Key"]},
                    )
