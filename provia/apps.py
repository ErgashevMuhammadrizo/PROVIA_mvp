from django.apps import AppConfig
from django.utils.functional import lazy
from django.utils.translation import get_language


class ProviaConfig(AppConfig):
    name = "provia"

    def ready(self):
        from .i18n import tr

        def localized(key):
            return lazy(lambda: tr(key, get_language()), str)()

        self.verbose_name = localized("admin_provia")
        names = {
            "user": "users", "plan": "plans", "siteconfig": "settings",
            "thesis": "works", "ticket": "support", "subscription": "billing", "notice": "admin_notices",
        }
        shared = {
            key: "admin_" + key for key in (
                "name_uz", "name_ru", "name_en", "code", "active", "quota", "access", "days", "color",
                "accent", "cover", "focus", "font", "position", "provider", "demo", "error", "stage",
                "content", "attempts", "changed", "due", "sent", "chat", "method",
            )
        }
        shared.update({
            "user": "users", "price": "amount", "lang": "select_lang", "language": "languages", "created": "date",
            "phone": "phone", "card_number": "card", "card_owner": "card_owner", "starts": "starts",
            "ends": "valid_until", "model_override": "admin_model", "signup_enabled": "admin_signup",
            "generation_enabled": "admin_generation", "sales_enabled": "admin_sales", "instructions": "admin_instructions",
            "layout": "layout", "order": "order", "status": "status", "institution": "institution",
            "supervisor": "supervisor", "sources": "sources", "brief": "brief", "topic": "topic",
            "archive": "archived", "archived": "archived", "subject": "topic_support", "reply": "reply", "body": "message",
        })
        for model in self.get_models():
            key = names.get(model._meta.model_name)
            if key:
                model._meta.verbose_name = model._meta.verbose_name_plural = localized(key)
            for field in model._meta.fields:
                key = shared.get(field.name)
                if key and not field._verbose_name:
                    field.verbose_name = localized(key)
