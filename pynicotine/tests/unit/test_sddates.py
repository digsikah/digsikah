# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import glob
import os
import re
import time

from unittest import TestCase
from unittest.mock import patch

from pynicotine.i18n import OFFERED_LANGUAGES
from pynicotine.sddates import as_line_start
from pynicotine.sddates import format_date
from pynicotine.sddates import format_date_ago
from pynicotine.sddates import format_date_time
from pynicotine.sddates import format_day_heading
from pynicotine.sddates import format_days_ago
from pynicotine.sddates import format_long_weekday_day_month
from pynicotine.sddates import format_time_ago
from pynicotine.sddates import format_weekly_moment
from pynicotine.sddates import format_when
from pynicotine.sddates import get_days_ago
from pynicotine.sdprofiletext import split_collection_lines
from pynicotine.utils import factorize
from pynicotine.utils import human_percent
from pynicotine.utils import human_size
from pynicotine.utils import human_size_limit
from pynicotine.utils import human_speed
from pynicotine.utils import human_speed_limit
from pynicotine.utils import humanize

SOURCE_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
DOT_LANGUAGES = ("ca", "de", "es_ES", "eu", "it")


def use_language(language):
    return patch.dict(os.environ, {"LANGUAGE": language})


def get_moment(*args):
    return time.mktime((*args, 0, 0, -1))


class NumbersTest(TestCase):

    def test_thousands_and_decimals_go_together(self):
        """Both follow the language of the program, whatever the region of the system is."""

        for language in DOT_LANGUAGES:
            with self.subTest(language=language), use_language(language):
                self.assertEqual(humanize(999), "999")
                self.assertEqual(humanize(1332), "1.332")
                self.assertEqual(humanize(11212000), "11.212.000")
                self.assertEqual(humanize(1332.5), "1.332,5")
                self.assertEqual(human_size(24482000000), "22,8 GB")

        with use_language("en"):
            self.assertEqual(humanize(11212000), "11,212,000")
            self.assertEqual(humanize(1332.5), "1,332.5")
            self.assertEqual(human_speed(1290000), "1.23 MB/s")

        with use_language("fr"):
            self.assertEqual(humanize(11212000), "11\u202f212\u202f000")
            self.assertEqual(human_size(24482000000), "22,8 Go")
            self.assertEqual(human_speed(1290000), "1,23 Mo/s")
            self.assertEqual(human_size(512), "512 o")

    def test_limits_are_written_as_they_are_set(self):

        with use_language("ca"):
            self.assertEqual(human_speed_limit(5000), "5.000 kB/s")
            self.assertEqual(human_size_limit(256), "256 MB")
            self.assertEqual(human_size_limit(1500), "1.500 MB")
            self.assertEqual(human_size_limit(2048), "2 GB")

    def test_percents(self):

        for language, expected in (
            ("ca", "38 %"), ("de", "38 %"), ("en", "38%"), ("es_ES", "38 %"), ("eu", "% 38"), ("fr", "38\u202f%"),
            ("it", "38%")
        ):
            with self.subTest(language=language), use_language(language):
                self.assertEqual(human_percent(38), expected)

    def test_genres_of_a_profile_in_any_language(self):
        """The bars of the genres are read from a text that the other program wrote in its own language."""

        for language, _name in OFFERED_LANGUAGES:
            with self.subTest(language=language), use_language(language):
                line = f"Genres: Rock ({human_percent(60)}), Drum & Bass ({human_percent('<1')})"
                self.assertEqual(split_collection_lines([line])[1], [("Rock", 60), ("Drum & Bass", 1)])

    def test_french_sizes_can_be_typed(self):
        self.assertEqual(factorize("10mo"), factorize("10mb"))
        self.assertEqual(factorize("10mio"), factorize("10mib"))


class DatesTest(TestCase):

    def test_date_of_each_language(self):

        moment = get_moment(2026, 3, 9, 17, 5, 0)

        for language, expected in (
            ("ca", "09/03/2026"), ("de", "09.03.2026"), ("en", "03/09/2026"), ("es_ES", "09/03/2026"),
            ("eu", "2026/03/09"), ("fr", "09/03/2026"), ("it", "09/03/2026")
        ):
            with self.subTest(language=language), use_language(language):
                self.assertEqual(format_date(moment), expected)
                self.assertEqual(format_date_time(moment), f"{expected} 17:05")

    def test_whole_day(self):
        self.assertEqual(format_long_weekday_day_month(6, 27, 11), "Sunday, December 27")

    def test_weekly_moment(self):

        for weekday, hour, expected, expected_short in (
            (1, 0, "Tuesdays after midnight", "Tuesday after midnight"),
            (0, 4, "Mondays after midnight", "Monday after midnight"),
            (1, 6, "Tuesdays in the morning", "Tuesday in the morning"),
            (1, 12, "Tuesdays at midday", "Tuesday at midday"),
            (5, 16, "Saturdays in the afternoon", "Saturday in the afternoon"),
            (1, 18, "Tuesdays in the evening", "Tuesday in the evening"),
            (6, 22, "Sundays at night", "Sunday at night")
        ):
            with self.subTest(weekday=weekday, hour=hour), use_language("en"):
                self.assertEqual(format_weekly_moment(weekday, hour), expected)
                self.assertEqual(format_weekly_moment(weekday, hour, is_short=True), expected_short)

    def test_time_ago(self):

        now = 1_700_000_000

        for seconds, expected in (
            (0, "just now"), (59, "just now"), (60, "1 minute ago"), (119, "1 minute ago"), (300, "5 minutes ago"),
            (3600, "1 hour ago"), (86399, "23 hours ago"), (86400, "1 day ago"), (3 * 86400, "3 days ago")
        ):
            self.assertEqual(format_time_ago(now - seconds, now), expected)

        self.assertEqual(format_time_ago(now + 50, now), "just now")
        self.assertEqual(format_time_ago(None), "")

    def test_a_moment_that_starts_a_line(self):

        self.assertEqual(as_line_start("just now"), "Just now")
        self.assertEqual(as_line_start("5 minutes ago"), "5 minutes ago")
        self.assertEqual(as_line_start("—"), "—")
        self.assertEqual(as_line_start(""), "")

    def test_days_go_by_the_calendar(self):

        now = get_moment(2026, 12, 24, 0, 30, 0)

        self.assertEqual(get_days_ago(get_moment(2026, 12, 24, 0, 5, 0), now), 0)
        self.assertEqual(get_days_ago(get_moment(2026, 12, 23, 23, 55, 0), now), 1)

        with use_language("en"):
            for moment, when, heading in (
                (get_moment(2026, 12, 24, 0, 5, 0), "today 00:05", "Today"),
                (get_moment(2026, 12, 23, 23, 55, 0), "yesterday 23:55", "Yesterday"),
                (get_moment(2026, 12, 21, 9, 0, 0), "Mon 09:00", "Monday"),
                (get_moment(2026, 12, 17, 9, 0, 0), "12/17/2026", "12/17/2026")
            ):
                self.assertEqual(format_when(moment, now), when)
                self.assertEqual(format_day_heading(moment, now), heading)

    def test_short_date(self):

        today = 739974  # 24 December 2026

        with use_language("en"):
            self.assertEqual([format_days_ago(today - days, today) for days in (0, 1, 2, 6, 23, 400)], [
                "today", "yesterday", "2 days ago", "6 days ago", "Dec 1", "Nov 2025"])

        self.assertEqual(format_date_ago(time.time()), "today")


class OneWayTest(TestCase):

    def test_only_one_way_to_write_them(self):
        """Dates and numbers are written by sddates.py and utils.py: a date by hand ends up in another order, and "%x"
        or ":n" in the region of Windows and not in the language of the program."""

        # A day compared with another, names of files, logs, and the order of the dates in Nicotine+'s logs
        not_shown = {"sddates.py", "utils.py"}
        patterns = {
            "a date of the region": re.compile(r"""strftime\(["'][^"']*%[xXc]"""),
            "a date by hand": re.compile(r"""strftime\(["'](?:%H:%M|%d/%m/%Y|%m/%d/%Y)["']"""),
            "a number of the region": re.compile(r"\{\w+:n\}"),
            "a percent by hand": re.compile(r"""_\(["'][^"']*%%|\} ?%["']""")
        }
        found = []

        for path in glob.glob(os.path.join(SOURCE_PATH, "**", "*.py"), recursive=True):
            relative_path = os.path.relpath(path, SOURCE_PATH).replace(os.sep, "/")

            if relative_path in not_shown or relative_path.startswith("tests/"):
                continue

            with open(path, encoding="utf-8") as file_handle:
                for number, line in enumerate(file_handle, start=1):
                    if "(2033, 11, 22" in line:
                        continue

                    found += [f"{relative_path}:{number}: {name}" for name, pattern in patterns.items()
                              if pattern.search(line)]

        self.assertEqual(found, [])
