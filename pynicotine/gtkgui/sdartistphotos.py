# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The photos found for an artist: the dialog where you choose one, and how the search goes. The one you choose opens in
the editor of pictures, and nothing is saved until then."""

from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import Gtk

from pynicotine import sdartistsearch
from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdpicturedialog import PictureDialog
from pynicotine.gtkgui.sdpicturedialog import read_picture
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdnote import INFO_ICON
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.sdartistpicture import FOUND_PATH
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdcovers import FOUND
from pynicotine.sdcovers import NO_CONNECTION

MIN_DIALOG_WIDTH = 320
DIALOG_MARGIN = 16
PHOTO_SIZE, SMALL_PHOTO_SIZE = 124, 104  # as the covers to choose from, in sdcoverfinder
PHOTO_PADDING = 8
PHOTO_GAP = 8
COLUMNS = 4
WARNING_ICON = "dialog-warning-symbolic"


def _get_square_texture(pixbuf, size):
    """The top of a tall photo, where the face is, or the middle of a wide one."""

    width, height = pixbuf.get_width(), pixbuf.get_height()
    side = min(width, height)
    square = pixbuf.new_subpixbuf((width - side) // 2, 0, side, side)
    size = min(side, size)
    return Gdk.Texture.new_for_pixbuf(square.scale_simple(size, size, GdkPixbuf.InterpType.HYPER))


class PhotoDialog(Dialog):

    def __init__(self, application, artist, photos, callback):
        """photos: [(ArtistPhoto, pixbuf)]. callback(ArtistPhoto, pixbuf)."""

        self.photos = photos
        self.callback = callback
        self.buttons = []
        num_columns = min(len(photos), COLUMNS)
        size = PHOTO_SIZE if len(photos) < COLUMNS else SMALL_PHOTO_SIZE
        width = num_columns * (size + 2 * PHOTO_PADDING) + (num_columns - 1) * PHOTO_GAP + 2 * DIALOG_MARGIN
        title = _("Which picture of %s do you want?") % artist if len(photos) > 1 else _("Is this %s?") % artist

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        # The credit, always there, so that the dialog keeps its height
        self.credit_label = full_text_when_cut(new_label("", css_classes=("sd-t2", "sd-small")))
        body.append(self._build_photos(size))
        body.append(self.credit_label)

        continue_button = Gtk.Button(label=_("Continue"))
        add_css_class(continue_button, "suggested-action")
        continue_button.connect("clicked", self.on_continue)
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())

        super().__init__(application=application,
                         content_box=sd_content_dialog_box(title, body, (continue_button, cancel_button)),
                         default_button=continue_button, title=title, width=max(MIN_DIALOG_WIDTH, width),
                         resizable=False)
        sd_content_dialog_finish(self)
        self.on_chosen()

    def _build_photos(self, size):

        grid = Gtk.Grid(column_spacing=PHOTO_GAP, row_spacing=PHOTO_GAP)

        for index, (photo, pixbuf) in enumerate(self.photos):
            # Twice as large, for the screens with more pixels
            cover = Cover(size)
            cover.set_halign(Gtk.Align.START)
            cover.set_valign(Gtk.Align.START)
            cover.show_texture(None, _get_square_texture(pixbuf, round(2 * size * get_ui_scale())))
            button = Gtk.ToggleButton(child=cover, active=not index)
            add_css_class(button, "sd-cover-choice")
            set_name(button, _("Picture %(num)s of %(total)s") % {"num": index + 1, "total": len(self.photos)}
                     + f", {photo.credit}")

            if self.buttons:
                button.set_group(self.buttons[0])

            button.connect("toggled", self.on_chosen)
            self.buttons.append(button)
            grid.attach(button, index % COLUMNS, index // COLUMNS, 1, 1)

        return grid

    def _get_chosen(self):
        return next((photo for photo, button in zip(self.photos, self.buttons) if button.get_active()), self.photos[0])

    def on_chosen(self, *_args):
        self.credit_label.set_label(self._get_chosen()[0].credit)

    def on_continue(self, *_args):
        self.close()
        self.callback(*self._get_chosen())


class PhotoFinder:
    """For the page of an artist. What was found while you were in another page waits for you to ask again."""

    def __init__(self, collection_page, get_shown_artist, on_changed):
        """on_changed(): the picture of the artist on the page, or how its search goes."""

        self.own_profile = collection_page.own_profile
        self.get_shown_artist = get_shown_artist
        self.on_changed = on_changed
        self.searching = set()
        self.found = None      # (artist, PhotoSearch), only the last one: photos take memory

    @staticmethod
    def is_available():
        return core.covers is not None

    def is_searching(self, artist):
        return artist in self.searching

    def _is_shown(self, artist):
        return self.own_profile.page_id == "artist" and self.get_shown_artist() == artist

    def search(self, artist, albums, songs):

        if artist in self.searching:
            return

        if self.found is not None and self.found[0] == artist:
            self._ask(*self.found)
            return

        self.searching.add(artist)
        self.on_changed()
        sdartistsearch.search(artist, albums, songs, lambda found: self._on_found(artist, found))

    def _on_found(self, artist, found):

        self.searching.discard(artist)

        if self.get_shown_artist() == artist:
            self.on_changed()

        if found.status == FOUND:
            self.found = (artist, found)

        if not self._is_shown(artist):
            return

        if found.status == FOUND:
            self._ask(artist, found)
        elif found.status == NO_CONNECTION:
            show_note(_("Couldn't connect"), icon_name=WARNING_ICON)
        else:
            show_note(_("No pictures of %s found") % artist, icon_name=INFO_ICON)

    def _ask(self, artist, found):

        photos = [(photo, pixbuf) for photo, pixbuf in (
            (photo, read_picture(photo.image)) for photo in found.photos) if pixbuf is not None]

        if not photos:
            show_note(_("No pictures of %s found") % artist, icon_name=INFO_ICON)
            return

        application = self.own_profile.users_view.window.application

        def on_chosen(photo, pixbuf):
            PictureDialog(application, pixbuf, FOUND_PATH, self.on_changed,
                          ArtistPicture(artist, photo.credit)).present()

        PhotoDialog(application, artist, photos, on_chosen).present()
