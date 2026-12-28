from pathlib import Path

from django.db.utils import OperationalError, ProgrammingError
from django.utils.translation import get_language

from .models import LANGS, SiteConfig

MESSAGES = {}
for line in Path(__file__).with_name("strings.txt").read_text().splitlines():
    key, *variants = line.split("|")
    MESSAGES[key] = dict(zip(("uz", "ru", "en"), variants))


def tr(key, lang="uz"):
    return MESSAGES.get(key, {}).get(lang, key)


def context(request):
    lang = getattr(request, "LANGUAGE_CODE", get_language()) or "uz"
    try:
        config = SiteConfig.current()
    except (OperationalError, ProgrammingError):
        config = None
    return {"lang": lang, "languages": LANGS, "site_config": config, "request_path": request.get_full_path()}


def label(state, lang):
    return tr("receipt_wait" if state == "new" else state, lang)
