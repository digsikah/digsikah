# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The first page of Discover: the albums you don't have by artists you do. A card for each artist, with the cover of an
album of yours; a click opens everything you don't have by the artist, or one of the albums, with its songs and who has
it. They come from the lists of shared files of the users most like you, asked for one at a time."""

import threading
import time

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.sdcollectionpage import format_duration
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.sdplayer import format_time
from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdnote import show_download_note
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.sdmissing import FoundAlbums
from pynicotine.sdmissing import arrange_albums
from pynicotine.sdmissing import find_albums
from pynicotine.sdmissing import get_name_key
from pynicotine.sdmissing import get_title_key
from pynicotine.sdmissing import rank_sources
from pynicotine.sdowned import OWNED
from pynicotine.sdsimilar import split_joint_artists
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdstats import get_song_title
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_size
from pynicotine.utils import human_speed
from pynicotine.utils import humanize

HOME, ARTIST, ALBUM, PEOPLE = "home", "artist", "album", "people"
PEOPLE_PER_ROUND = 10     # lists asked for each time you look
LIST_TIMEOUT = 60         # seconds waiting for each one
STEP_SECONDS = 2
FIRST_WAIT = 20           # seconds for the first searches to say who is most like you
MAX_ARTISTS = 60          # cards
MAX_CARD_ALBUMS = 3
MAX_SOURCES = 8           # users shown in an album
CARD_COVER_SIZE = 152
GAP = 12
MARGIN = 16
THREE_COLUMNS_FROM = 1140
TWO_COLUMNS_FROM = 756
TASTES_WIDTH = 316        # the box that asks for a few artists


class OwnMusic:
    """What you have, to know what you don't: your artists, and the titles of your albums by each one."""

    def __init__(self):

        self.artists = {}   # artist key: name
        self.albums = {}    # artist key: how many albums of theirs you have
        self.titles = {}    # artist key: {title keys}
        self.covers = {}    # artist key: the item whose cover shows, an album before a loose song
        self.is_reading = False
        self._read_from = None

    def read(self, on_read):
        """on_read: called when the tags, which may still be being read, are."""

        from pynicotine.gtkgui.sdprofile import get_collection_summary  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdprofile import collection_pending  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdprofile import get_own_top_artists  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdprofile import own_artists_pending  # pylint: disable=import-outside-toplevel

        top_artists = [artist for artist, _count in get_own_top_artists(None, on_read)]
        found = (get_collection_summary(on_read) or {}).get("items")
        likes = config.sections["interests"]["likes"]
        self.is_reading = found is None and collection_pending() or own_artists_pending()
        read_from = (id(found), len(top_artists), tuple(likes))

        if read_from == self._read_from:
            return

        self._read_from = read_from
        names = config.sections["souldigger"]["likes_names"]
        self.artists = {get_name_key(name): name for name in (
            *(names.get(like, like) for like in likes), *split_joint_artists(top_artists))}
        self.artists.pop("", None)
        self.albums, self.titles, self.covers = {}, {}, {}
        albums, songs = found or ((), ())

        for item in albums:
            if item.is_compilation or not item.artist:
                continue

            for artist in {item.artist, *item.artist.split(", ")}:
                key = get_name_key(artist)
                self.albums[key] = self.albums.get(key, 0) + 1
                self.titles.setdefault(key, set()).add(get_title_key(item.title))

                if key not in self.covers or (item.year or 0) > (self.covers[key].year or 0):
                    self.covers[key] = item

        for item in songs:
            for artist in {item.artist, *item.artist.split(", ")}:
                self.covers.setdefault(get_name_key(artist), item)


class AlbumFinder:
    """Asks the users most like you for their list, one at a time, and keeps the albums by your artists in it. page:
    Discover, which knows who shares your artists and who is connected."""

    def __init__(self, page, own_music, on_change):

        self.page = page
        self.own_music = own_music
        self.on_change = on_change
        self.found = FoundAlbums()
        self.found.load()
        self.is_working = False
        self.num_asked = 0
        self._failed = set()       # in this round
        self._reading = set()      # their list is being looked at, in a thread
        self._pending = None       # whose list is coming
        self._pending_since = 0
        self._started_at = 0
        self._timer_id = None
        events.connect("shared-file-list-response", self._on_list)
        events.connect("shared-file-list-failed", self._on_list_failed)

    def start(self):

        self.num_asked = 0
        self._failed.clear()
        self._started_at = time.monotonic()
        self.is_working = True

        if self._timer_id is None:
            self._timer_id = GLib.timeout_add_seconds(STEP_SECONDS, self._on_step)

    def stop(self):

        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None

        self._pending = None
        self.is_working = bool(self._reading)

    def _get_next(self):

        points = self.page.similar_people.get_points()

        for username in sorted(points, key=points.get, reverse=True):
            if (username not in self._failed and not self.found.was_looked_at(username)
                    and self.page.is_connected(username) and username != core.users.login_username
                    and not core.network_filter.is_user_banned(username)):
                return username

        return None

    def _on_step(self):

        if self._pending is not None:
            if time.monotonic() - self._pending_since < LIST_TIMEOUT:
                return True

            self._failed.add(self._pending)
            self._pending = None

        is_searching = self.page.is_searching()

        if is_searching and time.monotonic() - self._started_at < FIRST_WAIT:
            return True

        username = self._get_next() if self.num_asked < PEOPLE_PER_ROUND else None

        if username is not None:
            self.num_asked += 1
            self._pending = username
            self._pending_since = time.monotonic()
            core.userbrowse.request_user_shares(username)
            return True

        if self.num_asked < PEOPLE_PER_ROUND and is_searching:
            # Someone else may answer
            return True

        self._timer_id = None
        self.stop()
        self.on_change()
        return False

    def _on_list(self, msg):

        if msg.username == self._pending:
            self._pending = None
            self.look_at(msg.username, msg.public_folders)

    def _on_list_failed(self, username, *_args, **_kwargs):

        if username == self._pending:
            self._failed.add(username)
            self._pending = None

    def look_at(self, username, folders):
        """Also the list of someone you open in Discover, which is already here."""

        own_artists = dict(self.own_music.artists)

        if not own_artists or username in self._reading:
            return

        folders = list(folders)
        self._reading.add(username)

        def read():

            albums = None

            try:
                albums = find_albums(folders, own_artists)
            finally:
                call_from_thread(self._on_read, username, albums)

        threading.Thread(target=read, name="DigsikahAlbums", daemon=True).start()

    def _on_read(self, username, albums):

        self._reading.discard(username)
        self.is_working = self._timer_id is not None or bool(self._reading)

        if albums is not None:
            self.found.add(username, albums)
            self.found.save()

        self.on_change()


class ArtistCard(Gtk.Box):
    """An artist of yours: the cover of an album you have and the latest ones you don't."""

    __gtype_name__ = "DigsikahArtistCard"

    def __init__(self, view, artist):

        super().__init__(hexpand=True, overflow=Gtk.Overflow.HIDDEN)
        add_css_class(self, "sd-artist-card")

        cover = Cover(CARD_COVER_SIZE)
        view.show_cover(cover, artist)
        self.cover_button = Gtk.Button(child=cover)
        add_css_class(self.cover_button, "sd-dash-album")
        self.cover_button.set_focusable(False)  # the name does the same
        self.cover_button.connect("clicked", lambda *_args: view.open(ARTIST, artist.key))
        self.append(self.cover_button)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        add_css_class(texts, "sd-artist-card-texts")
        self.append(texts)

        lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        for text, css_class in ((artist.name, "sd-body-strong"), (view.get_counts_text(artist), "sd-t2")):
            label = full_text_when_cut(new_label(text, css_classes=(css_class,), hexpand=True))
            label.set_max_width_chars(1)
            lines.append(label)

        name_button = Gtk.Button(child=lines)
        add_css_class(name_button, "sd-artist-card-row")
        add_css_class(name_button, "sd-artist-card-name")
        set_name(name_button, f"{artist.name}, {view.get_counts_text(artist)}")
        name_button.connect("clicked", lambda *_args: view.open(ARTIST, artist.key))
        texts.append(name_button)

        for album in artist.albums[:MAX_CARD_ALBUMS]:
            row = Gtk.Box(spacing=8)
            title = full_text_when_cut(new_label(album.title, hexpand=True))
            title.set_max_width_chars(1)
            row.append(title)
            row.append(new_label(album.year, css_classes=("sd-t2",), ellipsize=False))
            button = Gtk.Button(child=row)
            add_css_class(button, "sd-artist-card-row")
            set_name(button, " ".join(text for text in (album.title, album.year) if text))
            button.connect("clicked", lambda _button, key: view.open(ALBUM, key), album.key)
            texts.append(button)


class AlbumsView:
    """page: Discover. on_people(): opens the users the albums come from."""

    def __init__(self, page):

        self.page = page
        self.window = page.window
        self.own_profile = page.window.sd_users.own_profile
        self.own_music = OwnMusic()
        self.covers = CoverLoader(max_covers=2 * MAX_ARTISTS)
        self.finder = AlbumFinder(page, self.own_music, self.queue_refresh)
        self.artists = []
        self.albums = {}            # album key: MissingAlbum
        self.level = HOME
        self.key = None             # of the artist or the album that is open
        self.is_stacked = False
        self.num_columns = 3
        self._cards = {}            # artist key: (what it shows, card)
        self._placed = []           # artist keys, in the order of the grid
        self._placed_columns = 0
        self._speeds = {}           # username: bytes per second
        self._asked = set()         # whose slots and speed were asked for since you connected
        self._refresh_timer_id = None
        self._ranked = ()

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        add_css_class(self.widget, "sd-card")
        self.header, title = sdlayout.card_header(self.widget, None)
        add_css_class(self.header, "sd-template-header")
        title.set_visible(False)
        self.header.prepend(self.window.sd_users.create_title_views("discover").widget)
        self.header.append(Gtk.Box(hexpand=True))
        self.controls = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        self.header.append(self.controls)

        self.stack = Gtk.Stack(vexpand=True)
        self.widget.append(self.stack)
        self.state = StateView("sd-sparkle-symbolic")
        self.stack.add_named(self._build_home(), HOME)
        self.contents = {}
        self.scrolled = {}

        for level in (ARTIST, ALBUM):
            content = self.contents[level] = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP,
                                                     margin_top=MARGIN, margin_bottom=MARGIN, margin_start=MARGIN,
                                                     margin_end=MARGIN)
            self.scrolled[level] = Gtk.ScrolledWindow(
                child=Clamp(AdaptiveWidth(content, 480, self._on_detail_width),
                            self.own_profile.CONTENT_WIDTH + 2 * MARGIN),
                hscrollbar_policy=Gtk.PolicyType.NEVER)
            self.stack.add_named(self.scrolled[level], level)

        for event_name, callback in (
            ("user-info-response", self._on_source_info),
            ("user-stats", self._on_source_stats),
            ("user-status", self._on_source_status),
            ("server-disconnect", self._on_disconnect),
            ("souldigger-download-finished", self.queue_refresh)
        ):
            events.connect(event_name, callback)

    # What there is #

    def refresh(self, is_entering=False):
        """is_entering: the artists go in order again; while you look at them, the new ones go after the others."""

        self.own_music.read(self.queue_refresh)
        people = {username: albums for username, albums in self.finder.found.people.items()
                  if albums and self.page.is_in_countries(username)
                  and not core.network_filter.is_user_banned(username)}
        self.artists = []

        for artist in arrange_albums(people, self.own_music.titles):
            # What you downloaded and what has other names in your folders is told by its songs
            albums = [album for album in artist.albums if not self._has_most_songs(album)]

            if albums and artist.key in self.own_music.artists:
                self.artists.append(artist._replace(albums=albums, name=self.own_music.artists[artist.key]))

        self.albums = {album.key: album for artist in self.artists for album in artist.albums}
        self.num_people = len(people)

        if not is_entering:
            places = {key: index for index, key in enumerate(self._placed)}
            self.artists.sort(key=lambda artist: places.get(artist.key, len(places)))

        self._fill_home()

        if self.level in {ARTIST, ALBUM}:
            self._fill_detail()

    def queue_refresh(self, *_args):

        if self._refresh_timer_id is None:
            self._refresh_timer_id = GLib.timeout_add(500, self._refresh_now)

    def _refresh_now(self):

        self._refresh_timer_id = None

        if self.widget.get_mapped():
            self.refresh()

        return GLib.SOURCE_REMOVE

    @staticmethod
    def _has_most_songs(album):

        if core.ownedfiles is None:
            return False

        songs = next(iter(album.sources.values())).songs
        num_owned = sum(core.ownedfiles.check(song.name, song.size, song.attributes) == OWNED for song in songs)
        return num_owned > len(songs) / 2

    def get_counts_text(self, artist):

        num_own = self.own_music.albums.get(artist.key, 0)
        num_missing = len(artist.albums)
        missing_text = ngettext("%(num)s you don't have", "%(num)s you don't have", num_missing) % {
            "num": humanize(num_missing)}

        if not num_own:
            return missing_text

        own_text = ngettext("You have %(num)s album", "You have %(num)s albums", num_own) % {"num": humanize(num_own)}
        return f"{own_text} · {missing_text}"

    def show_cover(self, cover, artist):

        item = self.own_music.covers.get(artist.key)
        cover.set_initial(artist.name)

        if item is not None:
            cover.show_album(item.key, item, self.covers)

    # The artists #

    def _build_home(self):

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=MARGIN, margin_bottom=MARGIN,
                          margin_start=MARGIN, margin_end=MARGIN)
        self.tastes_place = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(Clamp(self.tastes_place, TASTES_WIDTH))

        self.title_row = Gtk.Box(spacing=12, margin_bottom=12)
        title = full_text_when_cut(new_label(
            _("More by the artists you have"), css_classes=("sd-subtitle",), hexpand=True))
        self.title_row.append(title)
        self.looking_label = new_label(_("Still looking…"), css_classes=("sd-t2",), ellipsize=False)
        self.title_row.append(self.looking_label)
        self.people_link = self.own_profile.create_link("", lambda: self.open(PEOPLE))
        self.people_link.set_valign(Gtk.Align.CENTER)
        self.title_row.append(self.people_link)
        content.append(self.title_row)

        self.grid = Gtk.Grid(column_homogeneous=True, column_spacing=GAP, row_spacing=GAP)
        content.append(self.grid)
        content.append(self.state.widget)
        return Gtk.ScrolledWindow(
            child=Clamp(AdaptiveWidth(content, 480, self._on_home_width),
                        self.own_profile.WIDE_CONTENT_WIDTH + 2 * MARGIN),
            hscrollbar_policy=Gtk.PolicyType.NEVER)

    def _on_home_width(self, width):

        width = width / get_ui_scale()
        num_columns = 3 if width >= THREE_COLUMNS_FROM else 2 if width >= TWO_COLUMNS_FROM else 1

        if num_columns != self.num_columns:
            self.num_columns = num_columns
            self._place_cards()

        return GLib.SOURCE_REMOVE

    def _fill_home(self):

        has_artists = bool(self.artists)
        self.title_row.set_visible(has_artists)
        self.grid.set_visible(has_artists)
        self.state.widget.set_visible(not has_artists)
        self.looking_label.set_visible(self.finder.is_working and core.users.login_status != UserStatus.OFFLINE)
        self.people_link.get_child().get_first_child().set_label(ngettext(
            "Found in the folders of %s user like you", "Found in the folders of %s users like you",
            self.num_people) % humanize(self.num_people))
        self._place_cards()

        if not has_artists:
            self._fill_state()

    def _place_cards(self):
        """Only the ones that change are built again, so what you're pointing at stays."""

        keys = [artist.key for artist in self.artists[:MAX_ARTISTS]]
        is_same_place = self._placed_columns == self.num_columns
        cards = {}

        for index, artist in enumerate(self.artists[:MAX_ARTISTS]):
            cover_item = self.own_music.covers.get(artist.key)
            shown = (artist.name, self.get_counts_text(artist), cover_item.key if cover_item is not None else None,
                     [(album.key, album.title, album.year) for album in artist.albums[:MAX_CARD_ALBUMS]])
            old_shown, card = self._cards.get(artist.key, (None, None))

            if (old_shown == shown and is_same_place and index < len(self._placed)
                    and self._placed[index] == artist.key):
                cards[artist.key] = (shown, card)
                continue

            if card is not None and card.get_parent() is self.grid:
                self.grid.remove(card)

            if old_shown != shown:
                card = ArtistCard(self, artist)

            cards[artist.key] = (shown, card)
            self.grid.attach(card, index % self.num_columns, index // self.num_columns, 1, 1)

        for key, (_shown, card) in self._cards.items():
            if key not in cards and card.get_parent() is self.grid:
                self.grid.remove(card)

        self._cards = cards
        self._placed = keys
        self._placed_columns = self.num_columns

    def _fill_state(self):

        if not self.own_music.artists:
            if self.own_music.is_reading:
                self.state.show_waiting(_("Reading your music…"), _("To know which artists you have."))
                return

            # The box above asks for a few artists
            self.state.widget.set_visible(not self.page.lacks_tastes())
            self.state.show_empty(
                _("No artists yet"), _("Share your music, or add a few artists you like, and we'll look for their "
                                       "albums."), "sd-sparkle-symbolic")

        elif core.users.login_status == UserStatus.OFFLINE:
            self.state.show_empty(_("You're not connected"),
                                  _("When you're connected, you'll see here albums you don't have by your artists."),
                                  "sd-globe-symbolic")

        elif self.finder.is_working:
            self.state.show_waiting(
                _("Looking for albums…"),
                _("First we find users who share your artists, and then we look in their folders. It can take a few "
                  "minutes: you can go on with something else."))
        else:
            self.state.show_empty(
                _("No albums found yet"),
                _("The connected users like you have nothing new by your artists. Look again in a while: others will "
                  "be connected."), "sd-sparkle-symbolic", button_label=_("See the users like you"),
                callback=lambda: self.open(PEOPLE))

    # Where you are #

    def open(self, level, key=None):
        """A click: back returns to where you were."""

        self.window.sd_chrome.remember_current_place()
        self.show(level, key)
        self.window.sd_chrome.update_back_button()

    def show(self, level, key=None):

        if (level == ALBUM and key not in self.albums) or (
                level == ARTIST and all(artist.key != key for artist in self.artists)):
            # It's no longer among them
            level, key = HOME, None

        has_changed = (level, key) != (self.level, self.key)
        self.level, self.key = level, key
        self.page.show_people(level == PEOPLE)
        narrow = self.window.sd_chrome.chat_sidebar.narrow

        if has_changed and narrow.is_collapsed:
            # The users start with their list, and the albums have none to go back to
            narrow.show_list()

        if level == PEOPLE:
            return

        if level == HOME:
            clear_box(self.contents[ARTIST])
            clear_box(self.contents[ALBUM])
        else:
            if has_changed:
                self.scrolled[level].get_vadjustment().set_value(0)

            self._ask_sources()
            self._fill_detail()

        self.stack.set_visible_child_name(level)

    def get_place(self):
        """(level, key), to come back; None in the first page."""
        return (self.level, self.key) if self.level != HOME else None

    def get_place_label(self, place):

        level, key = place

        if level == PEOPLE:
            return _("Users like you")

        if level == ALBUM and key in self.albums:
            return self.albums[key].title

        if level == ARTIST:
            return self.own_music.artists.get(key) or _("Discover")

        return _("Discover")

    def go_up(self, *_args):
        """The ← of an artist, an album or the users: where you came from, or else the first page. False there."""

        if self.level == HOME:
            return False

        chrome = self.window.sd_chrome

        if chrome.back_stack and chrome.is_place_in(chrome.back_stack[-1], self.window.userbrowse_page, "discover"):
            chrome.go_back()
        else:
            self.show(HOME)
            chrome.update_back_button()

        return True

    def _create_title(self, text):

        row = Gtk.Box(spacing=8)
        back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", tooltip_text=_("Back"),
                                 valign=Gtk.Align.CENTER)

        for css_class in ("flat", "sd-icon-button", "sd-back-arrow"):
            add_css_class(back_button, css_class)

        back_button.connect("clicked", self.go_up)
        row.append(back_button)
        row.append(full_text_when_cut(new_label(text, css_classes=("sd-subtitle",), hexpand=True)))
        return row

    def _on_detail_width(self, width):

        is_stacked = width / get_ui_scale() < self.own_profile.STACKED_WIDTH - 100

        if is_stacked != self.is_stacked:
            self.is_stacked = is_stacked

            if self.level in {ARTIST, ALBUM}:
                self._fill_detail()

        return GLib.SOURCE_REMOVE

    def _fill_detail(self):

        content = self.contents[self.level]
        focus = self.window.widget.get_focus()
        focus_name = focus.get_name() if focus is not None and focus.is_ancestor(content) else None

        if self.level == ALBUM:
            album = self.albums.get(self.key)

            if album is None:
                # You have it now: it stays as it was while you look at it
                return

            title, left, right = album.title, *self._build_album(album)
        else:
            artist = next((artist for artist in self.artists if artist.key == self.key), None)

            if artist is None:
                return

            title, left, right = artist.name, *self._build_artist(artist)

        clear_box(content)
        content.append(self._create_title(title))
        columns = Gtk.Box(spacing=GAP, orientation=Gtk.Orientation.VERTICAL if self.is_stacked
                          else Gtk.Orientation.HORIZONTAL)
        left.set_size_request(-1 if self.is_stacked else self.own_profile.PROFILE_CARD_WIDTH, -1)
        columns.append(left if self.is_stacked else FixedColumn(left))
        right.set_valign(Gtk.Align.START)
        right.set_hexpand(True)
        columns.append(right)
        content.append(columns)

        if focus_name is not None:
            self._focus(content, focus_name)

    def _focus(self, widget, name):

        child = widget.get_first_child()

        while child is not None:
            if child.get_name() == name and child.get_focusable():
                child.grab_focus()
                return True

            if self._focus(child, name):
                return True

            child = child.get_next_sibling()

        return False

    @staticmethod
    def _create_card():

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.START)
        add_css_class(card, "sd-details-card")
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=MARGIN, margin_end=MARGIN,
                        margin_top=MARGIN, margin_bottom=MARGIN)
        card.append(texts)
        return card, texts

    def _create_box(self, title, controls=()):
        """As the ones of an album of yours, on the grey of what is inside a card."""

        box = self.own_profile.create_dash_box(title, controls)
        remove_css_class(box, "sd-card")
        add_css_class(box, "sd-details-card")
        return box

    # Everything you don't have by an artist #

    def _build_artist(self, artist):

        card, texts = self._create_card()
        cover = Cover(self.own_profile.PROFILE_CARD_WIDTH - 2 - 2 * MARGIN if not self.is_stacked else CARD_COVER_SIZE)
        cover.set_halign(Gtk.Align.START)
        self.show_cover(cover, artist)
        texts.append(cover)
        counts = new_label(self.get_counts_text(artist), css_classes=("sd-t2",), wrap=True)
        counts.set_margin_top(8)
        texts.append(counts)

        box = self._create_box(_("Albums you don't have"))
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(rows, "sd-album-songs")
        box.append(rows)

        for album in artist.albums:
            row = Gtk.Box(spacing=12)
            row.append(new_label(album.year or "—", css_classes=("sd-t2",), ellipsize=False))
            row.get_first_child().set_width_chars(4)
            title = full_text_when_cut(new_label(album.title, hexpand=True))
            title.set_max_width_chars(1)
            row.append(title)

            if not self.is_stacked:
                row.append(new_label(self._get_quality_text(album.sources[self._rank(album)[0]]),
                                     css_classes=("sd-t2",), ellipsize=False))

            num_sources = new_label(ngettext("%(num)s user", "%(num)s users", len(album.sources)) % {
                "num": humanize(len(album.sources))}, css_classes=("sd-t2",), xalign=1, ellipsize=False)
            num_sources.set_width_chars(10)
            row.append(num_sources)

            button = Gtk.Button(child=row, name=f"album-{album.title}")
            add_css_class(button, "sd-album-song")
            set_name(button, " ".join(text for text in (album.title, album.year) if text))
            button.connect("clicked", lambda _button, key: self.open(ALBUM, key), album.key)
            rows.append(button)

        return card, box

    # An album #

    def _get_source_state(self, username):

        info = self.window.sd_users.person_profile.user_info.get(username)
        return self.page.is_connected(username), info[2] if info is not None else None, self._speeds.get(username)

    def _rank(self, album):
        return rank_sources(album.sources, self._get_source_state)

    @staticmethod
    def _get_quality_text(source):
        return format_album_quality(get_album_quality([(song.name, song.attributes) for song in source.songs]))

    def _build_album(self, album):

        usernames = self._ranked = self._rank(album)
        source = album.sources[usernames[0]]
        card, texts = self._create_card()

        artist_button = self.own_profile.create_link(
            self.own_music.artists.get(album.key[0], album.artist), lambda: self.open(ARTIST, album.key[0]))
        artist_button.set_halign(Gtk.Align.START)
        add_css_class(artist_button, "sd-dash-link-start")
        texts.append(artist_button)

        for line in (album.year, self._get_quality_text(source), human_size(sum(song.size for song in source.songs))):
            if line:
                texts.append(new_label(line, css_classes=("sd-t2",), wrap=True))

        button = with_icon(Gtk.Button(label=_("Download record"), halign=Gtk.Align.START, margin_top=12,
                                      name="download"), "sd-arrow-download-symbolic")
        add_css_class(button, "suggested-action")
        button.connect("clicked", self.on_download, album, None)
        texts.append(button)

        if self._is_in_downloads(album):
            button.set_sensitive(False)
            texts.append(new_label(_("Already in Downloads"), css_classes=("sd-t2",), wrap=True))

        elif self.page.is_connected(usernames[0]) is False:
            texts.append(new_label(_("Nobody who has it is connected now. It will start when they are."),
                                   css_classes=("sd-t2",), wrap=True))

        card.append(Gtk.Separator())
        title = new_label(_("Who has it"), css_classes=("sd-list-strong",))
        add_css_class(title, "sd-album-disc")
        card.append(title)
        people = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_bottom=8)
        card.append(people)

        for username in usernames[:MAX_SOURCES]:
            people.append(self._create_source_row(album, username, has_download=len(usernames) > 1))

        return card, self._build_songs(source)

    def _create_source_row(self, album, username, has_download):
        """A click opens who they are; the button at the end downloads it from them."""

        is_connected, has_slot, speed = self._get_source_state(username)
        avatar = PersonAvatar(username, size="small")
        avatar.set_status(self.page.get_status(username))
        parts = []

        if is_connected is False:
            parts.append(_("Offline"))
        elif has_slot is not None:
            parts.append(_("a free slot") if has_slot else _("no free slots"))

        if speed and is_connected is not False:
            parts.append(human_speed(speed))

        # Only the format: the rest is in the card, for the best one
        parts.append(get_album_quality([
            (song.name, song.attributes) for song in album.sources[username].songs]).name.rpartition(".")[2].upper())
        line = " · ".join(parts)

        from pynicotine.gtkgui.sdlistdetail import picture_row_box  # pylint: disable=import-outside-toplevel
        content, texts, top = picture_row_box(avatar.widget)
        top.append(full_text_when_cut(new_label(username, css_classes=("sd-person-name",))))
        line_label = full_text_when_cut(new_label(line[0].upper() + line[1:], css_classes=("sd-t2",)))
        texts.append(line_label)

        for label in (top.get_first_child(), line_label):
            label.set_hexpand(True)
            label.set_max_width_chars(1)

        button = Gtk.Button(child=content, hexpand=True, name=f"user-{username}")
        add_css_class(button, "sd-album-source")
        set_name(button, f"{username}, {line}")
        button.connect("clicked", lambda *_args: self.window.sd_users.open_person(username))
        add_person_menu(button, self.window.application, lambda: username)

        if not has_download:
            return button

        text = _("Download it from %s") % username
        download_button = Gtk.Button(icon_name="sd-arrow-download-symbolic", tooltip_text=text, margin_end=12,
                                     valign=Gtk.Align.CENTER, halign=Gtk.Align.END, name=f"from-{username}",
                                     sensitive=not self._is_in_downloads(album))
        set_name(download_button, text)
        add_css_class(download_button, "flat")
        add_css_class(download_button, "sd-icon-button")
        download_button.connect("clicked", self.on_download, album, username)
        content.set_margin_end(40)
        overlay = Gtk.Overlay(child=button)
        overlay.add_overlay(download_button)
        return overlay

    def _build_songs(self, source):

        duration = sum(song.attributes.length or 0 for song in source.songs)
        num_songs = len(source.songs)
        box = self._create_box(
            ngettext("%s song", "%s songs", num_songs) % humanize(num_songs),
            (new_label(format_duration(duration) if duration else "", css_classes=("sd-t2",), ellipsize=False),))
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(rows, "sd-album-songs")
        box.append(rows)
        folder_paths = list(dict.fromkeys(song.folder_path for song in source.songs))
        shown_folder = None
        number = 0

        for song in source.songs:
            number += 1

            if len(folder_paths) > 1 and song.folder_path != shown_folder:
                shown_folder = song.folder_path
                disc_label = new_label(_("Disc %s") % (folder_paths.index(shown_folder) + 1),
                                       css_classes=("sd-list-strong",))
                add_css_class(disc_label, "sd-album-disc")
                rows.append(disc_label)
                number = 1

            row = Gtk.Box(spacing=12)
            add_css_class(row, "sd-missing-song")
            number_label = new_label(str(number), css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False)
            number_label.set_size_request(20, -1)
            row.append(number_label)
            row.append(full_text_when_cut(new_label(get_song_title(song.name, source.artist), hexpand=True)))
            row.append(new_label(format_time(song.attributes.length) if song.attributes.length else "",
                                 css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False))
            rows.append(row)

        return box

    # Downloading it #

    @staticmethod
    def _is_in_downloads(album):

        return any(username + source.songs[0].virtual_path in core.downloads.transfers
                   for username, source in album.sources.items())

    def on_download(self, _button, album, username):
        """username: whom to download it from; None for the one that is best now."""

        username = username or self._rank(album)[0]
        source = album.sources[username]
        folder_path = source.songs[0].folder_path
        # "The Wall\CD1" and "The Wall\CD2" stay together
        has_discs = any(song.folder_path != folder_path for song in source.songs)
        root_folder_path = folder_path.rpartition("\\")[0] if has_discs else None
        results = []

        for song in (*source.songs, *source.others):
            results.append(core.downloads.enqueue_download(
                username, virtual_path=song.virtual_path, size=song.size, file_attributes=song.attributes,
                folder_path=core.downloads.get_folder_destination(
                    username, song.folder_path, root_folder_path=root_folder_path),
                num_folder_songs=sum(1 for other in source.songs if other.folder_path == song.folder_path)))

        show_download_note(results)
        self._fill_detail()

    # Who has it: connected, slots and speed #

    def _ask_sources(self):

        if self.level != ALBUM or core.users.login_status == UserStatus.OFFLINE:
            return

        usernames = self._rank(self.albums[self.key])[:MAX_SOURCES]
        self.page.ask_statuses(usernames)

        for username in usernames:
            if username not in self._asked:
                self._asked.add(username)
                core.users.request_user_stats(username)

                if self.page.is_connected(username) and username not in self.window.sd_users.descriptions:
                    self.window.sd_users.person_profile.ask(username)

    def _update_sources(self, username):

        if (self.level == ALBUM and self.widget.get_mapped() and self.key in self.albums
                and username in self.albums[self.key].sources):
            self.queue_refresh()

    def _on_source_info(self, msg):
        self._update_sources(msg.username)

    def _on_source_status(self, msg):
        self._update_sources(msg.username)

    def _on_source_stats(self, msg):

        if msg.stats is not None and msg.stats.upload_speed:
            self._speeds[msg.username] = msg.stats.upload_speed
            self._update_sources(msg.username)

    def _on_disconnect(self, *_args):
        self.finder.stop()
        self._asked.clear()
        self.queue_refresh()
