from django import template

from ..i18n import label, tr

register = template.Library()


@register.simple_tag(takes_context=True)
def t(context, key):
    return tr(key, context.get("lang", "uz"))


@register.filter
def localname(obj, lang):
    return obj.name(lang) if obj else ""


@register.filter
def state(key, lang):
    return label(key, lang)


@register.filter
def money(value):
    return f"{value:,}".replace(",", " ")


@register.filter
def answer_at(options, index):
    return options[index]


@register.filter
def split_csv(value):
    return value.split(",")
