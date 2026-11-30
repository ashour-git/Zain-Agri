"""The shop's calendar: days are Egyptian days, whatever the server's time zone."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

SHOP_TZ = ZoneInfo("Africa/Cairo")


def cairo_day(now: datetime) -> tuple[datetime, datetime]:
    """UTC start (inclusive) and end (exclusive) of the Cairo date containing ``now``.

    Built from local midnights, so a daylight-saving change day is 23 or 25 hours long.
    """
    local_date = now.astimezone(SHOP_TZ).date()
    start = datetime.combine(local_date, time(0, 0), tzinfo=SHOP_TZ)
    end = datetime.combine(local_date + timedelta(days=1), time(0, 0), tzinfo=SHOP_TZ)
    return start.astimezone(UTC), end.astimezone(UTC)
