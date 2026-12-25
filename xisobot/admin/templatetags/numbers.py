from django import template

register = template.Library()


@register.filter
def spaced(value) -> str:
    """1234567 as 1 234 567."""
    return f"{int(value or 0):,}".replace(",", "\u00a0")
