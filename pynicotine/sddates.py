# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""How dates and hours are written, the same everywhere and in the language of the program (strftime's "%x" follows the
region of Windows, which may be another one)."""

import time

from datetime import date

from pynicotine.utils import get_language
from pynicotine.utils import humanize

# As Windows writes the short date of each language, with two digits so that they line up in a column
DATE_FORMATS = {
    "de": "%d.%m.%Y",
    "en": "%m/%d/%Y",
    "eu": "%Y/%m/%d"
}
DEFAULT_DATE_FORMAT = "%d/%m/%Y"
# The first day of a month, in the languages that say it as an ordinal
FIRST_DAYS = {"fr": "1er", "it": "1º"}
# Where the days of the week always have a capital


def format_clock(timestamp=None):
    """"17:45"."""
    return time.strftime("%H:%M", time.localtime(timestamp))


def format_date(timestamp=None):
    """"24/12/2026"."""
    return time.strftime(DATE_FORMATS.get(get_language(), DEFAULT_DATE_FORMAT), time.localtime(timestamp))


def format_date_time(timestamp=None):
    """"24/12/2026 17:45"."""
    return f"{format_date(timestamp)} {format_clock(timestamp)}"


def as_line_start(when):
    """"Just now", "Yesterday 23:05": a moment that starts a cell or a line, instead of going inside a sentence."""
    return when[:1].upper() + when[1:]


def get_days_ago(timestamp, now=None):
    """0 is today and 1 yesterday, by the calendar and not by blocks of 24 hours."""

    day = time.localtime(timestamp)
    today = time.localtime(now)

    # At noon, so that the days of 23 and 25 hours don't count one more or one less
    return round((time.mktime((today.tm_year, today.tm_mon, today.tm_mday, 12, 0, 0, 0, 0, -1))
                  - time.mktime((day.tm_year, day.tm_mon, day.tm_mday, 12, 0, 0, 0, 0, -1))) / 86400)


def format_time_ago(timestamp, now=None):
    """"just now", "5 minutes ago", "3 days ago"."""

    if not timestamp:
        return ""

    seconds = max((time.time() if now is None else now) - timestamp, 0)

    if seconds < 60:
        return _("just now")

    minutes = int(seconds // 60)

    if minutes < 60:
        return ngettext("%(num)s minute ago", "%(num)s minutes ago", minutes) % {"num": minutes}

    hours = minutes // 60

    if hours < 24:
        return ngettext("%(num)s hour ago", "%(num)s hours ago", hours) % {"num": hours}

    return _format_num_days_ago(hours // 24)


def _format_num_days_ago(num_days):
    return ngettext("%(num)s day ago", "%(num)s days ago", num_days) % {"num": humanize(num_days)}


def format_when(timestamp, now=None):
    """The day and the hour of something: "today 03:58", "yesterday 23:05", "Mon 20:15", or the date."""

    if not timestamp:
        return "—"

    days_ago = get_days_ago(timestamp, now)
    clock = format_clock(timestamp)

    if days_ago <= 0:
        return _("today %s") % clock

    if days_ago == 1:
        return _("yesterday %s") % clock

    if days_ago < 7:
        return f"{get_short_weekday_name(time.localtime(timestamp).tm_wday)} {clock}"

    return format_date(timestamp)


def format_day_heading(timestamp, now=None):
    """What goes above the things of one day: "Today", "Yesterday", "Monday", or the date."""

    days_ago = get_days_ago(timestamp, now)

    if days_ago == 0:
        return _("Today")

    if days_ago == 1:
        return _("Yesterday")

    if 1 < days_ago < 7:
        return get_weekday_name(time.localtime(timestamp).tm_wday)

    return format_date(timestamp)


def get_month_name(month):
    """The short name of a month, from 0."""
    return (_("Jan"), _("Feb"), _("Mar"), _("Apr"), _("May"), _("Jun"), _("Jul"), _("Aug"), _("Sep"), _("Oct"),
            _("Nov"), _("Dec"))[month]


def get_weekday_name(weekday):
    """From 0, Monday."""
    return (_("Monday"), _("Tuesday"), _("Wednesday"), _("Thursday"), _("Friday"), _("Saturday"),
            _("Sunday"))[weekday]


def get_short_weekday_name(weekday):
    return (_("Mon"), _("Tue"), _("Wed"), _("Thu"), _("Fri"), _("Sat"), _("Sun"))[weekday]


def _get_day_number(day):
    return FIRST_DAYS.get(get_language(), day) if day == 1 else day


def format_day_month(day, month):
    """"Dec 24" ("24 des."), with the month from 0."""
    return _("%(month)s %(day)s") % {"day": _get_day_number(day), "month": get_month_name(month)}


def format_long_day_month(day, month):
    """"December 24" ("24 de desembre"), with the month from 0."""

    months = (
        _("January %s"), _("February %s"), _("March %s"), _("April %s"), _("May %s"), _("June %s"),
        _("July %s"), _("August %s"), _("September %s"), _("October %s"), _("November %s"), _("December %s")
    )
    return months[month] % _get_day_number(day)


def format_weekday_day_month(weekday, day, month):
    """"Thursday, Dec 24", with the month from 0."""
    return _("%(weekday)s, %(month)s %(day)s") % {
        "weekday": get_weekday_name(weekday), "day": _get_day_number(day), "month": get_month_name(month)}


def format_long_weekday_day_month(weekday, day, month):
    """"Thursday, December 24" ("Dijous, 24 de desembre"), with the month from 0."""
    return _("%(weekday)s, %(date)s") % {
        "weekday": get_weekday_name(weekday), "date": format_long_day_month(day, month)}


def format_weekly_moment(weekday, hour, is_short=False):
    """When something happens every week: "Tuesdays in the afternoon", or shorter, "Tuesday in the afternoon"."""

    if hour < 6:
        # Not "at night": many call that the night of the day before
        text = _("%s after midnight")
    elif hour < 12:
        text = _("%s in the morning")
    elif hour < 14:
        text = _("%s at midday")
    elif hour < 18:
        text = _("%s in the afternoon")
    elif hour < 20:
        text = _("%s in the evening")
    else:
        text = _("%s at night")

    if is_short:
        return text % get_weekday_name(weekday)

    return text % (_("Mondays"), _("Tuesdays"), _("Wednesdays"), _("Thursdays"), _("Fridays"), _("Saturdays"),
                   _("Sundays"))[weekday]


def format_month_year(month, year):
    """"Dec 2026", with the month from 0."""
    return _("%(month)s %(year)s") % {"month": get_month_name(month), "year": year}


def format_days_ago(day, today):
    """"today", "yesterday", "3 days ago", "Dec 12", or "Dec 2025" in another year. The days are counted as
    date.toordinal() does."""

    if day >= today:
        return _("today").lower()  # inside a sentence elsewhere, a value by itself in some languages

    if day == today - 1:
        return _("yesterday").lower()

    if today - day < 7:
        return _format_num_days_ago(today - day)

    moment = date.fromordinal(day)

    if moment.year != date.fromordinal(today).year:
        return format_month_year(moment.month - 1, moment.year)

    return format_day_month(moment.day, moment.month - 1)


def format_date_ago(timestamp):
    """The same for a moment: "today", "yesterday", "3 days ago", "Dec 12", or "Dec 2025"."""
    return format_days_ago(date.fromtimestamp(timestamp).toordinal(), date.today().toordinal())
