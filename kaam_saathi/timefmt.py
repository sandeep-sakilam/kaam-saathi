"""Times are stored in UTC and shown in IST; money is stored in paise and shown in rupees."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from kaam_saathi.db import as_utc

IST = timezone(timedelta(hours=5, minutes=30), "IST")


def ist(dt: datetime | None, with_time: bool = True) -> str:
    value = as_utc(dt)
    if value is None:
        return ""
    local = value.astimezone(IST)
    return local.strftime("%d %b %Y, %H:%M IST" if with_time else "%d %b %Y")


def rupees(paise: int) -> str:
    """Indian digit grouping: 620000 paise -> '₹6,200'; 12300000 -> '₹1,23,000'."""
    whole, frac = divmod(abs(int(paise)), 100)
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    sign = "-" if paise < 0 else ""
    return f"{sign}₹{s}" + (f".{frac:02d}" if frac else "")
