import glob
import os

from django.core.management.base import BaseCommand
from django.conf import settings

from pos.license_views import make_backup


class Command(BaseCommand):
    help = "Copy the database to <db folder>/backups and keep the newest N copies."

    def add_arguments(self, parser):
        parser.add_argument("--keep", type=int, default=14)

    def handle(self, *a, **o):
        dest = os.path.join(os.path.dirname(str(settings.DATABASES["default"]["NAME"])), "backups")
        os.makedirs(dest, exist_ok=True)
        path = make_backup(dest)
        old = sorted(glob.glob(os.path.join(dest, "qsr-backup-*.sqlite3")))
        for f in old[:-o["keep"]]:
            os.remove(f)
        self.stdout.write(self.style.SUCCESS(f"Backup saved: {path}"))
