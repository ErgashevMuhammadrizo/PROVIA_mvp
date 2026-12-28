from time import sleep

from django.core.management.base import BaseCommand
from django.db import OperationalError, close_old_connections

from ...ai import process_one


class Command(BaseCommand):
    help = "Process the durable thesis generation queue."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **options):
        self.stdout.write("PROVIA generation worker")
        while True:
            close_old_connections()
            try:
                processed = process_one()
            except OperationalError:
                if options["once"]:
                    raise
                self.stderr.write("Database temporarily unavailable.")
                processed = False
            if options["once"]:
                break
            if not processed:
                sleep(2)
