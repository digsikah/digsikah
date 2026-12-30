# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pictures for the artists of a genre, or for all of them. sdartistauto adds them without you; here you choose them,
one after another. While you look at the photos of one, those of the next ones are searched for. Stopped halfway, the
next time it goes on with those that still have no picture, and those you skipped come last."""

from collections import Counter

from gi.repository import Gtk

from pynicotine import sdartistsearch
from pynicotine.core import core
from pynicotine.gtkgui import sdartistauto
from pynicotine.gtkgui.sdartistphotos import PhotoDialog
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdartistpicture import SKIPPED
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdartistpicture import add_to_list
from pynicotine.sdartistpicture import read_list
from pynicotine.sdcollectionitems import list_artists
from pynicotine.sdcovers import NO_CONNECTION
from pynicotine.utils import humanize

START_WIDTH = 380
NUM_AHEAD = 4  # artists whose photos are searched for while you choose


def find_artists_without_picture(albums, songs, song_artists):
    """[ArtistTitles], those with more music first and those you skipped at the end."""

    skipped = read_list(SKIPPED)
    found = []

    for artist in list_artists(albums, songs, song_artists):
        store = ArtistPicture(artist.name)

        if store.get_source_path() is None:
            found.append((store.file_name in skipped, artist))

    return [artist for _is_skipped, artist in sorted(found, key=lambda item: item[0])]


class StartDialog(Dialog):

    def __init__(self, application, artists, genre, callback):
        """genre: the one chosen at first, if there is any artist of it. callback(artists, whether they're found
        without you)."""

        self.artists = artists
        self.callback = callback
        skipped = read_list(SKIPPED)
        # You have seen the photos of the others
        self.new_artists = [artist for artist in artists if ArtistPicture(artist.name).file_name not in skipped]
        counts = Counter(genre for artist in artists for genre in artist.genres)
        # Without any, at the end
        self.genres = [None, *sorted(counts, key=lambda genre: (not genre, -counts[genre], genre.casefold()))]

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.auto_check = self._create_check(
            _("Add them automatically"), _("In the background. Then you change those you don't like."))
        self.choose_check = self._create_check(
            _("Choose them yourself"), _("One by one. Stop whenever you like and go on another day."),
            group=self.auto_check)
        checks = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        checks.append(self.auto_check)
        checks.append(self.choose_check)
        body.append(checks)
        field = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        field.append(new_label(_("Genre"), css_classes=("sd-dialog-label",)))
        self.dropdown = create_dropdown(
            [_("All genres"), *(genre or _("No genre") for genre in self.genres[1:])], can_shrink=True,
            get_details=self._get_details, halign=Gtk.Align.START)
        set_name(self.dropdown, _("Genre"))
        field.append(self.dropdown)
        body.append(field)
        self.count_label = new_label(css_classes=("sd-t2", "sd-small"))
        body.append(self.count_label)
        self.new_check = self._create_check(
            _("Also for the artists that come"),
            _("And covers to the albums you don't have. Sends their name and a few titles to MusicBrainz."))
        self.new_check.set_active(True)
        body.append(self.new_check)

        self.start_button = start_button = Gtk.Button(label=_("Start"))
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
        self.auto_check.connect("toggled", self.on_genre)
        self.auto_check.set_active(True)

    @staticmethod
    def _create_check(title, description, group=None):

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        texts.append(new_label(title, wrap=True))
        texts.append(new_label(description, css_classes=("sd-t2", "sd-small"), wrap=True))
        return Gtk.CheckButton(child=texts, group=group)

    def _get_artists(self, genre=None):

        artists = self.new_artists if self.auto_check.get_active() else self.artists
        return [artist for artist in artists if genre is None or genre in artist.genres]

    def _get_details(self):
        return [humanize(len(self._get_artists(genre))) for genre in self.genres]

    def on_genre(self, *_args):
        num_artists = len(self._get_artists(self.genres[self.dropdown.get_selected()]))
        self.new_check.set_visible(self.auto_check.get_active())
        self.start_button.set_sensitive(num_artists > 0)
        self.count_label.set_label(ngettext(
            "%(num)s artist without a picture", "%(num)s artists without a picture", num_artists) % {
                "num": humanize(num_artists)})

    def on_start(self, *_args):
        is_auto = self.auto_check.get_active()
        artists = self._get_artists(self.genres[self.dropdown.get_selected()])

        if is_auto and self.new_check.get_active():
            sdartistauto.enable_for_new(artists, self.artists)
        elif is_auto:
            sdartistauto.set_enabled(False)

        self.close()
        self.callback(artists, is_auto)


class PassDialog(PhotoDialog):

    def __init__(self, application, artists, on_done):
        """on_done(number of pictures added), once it's closed."""

        self.artists = artists
        self.on_done = on_done
        self.index = 0
        self.num_added = 0
        self.found = {}          # index: PhotoSearch, of this artist and the next ones
        self.searching = set()
        self.retried = set()     # what failed while you chose others is searched for again when it's their turn

        skip_button = Gtk.Button(label=_("Skip"))
        skip_button.connect("clicked", self.on_skip)
        stop_button = Gtk.Button(label=_("Stop"))
        stop_button.connect("clicked", lambda *_args: self.close())
        super().__init__(application, (skip_button, stop_button))
        self._show_artist()

    def _show_artist(self):

        self.count_label.set_label(_("Artist %(num)s of %(total)s") % {
            "num": humanize(self.index + 1), "total": humanize(len(self.artists))})

        found = self.found.get(self.index)

        if found is not None and found.status == NO_CONNECTION and self.index not in self.retried:
            self.retried.add(self.index)
            del self.found[self.index]

        for index in range(self.index, min(self.index + NUM_AHEAD + 1, len(self.artists))):
            self._search(index)

        artist = self.artists[self.index].name
        found = self.found.get(self.index)

        if found is None:
            self.show_searching(artist)
        elif found.status == NO_CONNECTION:
            self.show_not_connected(artist)
        else:
            self.show_found(artist, found)

    def _search(self, index):

        if index in self.found or index in self.searching:
            return

        artist = self.artists[index]
        self.searching.add(index)
        sdartistsearch.search(artist.name, artist.albums, artist.songs, lambda found: self._on_found(index, found),
                              is_wanted=lambda: not self.is_closed and index >= self.index)

    def _on_found(self, index, found):

        self.searching.discard(index)

        if self.is_closed or index < self.index:
            return

        self.found[index] = found

        if index == self.index:
            self.retried.add(index)
            self._show_artist()

    def _go_on(self):

        self.found.pop(self.index, None)
        self.index += 1

        if self.index < len(self.artists):
            self._show_artist()
        else:
            self.close()

    def on_saved(self):
        self.num_added += 1
        self._go_on()

    def on_skip(self, *_args):

        found = self.found.get(self.index)

        if found is None or found.status != NO_CONNECTION:
            add_to_list(SKIPPED, ArtistPicture(self.artist).file_name)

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


class ChangeDialog(PassDialog):
    """Those whose picture isn't right, that already have one: it can also be taken away. Skipped, it stays."""

    can_remove = True

    def on_remove(self):
        ArtistPicture(self.artist).remove_picture()
        self.on_saved()

    def on_skip(self, *_args):

        found = self.found.get(self.index)

        if found is None or found.status != NO_CONNECTION:
            ArtistPicture(self.artist).set_seen()

        self._go_on()


def is_available():
    return core.covers is not None


def show_num_added(num_added):
    show_note(ngettext("%(num)s picture added", "%(num)s pictures added", num_added) % {"num": humanize(num_added)})


def change(application, artists, on_closed):
    """artists: [ArtistTitles]. on_closed(): with all of them seen, or only some."""

    def on_done(num_changed):

        on_closed()

        if num_changed:
            show_note(ngettext("%(num)s picture changed", "%(num)s pictures changed", num_changed) % {
                "num": humanize(num_changed)})

    ChangeDialog(application, artists, on_done).present()


def start(application, artists, genre, filler, on_changed):
    """artists: from find_artists_without_picture(). filler: a PictureFiller. on_changed(): there are new pictures."""

    if not artists:
        show_note(_("All your artists have a picture"))
        return

    def on_done(num_added):

        if num_added:
            on_changed()
            show_num_added(num_added)

    def on_start(chosen, is_auto):

        if is_auto:
            filler.start(chosen)
        else:
            PassDialog(application, chosen, on_done).present()

    StartDialog(application, artists, genre, on_start).present()
