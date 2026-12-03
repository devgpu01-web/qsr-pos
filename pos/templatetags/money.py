import re
from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def inr(value):
    """₹1,23,456 with Indian digit grouping; drops .00."""
    try:
        n = Decimal(value).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return value
    whole, frac = f"{abs(n):.2f}".split(".")
    if len(whole) > 3:
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", whole[:-3])
        whole = f"{head},{whole[-3:]}"
    return f"{'-' if n < 0 else ''}₹{whole}{'' if frac == '00' else '.' + frac}"
