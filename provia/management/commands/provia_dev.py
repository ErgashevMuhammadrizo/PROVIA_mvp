import subprocess
import sys
from time import sleep

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Start the local Django server and generation worker."

    def add_arguments(self, parser):
        parser.add_argument("address", nargs="?", default="127.0.0.1:8000")
        parser.add_argument("--telegram", action="store_true", help="Start the configured Telegram poller.")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("provia_dev requires DEBUG=1.")
        commands = [["runserver", options["address"], "--noreload"], ["provia_worker"]]
        if options["telegram"]:
            if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_BOT_USERNAME:
                raise CommandError("Configure the Telegram bot before using --telegram.")
            commands.append(["provia_bot"])
        processes = []
        try:
            for command in commands:
                processes.append(subprocess.Popen([sys.executable, str(settings.BASE_DIR / "manage.py"), *command,
                                                   "--settings", settings.SETTINGS_MODULE]))
            while True:
                for command, process in zip(commands, processes, strict=True):
                    if process.poll() is not None:
                        raise CommandError(f"{command[0]} stopped (exit {process.returncode}).")
                sleep(0.25)
        except KeyboardInterrupt:
            pass
        finally:
            for process in processes:
                if process.poll() is None:
                    process.terminate()
            for process in processes:
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
