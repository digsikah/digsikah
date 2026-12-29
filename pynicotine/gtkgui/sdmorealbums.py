# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""On the page of an artist of yours, the albums by them that you don't have and others share. The artist is searched
for once, in the background, when you stay on the page; a click on one of the albums is a search like any other. When
there's nothing to show, the box isn't there. What was found is kept, to show it at once the next time. With the
pictures of artists on, each album has its cover too, if it's found (sdmissingcovers)."""

import threading
import time

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine import sdmissingcovers
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import limit_lines
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdlinebreaks import NO_BREAK_SPACE
from pynicotine.gtkgui.widgets.sdlinebreaks import SHORT_WORD_NUMBER
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdmissing import get_name_key
from pynicotine.sdmissing import get_search_text
from pynicotine.sdmissing import get_title_key
from pynicotine.sdmissing import keep_albums
from pynicotine.sdmissing import pick_missing
from pynicotine.sdmissing import read_kept_albums
from pynicotine.search import SearchMode

START_WAIT_MS = 800       # you're looking at the page, not passing by
EARLY_LOOK = 3            # seconds, if many have answered already
MIN_EARLY_ANSWERS = 30    # people: with fewer, other albums would come soon
FIRST_LOOK = 5            # the first answers
LAST_LOOK = 20            # almost all of them
SEARCH_AGAIN_AFTER = 600  # nothing found: others will be connected later
MAX_ANSWERS = 100         # people; with these, the albums most of them have are clear
MAX_ALBUMS = 6
COVER_SIZE = 48           # as the loose songs of the same page
MAX_TITLE_LINES = 3


def create_two_lines(title, details, after_title=None):
    """Without details, the title alone in the middle. Up to the end of the row, or with after_title only as wide as
    they are, and it follows the title in its line."""

    is_filling = after_title is None
    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=is_filling, valign=Gtk.Align.CENTER)

    for text, css_classes in ((title, ("sd-body",)), (details, ("sd-t2", "sd-small"))):
        if not text:
            # An album without a year: its name alone, centered
            continue

        label = full_text_when_cut(new_label(text, css_classes=css_classes, hexpand=is_filling))

        if is_filling:
            label.set_max_width_chars(1)

        label.set_visible(bool(text))

        if after_title is not None and text is title:
            line = Gtk.Box(spacing=8)
            line.append(label)
            line.append(after_title)
            texts.append(line)
        else:
            texts.append(label)

    return texts


class ArtistSearch:
    """One search for an artist. callback() each time there may be more albums."""

    def __init__(self, artist, own_albums, callback):

        self.artist = artist
        self.own_albums = own_albums
        self.callback = callback
        self.albums = []
        self.answers = {}
        self.started_at = time.monotonic()
        self.timer_ids = {}
        self.num_looks = 0
        self.token = core.search.do_hidden_search(get_search_text(artist))

        if self.token is not None:
            for seconds in (EARLY_LOOK, FIRST_LOOK, LAST_LOOK):
                self.timer_ids[seconds] = GLib.timeout_add_seconds(seconds, self._on_time, seconds)

    def is_finished(self):
        return self.token is None

    def is_old(self):
        """It can be repeated: it found nothing and some time has passed."""
        return self.is_finished() and not self.albums and (
            time.monotonic() - self.started_at > SEARCH_AGAIN_AFTER)

    def add_answer(self, msg):

        if msg.username == core.users.login_username or self.is_finished():
            return

        # Only what can be downloaded: without the locked files
        self.answers.setdefault(msg.username, []).extend(file_data.path for file_data in msg.public_files)

        if len(self.answers) >= MAX_ANSWERS:
            self._look()
            self.stop()

    def _on_time(self, seconds):

        del self.timer_ids[seconds]

        if (seconds == LAST_LOOK or (seconds == FIRST_LOOK and not self.num_looks)
                or (len(self.answers) >= MIN_EARLY_ANSWERS and not self.num_looks)):
            self._look()

        if not self.timer_ids:
            self.stop()

        return GLib.SOURCE_REMOVE

    def _look(self):

        self.num_looks += 1
        answers = {username: list(file_paths) for username, file_paths in self.answers.items()}

        def look(number):
            albums = pick_missing(answers, self.artist, self.own_albums, MAX_ALBUMS)
            call_from_thread(self._on_albums, number, albums)

        threading.Thread(target=look, args=(self.num_looks,), name="DigsikahMoreAlbums", daemon=True).start()

    def _on_albums(self, number, albums):

        if number == self.num_looks and (albums != self.albums or self.is_finished()):
            self.albums = albums
            self.callback()

    def stop(self):

        for timer_id in self.timer_ids.values():
            GLib.source_remove(timer_id)

        self.timer_ids.clear()
        self.answers.clear()

        if self.token is not None:
            core.search.remove_hidden_search(self.token)
            self.token = None


class MoreAlbums:
    """page: the widget of the page it's in; get_own_albums(artist): [(title, file paths)] of the albums you have by
    them."""

    def __init__(self, own_profile, page, get_own_albums):

        self.own_profile = own_profile
        self.get_own_albums = get_own_albums
        self.artist = None
        self._searches = {}  # artist key: ArtistSearch, until you close the program
        self._kept_albums = []  # of the last time
        self._is_kept_recent = False
        self._shown = None
        self._has_covers = False
        self._cover_boxes = {}      # album: Cover
        self._missing_covers = None
        self._start_timer_id = None

        self.widget = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.CROSSFADE, visible=False)
        motion = Gtk.EventControllerMotion()
        motion.connect("leave", lambda *_args: self._update())
        self._motion = motion
        self.widget.add_controller(motion)
        page.connect("map", lambda *_args: self._wait_to_start())
        page.connect("unmap", lambda *_args: self._cancel_start())
        self._page = page

        for event_name, callback in (
            ("hidden-search-response", self._on_answer),
            ("server-disconnect", self._on_disconnect),
        ):
            events.connect(event_name, callback)

    def show_artist(self, artist):
        if artist != self.artist:
            self.artist = artist
            self._cancel_start()
            self._shown = None
            self._cover_boxes = {}
            self.widget.set_child(None)
            self.widget.set_visible(False)
            self._kept_albums, self._is_kept_recent = read_kept_albums(artist)

        self._update()
        self._wait_to_start()

    def _wait_to_start(self):

        if self.artist is None or self._start_timer_id is not None or not self._page.get_mapped():
            return

        self._start_timer_id = GLib.timeout_add(START_WAIT_MS, self._start)

    def _cancel_start(self):

        if self._start_timer_id is not None:
            GLib.source_remove(self._start_timer_id)
            self._start_timer_id = None

    def _start(self):

        self._start_timer_id = None
        artist = self.artist
        key = get_name_key(artist)

        if not key:
            return GLib.SOURCE_REMOVE

        own_albums = self.get_own_albums(artist)
        search = self._searches.get(key)

        if search.is_old() if search is not None else not self._is_kept_recent:
            search = ArtistSearch(artist, own_albums, lambda: self._on_search_changed(key))

            if not search.is_finished():
                self._searches[key] = search

        if (search is not None and not search.is_finished()) or self._shown:
            # Meanwhile, their covers
            self._prepare_covers(artist, own_albums)

        return GLib.SOURCE_REMOVE

    def _on_search_changed(self, key):

        search = self._searches.get(key)

        if search is not None and search.is_finished() and search.albums:
            keep_albums(search.artist, search.albums)

        self._update()

    def _on_answer(self, msg):

        for search in self._searches.values():
            if search.token == msg.token:
                search.add_answer(msg)
                break

    def _on_disconnect(self, *_args):
        """What was found stays; a search cut short is done again another time."""

        for key, search in list(self._searches.items()):
            if not search.is_finished():
                search.stop()

                if not search.albums:
                    del self._searches[key]

    def _update(self):

        search = self._searches.get(get_name_key(self.artist)) if self.artist is not None else None
        albums = self._kept_albums

        if search is not None and search.albums and (search.is_finished() or not albums):
            # In front of those of the last time, only when everyone has answered
            albums = search.albums

        if albums:
            # Without the ones you've got since then
            own_keys = {get_title_key(title) for title, _file_paths in self.get_own_albums(self.artist)}
            albums = [album for album in albums if get_title_key(album.title) not in own_keys]

        if albums == (self._shown or []) and (not albums or self._has_covers == sdmissingcovers.is_enabled()):
            return

        if self._shown is not None and self._motion.contains_pointer():
            # The rows don't move under the pointer: when it leaves
            return

        self._shown = albums

        if albums:
            self._fill(albums)
        else:
            self.widget.set_visible(False)

    def _fill(self, albums):

        self._has_covers = sdmissingcovers.is_enabled()
        self._cover_boxes = {}
        box = self.own_profile.create_dash_box(_("Albums you don't have"))
        # As the loose songs
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=8, margin_end=8, margin_top=12,
                       margin_bottom=12)
        box.append(rows)

        for album in albums:
            rows.append(self._create_row(album))

        self.widget.set_child(box)
        self.widget.set_visible(True)
        self.widget.set_reveal_child(True)
        self._show_covers()

    def _create_row(self, album):

        row = Gtk.Box(spacing=12)

        if self._has_covers:
            cover = self._cover_boxes[album] = Cover(COVER_SIZE)
            cover.set_valign(Gtk.Align.CENTER)
            row.append(cover)

        # What a click does, when you're about to: always in sight, it took its room from the name
        hint = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
        hint.append(Gtk.Image(icon_name="sd-search-symbolic"))
        add_css_class(hint, "sd-row-hint")

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        title = SHORT_WORD_NUMBER.sub(r"\1" + NO_BREAK_SPACE, album.title)
        title_label = limit_lines(new_label(title, css_classes=("sd-body",), hexpand=True), MAX_TITLE_LINES)
        title_label.set_max_width_chars(1)
        texts.append(title_label)
        row.append(texts)

        if album.year:
            # Not how many have it: they're only the ones who answered in a few seconds, and it reads as a total
            line = Gtk.Box(spacing=8)
            line.append(new_label(album.year, css_classes=("sd-t2", "sd-small"), hexpand=True))
            hint.append(new_label(_("Search"), css_classes=("sd-small",), ellipsize=False))
            line.append(hint)
            texts.append(line)
        else:
            # The magnifier alone, beside the name
            row.append(hint)

        button = Gtk.Button(child=row)

        for css_class in ("flat", "sd-song-tile"):
            add_css_class(button, css_class)

        set_name(button, _("Search for “%s”") % album.title)
        button.connect("clicked", self._on_album_clicked, album.title)
        return button

    def _prepare_covers(self, artist, own_albums):

        if (missing_covers := self._get_missing_covers()) is not None:
            missing_covers.prepare(artist, [title for title, _file_paths in own_albums])
            self._show_covers()

    def _get_missing_covers(self):

        if self._missing_covers is None and core.covers is not None:
            self._missing_covers = sdmissingcovers.MissingCovers(core.covers, lambda: self._show_covers(is_new=True))

        return self._missing_covers if sdmissingcovers.is_enabled() else None

    def _show_covers(self, is_new=False):
        """Those that are here already, each in its place. is_new: they've just come."""

        missing_covers = self._get_missing_covers()

        if self.artist is None or missing_covers is None:
            return

        for album, cover in self._cover_boxes.items():
            if cover.key is not None:
                continue

            image = missing_covers.get_cover(self.artist, album)

            if image is None:
                continue

            try:
                texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(image))
            except GLib.Error:
                # Damaged: the icon stays
                continue

            cover.show_texture((self.artist, album), texture, is_new)

    def _on_album_clicked(self, _button, title):
        core.search.do_search(get_search_text(f"{self.artist} {title}"), SearchMode.GLOBAL)
