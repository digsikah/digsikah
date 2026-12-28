# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pictures for the artists of a genre, or for all of them: one after another, and you choose each. While you look at
the photos of one, those of the next ones are searched for. Stopped halfway, the next time it goes on with those that
still have no picture, and those you skipped come last."""

from collections import Counter

from gi.repository import Gtk

from pynicotine import sdartistsearch
from pynicotine.core import core
from pynicotine.gtkgui.sdartistphotos import PhotoDialog
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdpicturedialog import save_copy
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdnote import show_error_note
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdartistpicture import FOUND_PATH
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdartistpicture import add_skipped
from pynicotine.sdartistpicture import get_skipped
from pynicotine.sdcollectionitems import list_artists
from pynicotine.sdcovers import NO_CONNECTION
from pynicotine.sdprofilepicture import crop_rectangle
from pynicotine.utils import humanize

START_WIDTH = 380
NUM_AHEAD = 2  # artists whose photos are searched for while you choose


def find_artists_without_picture(albums, songs, song_artists):
    """[ArtistTitles], those with more music first and those you skipped at the end."""

    skipped = get_skipped()
    found = []

    for artist in list_artists(albums, songs, song_artists):
        store = ArtistPicture(artist.name)

        if store.get_source_path() is None:
            found.append((store.file_name in skipped, artist))

    return [artist for _is_skipped, artist in sorted(found, key=lambda item: item[0])]


class StartDialog(Dialog):

    def __init__(self, application, artists, genre, callback):
        """genre: the one chosen at first, if there is any artist of it. callback(artists)."""

        self.artists = artists
        self.callback = callback
        counts = Counter(genre for artist in artists for genre in artist.genres)
        # Without any, at the end
        self.genres = [None, *sorted(counts, key=lambda genre: (not genre, -counts[genre], genre.casefold()))]

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.append(new_label(
            _("You choose the picture of each artist, one by one. Stop whenever you like and go on another day."),
            css_classes=("sd-body",), wrap=True))
        field = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        field.append(new_label(_("Genre")))
        details = [humanize(len(artists)), *(humanize(counts[genre]) for genre in self.genres[1:])]
        self.dropdown = create_dropdown(
            [_("All genres"), *(genre or _("No genre") for genre in self.genres[1:])], can_shrink=True,
            get_details=lambda: details, halign=Gtk.Align.START)
        set_name(self.dropdown, _("Genre"))
        field.append(self.dropdown)
        body.append(field)
        self.count_label = new_label(css_classes=("sd-t2", "sd-small"))
        body.append(self.count_label)

        start_button = Gtk.Button(label=_("Start"))
        add_css_class(start_button, "suggested-action")
        start_button.connect("clicked", self.on_start)
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())
        title = _("Pictures of artists")

        super().__init__(application=application,
                         content_box=sd_content_dialog_box(title, body, (start_button, cancel_button)),
                         default_button=start_button, title=title, width=START_WIDTH, resizable=False)
        sd_content_dialog_finish(self)
        self.dropdown.connect("notify::selected", self.on_genre)
        self.dropdown.set_selected(self.genres.index(genre) if genre in self.genres else 0)
        self.on_genre()

    def _get_artists(self):
        genre = self.genres[self.dropdown.get_selected()]
        return [artist for artist in self.artists if genre is None or genre in artist.genres]

    def on_genre(self, *_args):
        num_artists = len(self._get_artists())
        self.count_label.set_label(ngettext(
            "%(num)s artist without a picture", "%(num)s artists without a picture", num_artists) % {
                "num": humanize(num_artists)})

    def on_start(self, *_args):
        artists = self._get_artists()
        self.close()
        self.callback(artists)


class PassDialog(PhotoDialog):

    def __init__(self, application, artists, on_done):
        """on_done(number of pictures added), once it's closed."""

        self.artists = artists
        self.on_done = on_done
        self.index = 0
        self.num_added = 0
        self.found = {}          # index: PhotoSearch, of this artist and the next ones
        self.searching = set()

        skip_button = Gtk.Button(label=_("Skip"))
        skip_button.connect("clicked", self.on_skip)
        stop_button = Gtk.Button(label=_("Stop"))
        stop_button.connect("clicked", lambda *_args: self.close())
        super().__init__(application, _("Use this one"), (skip_button, stop_button))
        self._show_artist()

    def _show_artist(self):

        self.count_label.set_label(_("%(num)s of %(total)s") % {
            "num": humanize(self.index + 1), "total": humanize(len(self.artists))})

        for index in range(self.index, min(self.index + NUM_AHEAD + 1, len(self.artists))):
            self._search(index)

        artist = self.artists[self.index].name
        found = self.found.get(self.index)

        if found is None:
            self.show_status(artist, _("Searching for pictures…"), self.main_text, is_searching=True)
        elif found.status == NO_CONNECTION:
            self.show_status(artist, _("Couldn't connect"), _("Try again"))
        else:
            self.show_found(artist, found)

    def _search(self, index):

        if index in self.found or index in self.searching:
            return

        artist = self.artists[index]
        self.searching.add(index)
        sdartistsearch.search(artist.name, artist.albums, artist.songs, lambda found: self._on_found(index, found))

    def _on_found(self, index, found):

        self.searching.discard(index)

        if self.is_closed or index < self.index:
            return

        self.found[index] = found

        if index == self.index:
            self._show_artist()

    def _go_on(self):

        self.found.pop(self.index, None)
        self.index += 1

        if self.index < len(self.artists):
            self._show_artist()
        else:
            self.close()

    def on_photo(self, photo, pixbuf):
        """Cropped on its own, with the face, at the top. It can be moved later, in the page of the artist."""

        width, height = pixbuf.get_width(), pixbuf.get_height()
        store = ArtistPicture(self.artist, photo.credit)
        zoom, center_x, center_y = store.get_last_crop(FOUND_PATH)
        crop = crop_rectangle(width, height, zoom, width * center_x, height * center_y)

        if not save_copy(pixbuf, crop, FOUND_PATH, None, store):
            show_error_note(_("The picture couldn't be saved"))
            self.close()
            return

        self.num_added += 1
        self._go_on()

    def on_skip(self, *_args):

        found = self.found.get(self.index)

        if found is None or found.status != NO_CONNECTION:
            add_skipped(self.artist)

        self._go_on()

    def on_try_again(self):

        # The next ones didn't connect either
        self.found = {index: found for index, found in self.found.items() if found.status != NO_CONNECTION}
        self._show_artist()

    def on_closed(self, *_args):

        if not self.is_closed:
            super().on_closed()
            self.found.clear()
            self.on_done(self.num_added)


def is_available():
    return core.covers is not None


def start(application, artists, genre, on_changed):
    """artists: from find_artists_without_picture(). on_changed(): there are new pictures."""

    if not artists:
        show_note(_("All your artists have a picture"))
        return

    def on_done(num_added):

        if num_added:
            on_changed()
            show_note(ngettext("%(num)s picture added", "%(num)s pictures added", num_added) % {
                "num": humanize(num_added)})

    StartDialog(application, artists, genre, lambda chosen: PassDialog(application, chosen, on_done).present()
                ).present()
