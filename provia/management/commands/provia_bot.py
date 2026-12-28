from time import sleep
from urllib.error import URLError

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError, close_old_connections

from ...bot import handle, send_due, telegram
from ...models import BotCursor
from ...services import telegram_admin_id


class Command(BaseCommand):
    help = "Run the Telegram bot with one long-polling process."

    def handle(self, *args, **kwargs):
        if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_BOT_USERNAME:
            raise CommandError("Set TELEGRAM_BOT_TOKEN and TELEGRAM_BOT_USERNAME in .env.")
        if settings.TELEGRAM_ADMIN_ID and not telegram_admin_id():
            raise CommandError("TELEGRAM_ADMIN_ID must be a positive Telegram user ID.")
        if settings.TELEGRAM_ADMIN_CHAT_ID:
            try:
                if not int(settings.TELEGRAM_ADMIN_CHAT_ID):
                    raise ValueError
            except ValueError:
                raise CommandError("TELEGRAM_ADMIN_CHAT_ID must be a numeric chat ID.") from None
        try:
            bot = telegram("getMe")
            if bot["username"].casefold() != settings.TELEGRAM_BOT_USERNAME.casefold():
                raise CommandError("The token and bot username belong to different bots.")
            if telegram("getWebhookInfo").get("url"):
                raise CommandError("A webhook is configured; remove it before using polling.")
        except (URLError, TimeoutError, ValueError, KeyError):
            raise CommandError("Could not initialize Telegram. Check token and connection.") from None
        self.stdout.write("PROVIA Telegram bot")
        while True:
            close_old_connections()
            try:
                cursor, _ = BotCursor.objects.get_or_create(pk=bot["id"])
                send_due()
                updates = telegram("getUpdates", offset=cursor.offset, timeout=12, allowed_updates=["message", "callback_query"])
                for update in updates:
                    handle(update)
                    cursor.offset = update["update_id"] + 1
                    cursor.save(update_fields=["offset"])
            except (URLError, TimeoutError, ValueError, KeyError, OperationalError):
                self.stderr.write("Telegram or database temporarily unavailable. Retrying.")
                sleep(4)
