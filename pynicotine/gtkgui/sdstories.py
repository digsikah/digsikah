# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The fun facts of Statistics, told as short stories: three at a time, others each day. In Statistics side by side,
with a button for more, and on your profile the same ones, one under the other."""

import os

from collections import Counter
from datetime import date
from html import escape
from typing import NamedTuple

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdplacetag import get_place_name
from pynicotine.gtkgui.sdstatsdata import format_files
from pynicotine.gtkgui.sdstatsdata import format_month
from pynicotine.gtkgui.sdstatsdata import format_short_day
from pynicotine.gtkgui.sdstatsdata import format_users
from pynicotine.gtkgui.sdstatsdata import get_country_name
from pynicotine.gtkgui.sdstatsdata import get_user_country
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import Fact
from pynicotine.gtkgui.sdstatspage import FactStrip
from pynicotine.gtkgui.sdstatspage import create_strip_tile
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.popupmenu import popup_person_menu
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdfade import fade_in
from pynicotine.gtkgui.widgets.sdlinebreaks import LAST_WORD
from pynicotine.gtkgui.widgets.sdlinebreaks import NO_BREAK_SPACE
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_words
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_flag_icon_name
from pynicotine.sdartistplaces import get_places
from pynicotine.sddates import format_long_day_month
from pynicotine.sdfind import fold_text
from pynicotine.sdstats import count_by
from pynicotine.sdstats import format_percent
from pynicotine.sdtravels import EARTH_LAP
from pynicotine.sdtravels import MIN_KILOMETRES
from pynicotine.sdtravels import MIN_TREND_USERS
from pynicotine.sdtravels import count_users
from pynicotine.sdtravels import get_clear_genre
from pynicotine.sdtravels import get_distance
from pynicotine.sdtravels import get_farthest_country
from pynicotine.sdtravels import get_homecomings
from pynicotine.sdtravels import get_total_distance
from pynicotine.sdtravels import get_trend
from pynicotine.sdtravels import get_unusual_finds
from pynicotine.sdtravels import get_widest_genre
from pynicotine.utils import humanize

# Around what stands out in a sentence, until it's written as markup
BOLD_START = "\x01"
BOLD_END = "\x02"

MAX_TIED_LETTERS = 28


def shorten(text, max_letters):
    """So that a long title doesn't push the end of the sentence out of sight."""
    return text if len(text) <= max_letters else text[:max_letters - 1].rstrip() + "…"


def bold(text, max_letters=40):
    return f"{BOLD_START}{shorten(str(text), max_letters)}{BOLD_END}"


def get_markup(text):
    """Its last words are tied before there are tags: they have spaces too. With several short sentences, one after the
    other, the first words aren't tied: all together they could be wider than a line."""

    tied_text = tie_words(text)

    if any(len(part) > MAX_TIED_LETTERS for part in tied_text.split(" ")):
        tied_text = LAST_WORD.sub(NO_BREAK_SPACE, text)

    return escape(tied_text, quote=False).replace(
        BOLD_START, "<span weight='600'>").replace(BOLD_END, "</span>")


def format_countries(num_countries):
    return ngettext("%(num)s country", "%(num)s countries", num_countries) % {"num": humanize(num_countries)}


def keep_together(text):
    """A number and its unit, always on the same line."""
    return text.replace(" ", "\N{NO-BREAK SPACE}")


def format_distance(kilometres):
    """To the nearest hundred: from one country to another it's only approximate."""
    return keep_together(_("%s km") % humanize(int(round(kilometres, -2))))


class Story(NamedTuple):
    """One sentence, with a picture of what it's about."""

    text: str
    icon_name: "str | None" = None
    country: "str | None" = None      # its flag as the picture
    username: "str | None" = None     # their photo as the picture and, if there's no other, their menu
    album: "tuple | None" = None      # (key, Album): its cover as the picture
    countries: tuple = ()             # a row of flags under the sentence
    day: "int | None" = None          # in the tooltip
    note: str = ""                    # in the tooltip too: how it's counted
    search: str = ""                  # what the menu looks for
    folder_paths: tuple = ()          # what a click opens; without them, the profile of the user


class Stories:
    """What there is to tell and how each one looks."""

    NUM_SHOWN = 3
    MAX_FLAGS = 7  # as many as fit in the narrowest one, with an arrow at the end
    MIN_COUNTRIES = 3
    MIN_VISIT_FILES = 2
    MIN_DAYS = 3
    MIN_FANS = 3
    MIN_GENRE_COUNTRIES = 5
    MIN_LAPS = 2
    MIN_ARTIST_COUNTRIES = 5
    MAX_FINDS = 7      # the most unusual ones, a different one each day
    ART_SIZE = 40
    SMALL_ART_SIZE = 32

    def __init__(self, own_profile, covers):

        self.own_profile = own_profile
        self.covers = covers
        self.statistics = None
        self.transfers = []
        self.today = date.today()
        self.is_up = True
        self.is_reading = False
        self.places = {}  # artist: ArtistPlace, of the ones that are known
        self.stories = []
        self._num_turns = 0  # how many times others were asked for

    # What to tell #

    @property
    def shown(self):
        """The ones of today, or the next ones if others were asked for. Each day starts where the last one ended."""

        num_stories = len(self.stories)

        if num_stories <= self.NUM_SHOWN:
            return self.stories

        first = (self.today.toordinal() + self._num_turns) * self.NUM_SHOWN
        return [self.stories[(first + index) % num_stories] for index in range(self.NUM_SHOWN)]

    def get_stories(self):

        if not self.transfers:
            return []

        own_country = get_user_country(core.users.login_username) if core.users is not None else None
        farthest = get_farthest_country(self.transfers, own_country) if own_country else None
        self.places = self._get_artist_places()
        finds = self._get_finds(own_country)

        # The ones that can be about the same user or that have a row of flags, far enough not to be seen together
        found = (
            self._tell_farthest_song() if self.is_up else self._tell_countries(),
            self._tell_find(finds, 0),
            self._tell_most_faithful(),
            self._tell_total_distance(own_country),
            self._tell_same_day() if self.is_up else None,
            self._tell_most_wanted() if self.is_up else None,
            self._tell_night(),
            self._tell_widest_genre() if self.is_up else None,
            self._tell_farthest_country(farthest),
            self._tell_homecoming(own_country) if self.is_up else None,
            self._tell_biggest_visit(),
            self._tell_oldest(),
            self._tell_trend() if self.is_up else None,
            self._tell_artist_countries(),
            self._tell_find(finds, 1),
            self._tell_new_country({find.transfer.country for find in finds})
        )
        return [story for story in found if story is not None]

    def _tell_song(self, text, transfer, **details):
        """A story whose picture is the cover of a song, and that opens its folder."""

        title = self.statistics.get_song_title(transfer.song, transfer.artist)
        album = self.statistics.albums.get(transfer.album)
        return Story(
            text, album=(transfer.album, album) if album is not None else None, icon_name="sd-music-note-symbolic",
            search=f"{transfer.artist or ''} {title}".strip(), folder_paths=(os.path.dirname(transfer.song),),
            **details)

    def _tell_farthest_song(self):

        found = self.statistics.get_farthest_song(self.transfers)

        if found is None or len(found[1]) < self.MIN_COUNTRIES:
            return None

        transfer, countries = found
        title = self.statistics.get_song_title(transfer.song, transfer.artist)
        values = {"song": bold(title, 34), "countries": bold(format_countries(len(countries)))}

        if transfer.artist and len(title) + len(transfer.artist) <= 45:
            text = _("%(song)s (%(artist)s) has reached %(countries)s") % {**values, "artist": transfer.artist}
        else:
            text = _("%(song)s has reached %(countries)s") % values

        return self._tell_song(text, transfer, countries=tuple(countries))

    def _tell_countries(self):

        countries = self.statistics.get_countries(self.transfers)

        if len(countries) < self.MIN_COUNTRIES:
            return None

        return Story(
            _("What you've downloaded has come from %s") % bold(format_countries(len(countries))),
            icon_name="sd-arrow-download-symbolic", countries=tuple(countries))

    def _tell_new_country(self, told_countries):

        transfer = self.statistics.get_country_debut(self.transfers)

        if transfer is None or transfer.country in told_countries:
            return None

        text = (_("A new country: %(country)s. %(user)s took %(song)s") if self.is_up
                else _("A new country: %(country)s. %(user)s gave you %(song)s"))
        return Story(text % {
            "country": bold(get_country_name(transfer.country)), "user": bold(transfer.username, 20),
            "song": bold(self.statistics.get_song_title(transfer.song, transfer.artist), 30)
        }, country=transfer.country, username=transfer.username, day=transfer.day)

    # Where it goes. Whoever took it is never named: "someone" #

    def _get_finds(self, own_country):
        """The two unusual ones of today. Not until all the tags are read, as what is unusual depends on all the
        others. An artist who is from there isn't unusual: that is a way back home."""

        if self.is_reading:
            return []

        finds = [
            find for find in get_unusual_finds(self.transfers, self.statistics.transfers, own_country)
            if find.artist not in self.places or self.places[find.artist].country != find.transfer.country
        ][:self.MAX_FINDS]
        first = self.today.toordinal()
        return [finds[(first + index) % len(finds)] for index in range(min(2, len(finds)))]

    @staticmethod
    def _format_amount(num_albums, num_songs):

        if num_albums:
            amount = ngettext("%(num)s album", "%(num)s albums", num_albums) % {"num": humanize(num_albums)}
        else:
            amount = ngettext("%(num)s song", "%(num)s songs", num_songs) % {"num": humanize(num_songs)}

        return keep_together(amount)

    def _tell_find(self, finds, index):

        if index >= len(finds):
            return None

        find = finds[index]

        country = find.transfer.country
        amount = self._format_amount(find.num_albums, find.num_songs)
        what = f"{bold(find.artist, 28)} ({find.genre})" if find.artist else bold(find.genre)
        place = self.places.get(find.artist)

        if self.is_up and place is not None and place.country != country:
            return Story(_("Departure: %(origin)s. Arrival: %(country)s. %(amount)s: %(music)s") % {
                "origin": bold(place.city or get_place_name(place)),
                "country": bold(get_country_name(country)), "amount": amount, "music": what
            }, country=country, username=find.transfer.username, day=find.transfer.day)

        text = (_("Destination: %(country)s. Someone took %(amount)s: %(music)s") if self.is_up
                else _("Sender: %(country)s. Someone gave you %(amount)s: %(music)s"))
        return Story(text % {
            "country": bold(get_country_name(country)), "amount": amount, "music": what
        }, country=country, username=find.transfer.username, day=find.transfer.day)

    def _get_artist_places(self):

        places = get_places()
        artists = {transfer.artist for transfer in self.transfers if transfer.artist is not None} if places else ()
        return {artist: places[fold_text(artist)] for artist in artists if fold_text(artist) in places}

    def _tell_homecoming(self, own_country):

        homecomings = get_homecomings(
            self.transfers, self.statistics.transfers,
            {artist: place.country for artist, place in self.places.items()}, own_country)

        if not homecomings:
            return None

        transfer, num_albums, num_songs = homecomings[self.today.toordinal() % len(homecomings)]
        genre = get_clear_genre(transfer.genre)
        music = bold(transfer.artist, 34)
        return Story(_("Back home: %(country)s. Someone took %(amount)s: %(music)s") % {
            "country": bold(get_country_name(transfer.country)),
            "amount": self._format_amount(num_albums, num_songs),
            "music": f"{music} ({genre})" if genre else music
        }, country=transfer.country, username=transfer.username, day=transfer.day)

    def _tell_artist_countries(self):
        """At least: only of some artists it's known where they are from."""

        countries = Counter(place.country for place in self.places.values())

        if len(countries) < self.MIN_ARTIST_COUNTRIES:
            return None

        text = (_("The artists they've taken are from at least %s") if self.is_up
                else _("The artists you've downloaded are from at least %s"))
        return Story(text % bold(format_countries(len(countries))), icon_name="sd-globe-symbolic",
                     countries=tuple(sorted(countries, key=lambda country: (-countries[country], country))))

    def _tell_farthest_country(self, farthest):

        if farthest is None or len(self.statistics.get_countries(self.transfers)) < self.MIN_COUNTRIES:
            return None

        country, distance = farthest

        if distance < MIN_KILOMETRES:
            return None

        text = (_("The farthest your music has gone: %(country)s, about %(distance)s away") if self.is_up
                else _("The farthest your downloads have come from: %(country)s, about %(distance)s away"))
        return Story(text % {"country": bold(get_country_name(country)), "distance": bold(format_distance(distance))},
                     country=country, note=_("Approximate distance between countries"))

    def _tell_total_distance(self, own_country):

        distance = get_total_distance(self.transfers, own_country) if own_country else 0
        num_laps = int(distance / EARTH_LAP)

        if num_laps < self.MIN_LAPS:
            return None

        laps = ngettext("%(num)s lap", "%(num)s laps", num_laps) % {"num": humanize(num_laps)}
        text = (_("Your music has travelled about %(distance)s: more than %(laps)s around the world") if self.is_up
                else _("Your downloads have travelled about %(distance)s: more than %(laps)s around the world"))
        return Story(text % {"distance": bold(format_distance(distance)), "laps": bold(keep_together(laps))},
                     icon_name="sd-globe-symbolic", note=_("One trip for each user and day"))

    def _tell_widest_genre(self):

        found = None if self.is_reading else get_widest_genre(self.transfers, self.MIN_GENRE_COUNTRIES)

        if found is None:
            return None

        genre, countries = found
        return Story(_("The genre that has reached most countries: %(genre)s, %(countries)s") % {
            "genre": bold(genre), "countries": bold(format_countries(len(countries)))
        }, icon_name="sd-music-note-symbolic", countries=tuple(countries))

    def _tell_trend(self):
        """What a country likes more than the others, once enough users have come from it."""

        trend = None if self.is_reading else get_trend(self.transfers)

        if trend is None:
            return None

        return Story(_("A trend: %(country)s. %(percent)s of the users took %(genre)s; elsewhere, %(others)s") % {
            "country": bold(get_country_name(trend.country)), "genre": bold(trend.name),
            "percent": bold(keep_together(format_percent(trend.num_fans, trend.num_users))),
            "others": keep_together(format_percent(trend.num_other_fans, trend.num_other_users))
        }, country=trend.country, note=format_users(trend.num_users))

    def _tell_same_day(self):

        farthest = self.statistics.get_farthest_song(self.transfers)
        found = self.statistics.get_same_day_song(
            self.transfers, skip_song=farthest[0].song if farthest is not None else None)

        if found is None:
            return None

        first, second = found
        return self._tell_song(_("%(user)s and %(other)s chose %(song)s on the same day") % {
            "user": bold(first.username, 16), "other": bold(second.username, 16),
            "song": bold(self.statistics.get_song_title(first.song, first.artist), 26)
        }, first, countries=(first.country, second.country), day=first.day)

    def _tell_night(self):

        transfers = self.statistics.get_night_transfers(self.transfers)
        num_users = len({transfer.username for transfer in transfers})

        if num_users < 2:
            return None

        files = bold(format_files(len(transfers)))

        if self.is_up:
            text = _("Between midnight and 6 in the morning, %(users)s took %(files)s from you") % {
                "users": bold(format_users(num_users)), "files": files}
        else:
            text = _("Between midnight and 6 in the morning, you downloaded %s") % files

        return Story(text, icon_name="sd-fl-clock-symbolic")

    def _tell_biggest_visit(self):

        username, transfers = self.statistics.get_biggest_visit(self.transfers)

        if len(transfers) < self.MIN_VISIT_FILES:
            return None

        num_artists = len({transfer.artist for transfer in transfers if transfer.artist is not None})
        values = {"user": bold(username, 26), "files": bold(format_files(len(transfers)))}

        if num_artists > 1:
            values["artists"] = ngettext("%(num)s artist", "%(num)s artists", num_artists) % {
                "num": humanize(num_artists)}
            text = (_("%(user)s took %(files)s in 24 hours (%(artists)s)") if self.is_up
                    else _("%(user)s gave you %(files)s in 24 hours (%(artists)s)"))
        else:
            text = (_("%(user)s took %(files)s in 24 hours") if self.is_up
                    else _("%(user)s gave you %(files)s in 24 hours"))

        return Story(text % values, username=username, day=transfers[-1].day)

    def _tell_oldest(self):
        """Not until all the tags are read: it would be changing."""

        count = None if self.is_reading else self.statistics.get_oldest_album(count_by(self.transfers, "album"))

        if count is None:
            return None

        album = self.statistics.albums[count.key]
        values = {"year": bold(album.year), "album": bold(album.title, 34)}

        if album.artist and len(album.title) + len(album.artist) <= 40:
            values["artist"] = album.artist
            text = (_("The oldest thing they've taken is from %(year)s: %(album)s (%(artist)s)") if self.is_up
                    else _("The oldest thing you've downloaded is from %(year)s: %(album)s (%(artist)s)"))
        else:
            text = (_("The oldest thing they've taken is from %(year)s: %(album)s") if self.is_up
                    else _("The oldest thing you've downloaded is from %(year)s: %(album)s"))

        return Story(text % values, album=(count.key, album), search=f"{album.artist} {album.title}".strip(),
                     folder_paths=album.folder_paths)

    def _tell_most_faithful(self):

        username, num_days = self.statistics.get_most_faithful(self.transfers)

        if num_days < self.MIN_DAYS:
            return None

        days = ngettext("%(num)s different day", "%(num)s different days", num_days) % {"num": humanize(num_days)}
        text = (_("%(user)s has come for music on %(days)s") if self.is_up
                else _("%(user)s has given you music on %(days)s"))
        return Story(text % {"user": bold(username, 26), "days": bold(days)}, username=username)

    def _tell_most_wanted(self):
        """The artist that most users came for, however many files each one took."""

        counts = [count for count in count_by(self.transfers, "artist") if count.key is not None]
        count = max(counts, key=lambda count: len(count.usernames), default=None)

        if count is None or len(count.usernames) < self.MIN_FANS:
            return None

        return Story(_("What they want most is %(artist)s: %(users)s have taken their songs") % {
            "artist": bold(count.key, 34), "users": bold(format_users(len(count.usernames)))
        }, icon_name="sd-music-note-symbolic")

    # How it looks #

    def fill(self, statistics, transfers, today, is_up, is_reading):
        """transfers: the ones of the period. is_reading: there are tags left to read."""

        self.statistics = statistics
        self.transfers = transfers
        self.today = today
        self.is_up = is_up
        self.is_reading = is_reading
        self.stories = self.get_stories()

    def _create_art(self, story, is_small=False):

        if story.album is not None:
            art = Cover(self.SMALL_ART_SIZE if is_small else self.ART_SIZE)
            add_css_class(art, "sd-small-cover")
            art.show_album(*story.album, self.covers)

        elif story.country is not None:
            art = Gtk.Image(icon_name=get_flag_icon_name(story.country))
            add_css_class(art, "sd-stats-large-flag")

        elif story.username is not None:
            avatar = PersonAvatar(story.username, size="small" if is_small else "normal")
            avatar.set_username(story.username)
            art = avatar.widget

        else:
            art = Gtk.Image(icon_name=story.icon_name)
            add_css_class(art, "sd-stats-tile")
            add_css_class(art, "sd-stats-story-icon")

        art.set_valign(Gtk.Align.CENTER)
        return art

    def _create_flags(self, countries):

        box = Gtk.Box(spacing=8)

        for country in countries[:self.MAX_FLAGS]:
            flag = Gtk.Image(icon_name=get_flag_icon_name(country), tooltip_text=get_country_name(country))
            add_css_class(flag, "sd-stats-story-flag")
            box.append(flag)

        if len(countries) > self.MAX_FLAGS:
            others = countries[self.MAX_FLAGS:]
            label = Gtk.Label(label=f"+{humanize(len(others))}",
                              tooltip_text="\n".join(get_country_name(country) for country in others))
            add_css_class(label, "sd-t2")
            add_css_class(label, "sd-small")
            box.append(label)

        return box

    def create_tile(self, story, on_click, click_text):
        """A small one with a click of its own, or without any."""

        details = (story.note, self._format_day(story.day), click_text if on_click is not None else None)
        tooltip = " · ".join(text for text in details if text)
        return create_strip_tile(self._create_content(story, is_small=True), on_click, tooltip or None)

    def _create_content(self, story, is_small=False):

        content = Gtk.Box(spacing=12)
        content.append(self._create_art(story, is_small))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER, hexpand=True)
        label = Gtk.Label(
            label=get_markup(story.text), use_markup=True, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
            natural_wrap_mode=Gtk.NaturalWrapMode.NONE, lines=2 if story.countries else 3,
            ellipsize=Pango.EllipsizeMode.END)
        add_css_class(label, "sd-stats-story")
        texts.append(full_text_when_cut(label))

        if story.countries:
            texts.append(self._create_flags(story.countries))

        content.append(texts)

        if story.username is not None and not story.folder_paths:
            self._add_ban_mark(content, story.username)

        return content

    def _create_tile(self, story, has_click=True):

        own_profile = self.own_profile
        on_click = click_text = None

        if not has_click:
            pass
        elif story.folder_paths:
            on_click, click_text = lambda: own_profile.show_folder(story.folder_paths), _("Open the folder")
        elif story.username is not None:
            on_click, click_text = lambda: own_profile.show_user(story.username), _("Open their profile")

        tooltip = " · ".join(text for text in (story.note, self._format_day(story.day), click_text) if text)
        tile = create_strip_tile(self._create_content(story), on_click, tooltip or None)

        if on_click is not None:
            add_context_click(tile, lambda pos_x, pos_y: self._popup_menu(tile, story, pos_x, pos_y))

        return tile

    def _add_ban_mark(self, content, username):
        """The ⊘ if they are banned."""

        from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel

        mark = Gtk.Image(icon_name="sd-prohibited-symbolic", valign=Gtk.Align.CENTER)
        mark.sd_username = username
        add_css_class(mark, "sd-banned-mark")
        update_banned_mark(mark, username)
        content.append(mark)
        self._keep_ban_mark(mark)

    def _keep_ban_mark(self, mark):
        """For your profile to change it in place."""
        raise NotImplementedError

    def _popup_menu(self, tile, story, pos_x, pos_y):

        own_profile = self.own_profile

        if story.folder_paths:
            popup_menu_at(tile, own_profile.create_item_menu(story.search), pos_x, pos_y)
        else:
            popup_person_menu(own_profile.users_view.window.application, tile, story.username, pos_x, pos_y)

        return True

    def _format_day(self, day, is_short=False):
        """"November 30", or with its year when it was another one."""

        if day is None:
            return ""

        moment = date.fromordinal(day)

        if moment.year != self.today.year:
            return format_month(moment.year * 12 + moment.month - 1)

        return format_short_day(day) if is_short else format_long_day_month(moment.day, moment.month - 1)


class StoryStrip(Stories):
    """Side by side, in Statistics. While the page is about a country, what is told is about it."""

    MIN_TILE_WIDTH = 340

    def __init__(self, own_profile, covers):

        super().__init__(own_profile, covers)
        self.country = None
        self.strip = FactStrip(self.MIN_TILE_WIDTH)
        self._ban_marks = []

        self.more_button = Gtk.Button(
            icon_name="view-refresh-symbolic", tooltip_text=_("Show others"), visible=False)
        self.more_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Show others")])
        add_css_class(self.more_button, "flat")
        add_css_class(self.more_button, "sd-pane-icon-button")
        self.more_button.connect("clicked", self._on_more)

    def fill(self, statistics, transfers, today, is_up, is_reading):

        super().fill(statistics, transfers, today, is_up, is_reading)
        self._show()

    @property
    def has_content(self):
        return bool(self.stories or self.country is not None)

    def set_country(self, country):
        """Of others' downloads, or None for the stories of the day."""

        if country == self.country:
            return

        self.country = country

        if self.statistics is not None:
            self._show()

    # About a country #

    def _get_country_facts(self):
        """Up to three: what sets it apart comes first, and the distance only fills the room that is left."""

        facts = []

        if self.is_reading:
            facts.append(Fact("sd-music-note-symbolic", _("What sets them apart"), "…",
                              _("Reading the tags of the files…")))
        else:
            for caption, icon_name, by_artist in (
                (_("More than in other countries"), "sd-music-note-symbolic", False),
                (_("The artist that sets them apart"), "sd-fl-album-symbolic", True)
            ):
                trend = get_trend(self.transfers, self.country, by_artist)

                if trend is not None:
                    facts.append(Fact(icon_name, caption, trend.name, _(
                        "%(percent)s of the users; elsewhere, %(others)s") % {
                            "percent": format_percent(trend.num_fans, trend.num_users),
                            "others": format_percent(trend.num_other_fans, trend.num_other_users)}))

            if not facts:
                facts.append(self._get_no_trend_fact())

        debut = min((transfer for transfer in self.statistics.transfers if transfer.country == self.country),
                    key=lambda transfer: transfer.moment, default=None)

        if debut is not None:
            text = " · ".join(text for text in (debut.username, debut.artist) if text)
            facts.append(Fact(
                "sd-fl-calendar-star-symbolic", _("The first time"), self._format_day(debut.day), text,
                lambda: self.own_profile.show_user(debut.username), _("Open their profile"),
                short=(self._format_day(debut.day, is_short=True), text)))

        if len(facts) < self.NUM_SHOWN:
            own_country = get_user_country(core.users.login_username) if core.users is not None else None
            distance = get_distance(own_country, self.country) if own_country else None

            if distance:
                facts.append(Fact("sd-globe-symbolic", _("Distance from you"), format_distance(distance),
                                  _("Approximate distance between countries")))

        return facts

    def _get_no_trend_fact(self):

        caption = _("What sets them apart")
        num_users, num_others = count_users(self.transfers, self.country)

        for num_known, text in (
            (num_users, _("Users so far: %(num)s of %(minimum)s")),
            (num_others, _("Users from other countries: %(num)s of %(minimum)s"))
        ):
            if num_known < MIN_TREND_USERS:
                return Fact("sd-music-note-symbolic", caption, _("Too early to tell"), text % {
                    "num": humanize(num_known), "minimum": humanize(MIN_TREND_USERS)},
                    tooltip=_("With so few users, it could be by chance"), is_note=True)

        return Fact("sd-music-note-symbolic", caption, _("Nothing in particular"),
                    _("They take the same as the others"), is_note=True)

    def _show(self):

        self.more_button.set_visible(self.country is None and len(self.stories) > self.NUM_SHOWN)

        marks = self.own_profile.stats_ban_marks

        for mark in self._ban_marks:
            marks.remove(mark)

        self._ban_marks = []

        if self.country is not None:
            self.strip.set_facts([FactStrip.create_tile(fact) for fact in self._get_country_facts()])
        else:
            self.strip.set_facts([self._create_tile(story) for story in self.shown])

    def _keep_ban_mark(self, mark):
        self._ban_marks.append(mark)
        self.own_profile.stats_ban_marks.append(mark)

    def _on_more(self, *_args):

        self._num_turns += 1
        self._show()
        fade_in(self.strip, ("statistics", "stories", self._num_turns))


class StoryList(Stories):
    """One under the other, on your profile: as many of the three of today as there's room for."""

    ROW_HEIGHT = 52

    def __init__(self, own_profile, covers, has_click=True):

        super().__init__(own_profile, covers)
        self.has_click = has_click
        self.num_rows = 0
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self.widget, "sd-story-list")
        self.title = Gtk.Label(xalign=0)

        for css_class in ("sd-story-list-title", "sd-t2", "sd-small"):
            add_css_class(self.title, css_class)

        self.widget.append(self.title)

    def show_more(self):
        """False when there are no more for today."""

        if self.num_rows >= len(self.shown):
            return False

        self.widget.append(self._create_tile(self.shown[self.num_rows], self.has_click))
        self.num_rows += 1
        self.widget.set_visible(True)
        self.title.set_label(ngettext("Today's fun fact", "Today's fun facts", self.num_rows))
        return True

    def _keep_ban_mark(self, mark):
        self.own_profile.keep_ban_sign(mark)
