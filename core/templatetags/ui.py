from decimal import Decimal, InvalidOperation

from django import template
from django.contrib.humanize.templatetags.humanize import intcomma
from django.utils.http import urlencode

register = template.Library()


@register.filter
def naira(value, decimals=2):
    """Format a number as Nigerian Naira, e.g. 12500 -> ₦12,500.00"""
    if value in (None, ""):
        return "—"
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        return value
    decimals = int(decimals)
    formatted = f"{amount:,.{decimals}f}"
    return f"₦{formatted}"


@register.filter
def qty(value):
    if value in (None, ""):
        return "0"
    return intcomma(value)


@register.filter
def initials(name):
    parts = [p for p in str(name).split() if p[:1].isalnum()]
    return "".join(p[0] for p in parts[:2]).upper() or "?"


@register.simple_tag(takes_context=True)
def query_replace(context, **kwargs):
    """Keep current GET filters while changing one value (used for paging)."""
    params = context["request"].GET.copy()
    for key, value in kwargs.items():
        if value in (None, ""):
            params.pop(key, None)
        else:
            params[key] = value
    return "?" + urlencode(params, doseq=True) if params else "?"


@register.simple_tag(takes_context=True)
def active(context, *url_names):
    match = getattr(context["request"], "resolver_match", None)
    if match and match.view_name in url_names:
        return "active"
    if match:
        for name in url_names:
            if name.endswith("*") and match.view_name.startswith(name[:-1]):
                return "active"
    return ""
