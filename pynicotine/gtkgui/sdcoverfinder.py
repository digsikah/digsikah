# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The cover that one of your albums is missing: the button in its empty place, how the search goes, and the dialog
where you say if it's the right one. Nothing is saved until then."""

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine import sdcovers
from pynicotine import sdembed
from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdstatsdata import forget_missing_covers
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.filechooser import ImageChooser
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale

SEARCHING = "searching"
WARNING_ICON = "dialog-warning-symbolic"
DIALOG_WIDTH = 320
DIALOG_MARGIN = 16
ONE_COVER_SIZE = 132
CHOICE_SIZE, SMALL_CHOICE_SIZE = 124, 104  # two or three covers, or rows of four, in the 548 px a dialog may have
CHOICE_COLUMNS = 4
CHOICE_PADDING = 8
CHOICE_GAP = 8
PLACE_MARGIN = 12


def _get_texture(image):

    try:
        return Gdk.Texture.new_from_bytes(GLib.Bytes.new(image))

    except GLib.Error:
        return None


def _new_small_label(text, margin_top=4, wrap=False):

    label = new_label(text, css_classes=("sd-t2", "sd-small"), wrap=wrap)
    label.set_margin_top(margin_top)
    return label


class CoverDialog(Dialog):
    """Whether it's this cover, or which of these."""

    def __init__(self, application, choices, num_songs, callback, is_mixed=False, is_own=False,
                 is_found=False):
        """choices: [(CoverChoice, texture)]. num_songs: the ones it can go inside. is_mixed: the folder has music of
        other albums, so it can't go in it. is_own: the album has it already.
        is_found: it comes from MusicBrainz. callback(choice, is_embedded)."""

        self.choices = choices
        self.callback = callback
        self.is_always_embedded = is_mixed or is_own
        self.buttons = []
        self.embed_check = None
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        if len(choices) > 1:
            title = _("Which of these is it?")
            size = CHOICE_SIZE if len(choices) <= 3 else SMALL_CHOICE_SIZE
            num_columns = min(len(choices), CHOICE_COLUMNS)
            width = num_columns * (size + 2 * CHOICE_PADDING) + (num_columns - 1) * CHOICE_GAP + 2 * DIALOG_MARGIN
            body.append(self._build_choices(size))
        else:
            title = _("Embed the cover in the songs?") if is_own else _("Is this the cover?")
            width = DIALOG_WIDTH
            body.append(self._build_one(*choices[0], is_found))

        if num_songs:
            body.append(self._build_embed(num_songs, is_mixed, is_own))

        self.place_button = Gtk.Button(label=_("Embed") if is_own else _("Add the cover"),
                                       sensitive=len(choices) == 1)
        add_css_class(self.place_button, "suggested-action")
        self.place_button.connect("clicked", self.on_place)
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())

        super().__init__(application=application,
                         content_box=sd_content_dialog_box(title, body, (self.place_button, cancel_button)),
                         default_button=self.place_button, title=title, width=width, resizable=False)
        sd_content_dialog_finish(self)

    @staticmethod
    def _build_cover(texture, size):

        cover = Cover(size)
        cover.set_halign(Gtk.Align.START)
        cover.set_valign(Gtk.Align.START)
        cover.show_texture(None, texture)
        return cover

    def _build_one(self, choice, texture, is_found):

        box = Gtk.Box(spacing=16)
        box.append(self._build_cover(texture, ONE_COVER_SIZE))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        texts.append(new_label(choice.title, css_classes=("sd-list-strong",), wrap=True))

        if choice.artist:
            texts.append(_new_small_label(choice.artist, wrap=True))

        source = _("from MusicBrainz") if is_found else ""

        if choice.year or source:
            texts.append(_new_small_label(" · ".join(filter(None, (choice.year, source))), wrap=True))

        box.append(texts)
        return box

    def _build_choices(self, size):

        grid = Gtk.Grid(column_spacing=CHOICE_GAP, row_spacing=CHOICE_GAP)

        for index, (choice, texture) in enumerate(self.choices):
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            content.append(self._build_cover(texture, size))
            title_label = full_text_when_cut(new_label(choice.title))
            title_label.set_margin_top(8)
            title_label.set_max_width_chars(1)
            content.append(title_label)
            content.append(_new_small_label(choice.year or "—"))
            button = Gtk.ToggleButton(child=content)
            add_css_class(button, "sd-cover-choice")
            set_name(button, ", ".join(filter(None, (choice.title, choice.artist, choice.year))))

            if self.buttons:
                button.set_group(self.buttons[0])

            button.connect("toggled", self.on_chosen)
            self.buttons.append(button)
            grid.attach(button, index % CHOICE_COLUMNS, index // CHOICE_COLUMNS, 1, 1)

        return grid

    def _build_embed(self, num_songs, is_mixed, is_own):

        if is_mixed or is_own:
            text = ngettext("It goes inside %(num)s song.", "It goes inside %(num)s songs.", num_songs) % {
                "num": num_songs}

            if is_mixed:
                text += " " + _("The folder has music from other albums too, so it isn't saved there.")

            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            box.append(new_label(text, wrap=True))
            box.append(_new_small_label(_("It will show on your phone or in the car. The sound doesn't change."),
                                        wrap=True))
            return box

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.embed_check = Gtk.CheckButton(active=True, label=ngettext(
            "Embed it in the song too", "Embed it in the %(num)s songs too", num_songs) % {"num": num_songs})
        box.append(self.embed_check)
        # The check is 24 px tall: with the 4 px under its text, they are 4 apart, as in the other dialogs
        note = _new_small_label(_("It will show on your phone or in the car. The sound doesn't change."), margin_top=0,
                                wrap=True)
        note.set_margin_start(24)
        box.append(note)
        return box

    def on_chosen(self, *_args):
        self.place_button.set_sensitive(any(button.get_active() for button in self.buttons))

    def on_place(self, *_args):

        index = next((index for index, button in enumerate(self.buttons) if button.get_active()), 0)
        is_embedded = self.is_always_embedded or (self.embed_check is not None and self.embed_check.get_active())
        self.close()
        self.callback(self.choices[index][0], is_embedded)


class CoverFinder:
    """For the page of an album. How the search of each album ended is remembered, as you may leave its page and come
    back."""

    def __init__(self, get_window, get_shown_album, on_placed):
        """get_shown_album(): the one on the page, or None. on_placed(album): it has a cover now."""

        self.get_window = get_window
        self.get_shown_album = get_shown_album
        self.on_placed = on_placed
        self.states = {}   # {album key: SEARCHING, sdcovers.NOT_FOUND, NO_CONNECTION, or a CoverSearch with choices}
        self.place = None  # what is over the empty cover
        self.icon = None

    # In the empty cover #

    def wrap(self, cover, album, loader):
        """The cover, with what there's to do over it when the album has none."""

        overlay = Gtk.Overlay(child=cover, halign=Gtk.Align.START, valign=Gtk.Align.START)
        self.place = None

        if core.covers is None:
            return overlay

        place = self.place = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.CENTER,
                                     margin_start=PLACE_MARGIN, margin_end=PLACE_MARGIN, visible=False)
        add_css_class(place, "sd-missing-cover")
        self.icon = cover.icon
        overlay.add_overlay(place)

        def on_read(textures):
            if place is self.place and textures is None:
                self._show_state(album)

        loader.get(album.key, album, on_read)
        return overlay

    def _show_state(self, album):

        place = self.place

        if place is None:
            return

        had_focus = place.get_focus_child() is not None

        while place.get_first_child() is not None:
            place.remove(place.get_first_child())

        state = self.states.get(album.key)
        text = {SEARCHING: _("Searching MusicBrainz…"), sdcovers.NOT_FOUND: _("MusicBrainz doesn't have it"),
                sdcovers.NO_CONNECTION: _("Couldn't connect")}.get(state)
        label, callback = {
            SEARCHING: (None, None),
            sdcovers.NOT_FOUND: (_("Choose an image…"), self.choose_image),
            sdcovers.NO_CONNECTION: (_("Try again"), self.search)
        }.get(state, (_("Search for the cover"), self.search))

        if state == SEARCHING:
            spinner = Spinner(size=32, halign=Gtk.Align.CENTER)
            spinner.start()
            place.append(spinner)
        else:
            size = round(64 * get_ui_scale())
            place.append(Gtk.Image(icon_name="sd-cover-album-symbolic", pixel_size=size, halign=Gtk.Align.CENTER))

        if text:
            text_label = new_label(text, css_classes=("sd-t2", "sd-small"), xalign=0.5, wrap=True)
            text_label.set_justify(Gtk.Justification.CENTER)
            place.append(text_label)

        if label:
            button = Gtk.Button(label=label, halign=Gtk.Align.CENTER)
            button.connect("clicked", lambda *_args: callback(album))
            place.append(button)

            if had_focus:
                button.grab_focus()

        # The disc of the cover itself is in the middle, under the button
        self.icon.set_opacity(0)
        place.set_visible(True)

    def _set_state(self, album, state):

        if state is None:
            self.states.pop(album.key, None)
        else:
            self.states[album.key] = state

        if self._is_shown(album):
            self._show_state(album)

    def _is_shown(self, album):

        shown_album = self.get_shown_album()
        return shown_album is not None and shown_album.key == album.key

    # Finding it #

    def search(self, album):

        state = self.states.get(album.key)

        if state == SEARCHING:
            return

        if isinstance(state, sdcovers.CoverSearch):
            # Found while you were in another page
            self._ask(album, state)
            return

        self._set_state(album, SEARCHING)
        core.covers.search(
            album.folder_path, "" if album.is_compilation else album.artist, album.title,
            lambda found: self._on_found(album, found), album.year, len(album.file_paths))

    def _on_found(self, album, found):

        if found.status != sdcovers.FOUND:
            self._set_state(album, found.status)
            return

        self._set_state(album, found)

        if self._is_shown(album):
            self._ask(album, found)

    def choose_image(self, album):

        def on_read(found):
            if found.choices:
                self._ask(album, found, is_found=False)
            else:
                show_note(_("This image can't be opened"), icon_name=WARNING_ICON)

        def on_chosen(selected, _data):
            if selected:
                core.covers.read_choice(album.folder_path, selected[0], album.title, album.artist, album.year, on_read)

        ImageChooser(application=self.get_window().application, callback=on_chosen,
                     initial_folder=album.folder_path).present()

    # Yours, only to put it inside the songs #

    @staticmethod
    def can_embed(album):
        return core.covers is not None and any(map(sdembed.can_embed, album.file_paths))

    def embed_own(self, album):
        """The cover the album already has in its folder, or in one of its songs, inside those without one."""

        def on_read(image, file_paths):
            texture = _get_texture(image[0]) if image is not None else None

            if texture is None:
                show_note(_("This album has no cover yet"), icon_name=WARNING_ICON)
                return

            if not file_paths:
                show_note(_("All its songs have the cover inside already"))
                return

            choice = sdcovers.CoverChoice(album.title, album.artist, str(album.year or ""), image[0])
            CoverDialog(self.get_window().application, [(choice, texture)], len(file_paths), is_own=True,
                        callback=lambda *_args: core.covers.embed(
                            file_paths, image, lambda batch: self._say(batch, is_new=False))).present()

        core.covers.read_own(album.folder_path, album.file_paths, on_read)

    # Placing it #

    def _ask(self, album, found, is_found=True):

        choices = [(choice, texture) for choice, texture in (
            (choice, _get_texture(choice.image)) for choice in found.choices) if texture is not None]
        file_paths = [file_path for file_path in album.file_paths if sdembed.can_embed(file_path)]

        if not choices:
            self._set_state(album, sdcovers.NOT_FOUND)
            return

        CoverDialog(self.get_window().application, choices, len(file_paths), is_mixed=found.is_mixed, is_found=is_found,
                    callback=lambda choice, is_embedded: self._place(
                        album, choice, found.is_mixed, file_paths if is_embedded else [])).present()

    def _place(self, album, choice, is_mixed, file_paths):

        def on_saved(is_saved, image):
            if not is_saved and not is_mixed:
                show_note(_("Couldn't save the cover in the folder of the album"), icon_name=WARNING_ICON)
                return

            if is_saved:
                self._set_placed(album)

            if image is None or not file_paths:
                show_note(_("Cover added"))
                return

            core.covers.embed(file_paths, image, on_embedded)

        def on_embedded(batch):
            if is_mixed and batch.count(sdembed.DONE):
                self._set_placed(album)

            self._say(batch, is_new=not is_mixed)

        core.covers.place(None if is_mixed else album.folder_path, choice.image, on_saved)

    def _set_placed(self, album):

        self.states.pop(album.key, None)
        forget_missing_covers()
        self.on_placed(album)

    @staticmethod
    def _say(batch, is_new):

        num_total = len(batch.results)
        num_done = batch.count(sdembed.DONE) + batch.count(sdembed.HAS_COVER)
        num_busy = batch.count(sdembed.BUSY)
        numbers = {"num": num_done, "total": num_total}

        if num_done == num_total:
            show_note((ngettext("Cover added, and embedded in %(num)s song",
                                "Cover added, and embedded in %(num)s songs", num_done) if is_new else
                       ngettext("Cover embedded in %(num)s song",
                                "Cover embedded in %(num)s songs", num_done)) % numbers)
        elif num_busy:
            show_note(_("Cover embedded in %(num)s of %(total)s songs. Those in use will get it when they're free")
                      % numbers)
        else:
            show_note(_("Cover embedded in %(num)s of %(total)s songs. The others can't be changed") % numbers,
                      icon_name=WARNING_ICON)
