import re


def inr(value, symbol="₹"):
    """Format a number in Indian digit grouping, e.g. 1234567.5 -> ₹12,34,567.50"""
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        v = 0.0
    neg = v < 0
    whole, dec = f"{abs(v):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        whole = head + "," + tail
    return f"{'-' if neg else ''}{symbol}{whole}.{dec}"
