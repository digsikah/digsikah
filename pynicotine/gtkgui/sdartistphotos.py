# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The photos found for an artist: the dialog where you choose one, or paste one copied in the browser, and place it in
its circle, and how the search goes. Nothing is saved until you say so."""

from urllib.parse import quote

from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine import sdartistsearch
from pynicotine.core import core
from pynicotine.gtkgui.sdartistcell import ArtistCircle
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdpicturedialog import CropEditor
from pynicotine.gtkgui.sdpicturedialog import read_picture
from pynicotine.gtkgui.sdpicturedialog import save_copy
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.clipboard import read_image
from pynicotine.gtkgui.widgets.clipboard import watch_images
from pynicotine.gtkgui.widgets.dialogs import SD_DIALOG_MARGIN
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import MessageDialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.i18n import elide_before_name
from pynicotine.sdartistpicture import FOUND_PATH
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdartistsearch import MAX_PHOTOS
from pynicotine.sdartistsearch import ArtistPhoto
from pynicotine.sdartistsearch import PhotoSearch
from pynicotine.sdcovers import NO_CONNECTION
from pynicotine.sdcovers import NOT_FOUND
from pynicotine.utils import open_uri

DIALOG_WIDTH = 548     # the widest one of Windows
BODY_WIDTH = DIALOG_WIDTH - 2 * SD_DIALOG_MARGIN
CROP_SIZE = 256
TOOLS_HEIGHT = 32
AREA_HEIGHT = CROP_SIZE + 8 + TOOLS_HEIGHT
AREA_GAP = 16
PHOTO_PADDING = 4
PHOTO_GAP = 4
PHOTOS_WIDTH = BODY_WIDTH - CROP_SIZE - AREA_GAP
MAX_LARGE_PHOTOS = 4   # in two columns; more, in three
IMAGES_URL = "https://www.google.com/search?udm=2&q=%s"
WARNING_ICON = "dialog-warning-symbolic"


def _get_square_texture(pixbuf, size):
    """The top of a tall photo, where the face is, or the middle of a wide one."""

    width, height = pixbuf.get_width(), pixbuf.get_height()
    side = min(width, height)
    square = pixbuf.new_subpixbuf((width - side) // 2, 0, side, side)
    size = min(side, size)
    return Gdk.Texture.new_for_pixbuf(square.scale_simple(size, size, GdkPixbuf.InterpType.HYPER))


def _new_small_label(text="", **properties):
    return new_label(text, css_classes=("sd-t2", "sd-small"), **properties)


def _new_bottom_label(text):
    """At the height of the zoom."""

    label = _new_small_label(text, wrap=True)
    label.set_size_request(-1, TOOLS_HEIGHT)
    label.set_vexpand(True)
    label.set_valign(Gtk.Align.END)
    return label


def _new_centered_label(text):

    label = new_label(text, css_classes=("sd-t2",))
    label.set_halign(Gtk.Align.CENTER)
    return label


def _get_photo_layout(num_photos):
    """(columns, side of a photo)"""

    num_columns = 2 if num_photos <= MAX_LARGE_PHOTOS else 3
    return num_columns, (PHOTOS_WIDTH - (num_columns - 1) * PHOTO_GAP) // num_columns - 2 * PHOTO_PADDING


class PhotoDialog(Dialog):
    """The photos found and, beside them, the chosen one in its circle, to move and zoom it. Another page has where to
    look for one in the browser, to paste it here. The size is the same in both and with any number of photos: going
    through many artists, the buttons are always in the same place."""

    can_remove = False   # another choice, after the photos: the artist without any

    def __init__(self, application, end_buttons):

        self.artist = ""
        self.photos = []        # [(ArtistPhoto, pixbuf)]
        self.pages = ()
        self.buttons = []
        self.placements = {}    # number of the photo: how you left it in its circle
        self.chosen = None
        self.drag_label = None
        self.is_closed = False
        self.is_another = False   # you didn't ask for those of the picture sites

        self.stack = Gtk.Stack(width_request=BODY_WIDTH, height_request=AREA_HEIGHT)
        self.stack.add_named(self._build_searching(), "searching")
        self.stack.add_named(
            _new_centered_label(_("The picture sites aren't answering right now. Try again later.")), "not-connected")
        self.photos_box = Gtk.Box(spacing=AREA_GAP)
        self.editor = CropEditor(size=CROP_SIZE)
        # What there is without a photo, in the place of the circle
        self.initial = ArtistCircle(CROP_SIZE)
        add_css_class(self.initial, "sd-artist-circle-chosen")
        self.initial.set_valign(Gtk.Align.START)
        self.chosen_box = Gtk.Box(hexpand=True)
        self.chosen_box.append(self.editor)
        self.chosen_box.append(self.initial)
        self.stack.add_named(self.photos_box, "photos")
        self.web_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.stack.add_named(self.web_box, "web")

        self.credit_label = full_text_when_cut(_new_small_label(hexpand=True))
        self.count_label = _new_small_label(ellipsize=False)
        bottom = Gtk.Box(spacing=12)
        bottom.append(self.credit_label)
        bottom.append(self.count_label)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.append(self.stack)
        body.append(bottom)

        self.main_button = Gtk.Button(label=_("Use this one"))
        add_css_class(self.main_button, "suggested-action")
        self.main_button.connect("clicked", self.on_main)
        self.other_button = Gtk.Button(label=_("Another one…"))
        self.other_button.connect("clicked", lambda *_args: self.show_web())
        self.back_button = Gtk.Button(label=_("Back"))
        self.back_button.connect("clicked", lambda *_args: self.show_photos())
        self.remove_button = Gtk.Button(label=_("Remove the picture"))
        self.remove_button.connect("clicked", lambda *_args: self.on_remove())
        content = sd_content_dialog_box(" ", body, (self.main_button, *end_buttons),
                                        start_buttons=(self.other_button, self.back_button, self.remove_button),
                                        even_buttons=False)
        self.title_label = content.sd_title_label
        self.title_label.set_wrap(False)
        self.title_label.set_ellipsize(Pango.EllipsizeMode.END)

        super().__init__(application=application, content_box=content, default_button=self.main_button,
                         close_callback=self.on_closed, width=DIALOG_WIDTH, resizable=False)
        sd_content_dialog_finish(self)
        Accelerator("<Primary>v", self.widget, self.on_paste)
        self.stop_watching = watch_images(self.on_copied)

    @staticmethod
    def _build_searching():
        """The shape of what comes, so that nothing jumps when it does."""

        box = Gtk.Box(spacing=AREA_GAP)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        num_columns, size = _get_photo_layout(MAX_PHOTOS)
        grid = Gtk.Grid(column_spacing=PHOTO_GAP + 2 * PHOTO_PADDING, row_spacing=PHOTO_GAP + 2 * PHOTO_PADDING,
                        margin_start=PHOTO_PADDING, margin_end=PHOTO_PADDING, margin_top=PHOTO_PADDING)

        for index in range(MAX_PHOTOS):
            row, column = divmod(index, num_columns)
            cell = Gtk.Box(width_request=size, height_request=size)
            add_css_class(cell, "sd-skeleton-bar")
            holder = Gtk.Box()
            add_css_class(holder, f"sd-skeleton-d{(row + column) % 4}")
            holder.append(cell)
            grid.attach(holder, column, row, 1, 1)

        left.append(grid)
        left.append(_new_bottom_label(_("Searching for pictures…")))
        box.append(left)
        circle = Gtk.Box(width_request=CROP_SIZE, height_request=CROP_SIZE, valign=Gtk.Align.START,
                         halign=Gtk.Align.END, hexpand=True)
        add_css_class(circle, "sd-skeleton-bar")
        add_css_class(circle, "sd-skeleton-circle")
        box.append(circle)
        return box

    def _show_page(self, name, title, main_text, credit=""):

        self.stack.set_visible_child_name(name)
        self.set_title(title)
        self.title_label.set_label(title)
        self.main_button.set_label(main_text)
        self.main_button.set_sensitive(True)
        self.credit_label.set_label(credit)
        self.other_button.set_visible(name == "photos")
        self.back_button.set_visible(name == "web" and bool(self.photos))
        # Among the photos, it's one more of them
        self.remove_button.set_visible(name == "web" and not self.photos and self.can_remove)
        # What had the focus may have gone with the last page
        self.main_button.grab_focus()

    def show_searching(self, artist):
        self.artist = artist
        self._show_page("searching", artist, _("Use this one"))
        self.main_button.set_sensitive(False)

    def show_not_connected(self, artist):
        self.artist = artist
        self._show_page("not-connected", artist, _("Try again"))

    def show_found(self, artist, found):

        self.artist = artist
        self.pages = found.pages
        self.photos = [(photo, pixbuf) for photo, pixbuf in (
            (photo, read_picture(photo.image)) for photo in found.photos) if pixbuf is not None]

        self.placements.clear()

        if self.photos:
            self.show_photos()
        else:
            self.show_web()

    def show_photos(self):

        num_choices = len(self.photos) + self.can_remove
        clear_box(self.photos_box)
        self.buttons = []
        self.chosen = None
        self.drag_label = None

        if num_choices > 1:
            left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=PHOTOS_WIDTH)
            left.append(self._build_photos())
            self.drag_label = _new_bottom_label(_("Drag the picture to place it."))
            left.append(self.drag_label)
            self.photos_box.append(left)

        # Alone, it's in the middle
        for widget in (self.editor, self.initial):
            widget.set_halign(Gtk.Align.END if num_choices > 1 else Gtk.Align.CENTER)
            widget.set_hexpand(True)

        self.photos_box.append(self.chosen_box)
        title = (_("Which picture of %s do you want?") if num_choices > 1 else _("Is this %s?")) % self.artist
        self._show_page("photos", elide_before_name(title, self.artist), _("Use this one"))
        self.on_chosen()

    def show_web(self):

        clear_box(self.web_box)
        self.web_box.append(new_label(
            _("Look for one in the browser and copy it: it comes here by itself."),
            wrap=True))
        links = Gtk.Box(spacing=8)

        for name, url in (*self.pages, (_("Google Images"), IMAGES_URL % quote(self.artist))):
            button = Gtk.Button(label=name)
            button.connect("clicked", lambda _button, url: open_uri(url), url)
            links.append(button)

        self.web_box.append(links)
        self.help_label = _new_small_label(
            _("If a page doesn't let you copy it, a screenshot of that part works too (Win + Shift + S)."), wrap=True)
        self.web_box.append(self.help_label)
        is_first = self.is_another and ArtistPicture(self.artist).get_source_path() is None
        title = (_("A picture of %s") if is_first and not self.photos
                 else _("Another picture of %s") if self.photos or self.is_another
                 else _("No pictures of %s found")) % self.artist
        self._show_page("web", elide_before_name(title, self.artist), _("Paste the picture"))

    def _build_photos(self):

        num_columns, size = _get_photo_layout(len(self.photos) + self.can_remove)
        grid = Gtk.Grid(column_spacing=PHOTO_GAP, row_spacing=PHOTO_GAP, valign=Gtk.Align.START)

        for index, (photo, pixbuf) in enumerate(self.photos):
            # Twice as large, for the screens with more pixels
            cover = Cover(size)
            cover.set_halign(Gtk.Align.START)
            cover.set_valign(Gtk.Align.START)
            cover.show_texture(None, _get_square_texture(pixbuf, round(2 * size * get_ui_scale())))
            self._add_choice(grid, num_columns, cover, ", ".join(filter(None, (
                _("Picture %(num)s of %(total)s") % {"num": index + 1, "total": len(self.photos)}, photo.credit))))

        if self.can_remove:
            circle = ArtistCircle(size)
            circle.set_initial(self.artist)
            self._add_choice(grid, num_columns, circle, _("No picture")).set_tooltip_text(_("No picture"))

        return grid

    def _add_choice(self, grid, num_columns, child, name):

        index = len(self.buttons)
        button = Gtk.ToggleButton(child=child, active=not index)
        add_css_class(button, "sd-cover-choice")
        add_css_class(button, "sd-photo-choice")
        set_name(button, name)

        if self.buttons:
            button.set_group(self.buttons[0])

        button.connect("toggled", self.on_chosen)
        self.buttons.append(button)
        grid.attach(button, index % num_columns, index // num_columns, 1, 1)
        return button

    def _is_none_chosen(self):
        return self.chosen == len(self.photos)

    def _keep_placement(self):
        if self.chosen is not None and not self._is_none_chosen():
            self.placements[self.chosen] = self.editor.crop_area.get_placement()

    def on_chosen(self, *_args):

        chosen = next((index for index, button in enumerate(self.buttons) if button.get_active()), 0)

        if chosen == self.chosen:
            return

        self._keep_placement()
        self.chosen = chosen
        is_none = self._is_none_chosen()
        self.editor.set_visible(not is_none)
        self.initial.set_visible(is_none)

        if self.drag_label is not None:
            self.drag_label.set_opacity(0 if is_none else 1)

        self.main_button.set_label(_("Remove the picture") if is_none else _("Use this one"))

        if is_none:
            self.initial.set_initial(self.artist)
            self.credit_label.set_label("")
            return

        photo, pixbuf = self.photos[chosen]
        self.editor.crop_area.set_pixbuf(
            pixbuf, self.placements.get(chosen) or ArtistPicture.get_last_crop(FOUND_PATH))
        self.credit_label.set_label(photo.credit)

    def on_main(self, *_args):

        page = self.stack.get_visible_child_name()

        if page == "photos" and self._is_none_chosen():
            self.on_remove()
        elif page == "photos":
            self._save()
        elif page == "web":
            self.on_paste()
        else:
            self.on_try_again()

    def _save(self):

        photo, pixbuf = self.photos[self.chosen]

        if save_copy(pixbuf, self.editor.crop_area.get_crop(), FOUND_PATH, None,
                     ArtistPicture(self.artist, photo.credit)):
            self.on_saved()
            return

        MessageDialog(
            application=self.application,
            title=_("The picture couldn't be saved"),
            message=_("Check that there's free space on the disk and try again.")
        ).present()

    def _can_paste(self):
        return not self.is_closed and self.stack.get_visible_child_name() in {"photos", "web"}

    def _add_photo(self, image):
        """Before the others, and chosen. Returns whether it could be read."""

        if self.photos and self.photos[0][0].image == image:
            # Copied, and also pasted
            return True

        pixbuf = read_picture(image)

        if pixbuf is None:
            return False

        self._keep_placement()
        self.placements = {index + 1: placement for index, placement in self.placements.items()}
        self.photos = [(ArtistPhoto(image, ""), pixbuf), *self.photos][:MAX_PHOTOS]
        self.show_photos()
        return True

    def on_copied(self, image):
        """In the browser, while this was waiting for it."""

        if self._can_paste():
            self._add_photo(image)

    def on_paste(self, *_args):

        if not self._can_paste():
            return False

        artist = self.artist

        def on_read(image):

            if self.is_closed or artist != self.artist:
                return

            if image and self._add_photo(image):
                return

            if self.stack.get_visible_child_name() != "web":
                self.show_web()

            self.help_label.set_label(
                _("There's no picture to paste. In the browser, right-click it and choose Copy image."))
            add_css_class(self.help_label, "warning")

        read_image(on_read)
        return True

    def on_closed(self, *_args):
        self.is_closed = True
        self.photos = []
        self.stop_watching()

    def on_saved(self):
        raise NotImplementedError

    def on_remove(self):
        """With can_remove."""

    def on_try_again(self):
        """After show_not_connected()."""


class OnePhotoDialog(PhotoDialog):
    """From the page of an artist."""

    def __init__(self, application, artist, found, on_done, is_another=False):
        """is_another: instead of those of the picture sites, one of the browser."""

        self.on_done = on_done
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())
        super().__init__(application, (cancel_button,))
        self.is_another = is_another
        self.show_found(artist, found)

    def on_saved(self):
        self.close()
        self.on_done()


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

    def search_in_browser(self, artist):
        """The shortest way to one that the picture sites don't have: the browser opens, and the picture you copy there
        comes to the dialog."""

        OnePhotoDialog(self.own_profile.users_view.window.application, artist, PhotoSearch(NOT_FOUND), self.on_changed,
                       is_another=True).present()
        open_uri(IMAGES_URL % quote(artist))

    def _on_found(self, artist, found):

        self.searching.discard(artist)

        if self.get_shown_artist() == artist:
            self.on_changed()

        if found.status != NO_CONNECTION:
            self.found = (artist, found)

        if not self._is_shown(artist):
            return

        if found.status == NO_CONNECTION:
            show_note(_("The picture sites aren't answering right now. Try again later."), icon_name=WARNING_ICON)
        else:
            self._ask(artist, found)

    def _ask(self, artist, found):

        OnePhotoDialog(
            self.own_profile.users_view.window.application, artist, found, self.on_changed).present()
