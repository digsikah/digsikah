# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""«Edit profile» (D-602, D-659): every field of what others read in one dialog, each with who sees it, as GitHub's
«Edit profile». Nothing changes until you save, except the picture, which has its own editor (D-406)."""

import os

from gi.repository import Gdk
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.utils import unescape

VISIBILITY = ("everyone", "following", "nobody")
MAX_RULES = 10
MAX_SECTIONS = 8


def _label(text, css_classes=(), wrap=False, hexpand=False):

    label = Gtk.Label(label=text, xalign=0, wrap=wrap, hexpand=hexpand)

    if wrap:
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    else:
        label.set_ellipsize(Pango.EllipsizeMode.END)

    for css_class in css_classes:
        add_css_class(label, css_class)

    return label


def _icon_and_label(icon_name, text):

    content = Gtk.Box(spacing=8)
    content.append(Gtk.Image(icon_name=icon_name))
    content.append(Gtk.Label(label=text))
    return content


def _visibility_text(value):
    return {"everyone": _("Everyone"), "following": _("People I follow"), "nobody": _("Only me")}[value]


def _country_name(country_code):

    from pynicotine.core import core  # pylint: disable=import-outside-toplevel

    if core.network_filter is not None:
        return core.network_filter.COUNTRIES.get(country_code, country_code)

    return country_code


class CityEntry:
    """«Where I live» (D-659): a search box that offers the cities of the list while you type, as the search box
    of Windows 11's Weather or Clock. Only a city of the list can be saved; a nickname as «BCN» finds Barcelona."""

    def __init__(self, city, country_code, on_changed):

        from pynicotine import sdcities  # pylint: disable=import-outside-toplevel

        self.on_changed = on_changed
        self.chosen = None
        self._set_text_value = None

        if city:
            self.chosen = sdcities.find(city, country_code or None) or sdcities.find(city)

        self.entry = Gtk.SearchEntry(hexpand=True, placeholder_text=_("Search for your city"))
        add_css_class(self.entry, "sd-city-entry")

        if self.chosen is not None:
            self._set_text(self._city_text(self.chosen))
        elif city:
            self._set_text(city)

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=True)
        add_css_class(self.list_box, "sd-city-list")
        self.list_box.connect("row-activated", self.on_row_activated)
        self.popover = Gtk.Popover(child=self.list_box, autohide=False, has_arrow=False, can_focus=False,
                                   position=Gtk.PositionType.BOTTOM, halign=Gtk.Align.START)
        add_css_class(self.popover, "sd-city-popover")
        self.popover.set_parent(self.entry)

        self.entry.connect("search-changed", self.on_search_changed)
        self.entry.connect("activate", self.on_activate)
        self.entry.connect("stop-search", lambda *_args: self.popover.popdown())
        self.entry.connect("destroy", lambda *_args: self.popover.unparent())

        key_controller = Gtk.EventControllerKey()
        key_controller.connect("key-pressed", self.on_key_pressed)
        self.entry.add_controller(key_controller)

        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", lambda *_args: self.popover.popdown())
        self.entry.add_controller(focus_controller)

    @staticmethod
    def _city_text(city):
        return f"{city[0]}, {_country_name(city[1])}"

    def _set_text(self, text):

        # GtkSearchEntry tells «search-changed» a moment later: remember what we wrote, not to search it
        self._set_text_value = text
        self.entry.set_text(text)
        self.entry.set_position(-1)

    def is_valid(self):
        return not self.entry.get_text().strip() or self.chosen is not None

    def get_value(self):
        """(city, country code) to save; both empty if the box is empty."""

        if not self.entry.get_text().strip() or self.chosen is None:
            return "", ""

        return self.chosen[0], self.chosen[1]

    def show_results(self, results):

        child = self.list_box.get_first_child()

        while child is not None:
            next_child = child.get_next_sibling()
            self.list_box.remove(child)
            child = next_child

        for city in results:
            row_box = Gtk.Box(spacing=12, margin_top=4, margin_bottom=4, margin_start=4, margin_end=4)
            row_box.append(Gtk.Image(icon_name="sd-globe-symbolic"))
            row_box.append(_label(city[0], hexpand=True))
            row_box.append(_label(_country_name(city[1]), css_classes=("sd-t2",)))
            row = Gtk.ListBoxRow(child=row_box)
            row.city = city
            self.list_box.append(row)

        if not results:
            self.list_box.append(Gtk.ListBoxRow(child=_label(
                _("No city with this name. Write it as in a map, or leave it empty."),
                css_classes=("sd-t2",), wrap=True), activatable=False, selectable=False))

        width = self.entry.get_width()
        self.list_box.set_size_request(max(width - 12, 240), -1)
        self.popover.popup()

    def on_search_changed(self, *_args):

        from pynicotine import sdcities  # pylint: disable=import-outside-toplevel

        if self.entry.get_text() == self._set_text_value:
            return

        self._set_text_value = None

        self.chosen = None
        text = self.entry.get_text().strip()

        if text:
            self.show_results(sdcities.search(text))
        else:
            self.popover.popdown()

        self.on_changed()

    def choose(self, city):

        self.chosen = city
        self._set_text(self._city_text(city))
        self.popover.popdown()
        self.on_changed()

    def on_row_activated(self, _list_box, row):
        if getattr(row, "city", None):
            self.choose(row.city)

    def on_activate(self, *_args):

        row = self.list_box.get_selected_row() or self.list_box.get_row_at_index(0)

        if self.popover.get_visible() and row is not None and getattr(row, "city", None):
            self.choose(row.city)

    def on_key_pressed(self, _controller, keyval, _keycode, _state):

        if not self.popover.get_visible() or keyval not in (Gdk.KEY_Down, Gdk.KEY_Up):
            return False

        selected = self.list_box.get_selected_row()
        index = selected.get_index() if selected is not None else -1
        index += 1 if keyval == Gdk.KEY_Down else -1
        row = self.list_box.get_row_at_index(max(index, 0))

        if row is not None:
            self.list_box.select_row(row)

        return True


class RowsEditor:
    """A list you edit row by row (D-659): «My rules» (one box) and «More about me» (title and text), with ✕ on
    each row and «Add» at the end, as the lists of Windows 11's Settings, instead of a text with a hidden format."""

    def __init__(self, rows, add_text, max_rows, placeholders, on_changed, title_width=None):

        self.add_text = add_text
        self.max_rows = max_rows
        self.placeholders = placeholders
        self.on_changed = on_changed
        self.title_width = title_width
        self.rows = []

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.widget.append(self.rows_box)

        self.add_button = Gtk.Button(child=_icon_and_label("sd-add-symbolic", add_text), halign=Gtk.Align.START)
        add_css_class(self.add_button, "flat")
        add_css_class(self.add_button, "sd-profile-add")
        self.add_button.connect("clicked", self.on_add)
        self.widget.append(self.add_button)

        for values in rows:
            self.add_row(values)

        self._update_add_button()

    def add_row(self, values=None):

        values = list(values or [""] * len(self.placeholders))
        row_box = Gtk.Box(spacing=8)
        entries = []

        for index, placeholder in enumerate(self.placeholders):
            is_title = index == 0 and len(self.placeholders) > 1
            entry = Gtk.Entry(text=values[index] if index < len(values) else "", placeholder_text=placeholder,
                              hexpand=not is_title)

            if is_title:
                from pynicotine.sdprofiletext import MAX_SECTION_TITLE  # pylint: disable=import-outside-toplevel
                entry.set_max_length(MAX_SECTION_TITLE)
                entry.set_size_request(self.title_width or 150, -1)

            entry.connect("changed", self.on_entry_changed)
            entries.append(entry)
            row_box.append(entry)

        remove_button = Gtk.Button(icon_name="sd-dismiss-symbolic", tooltip_text=_("Remove"),
                                   valign=Gtk.Align.CENTER)
        add_css_class(remove_button, "flat")
        add_css_class(remove_button, "sd-icon-button")
        remove_button.connect("clicked", self.on_remove, row_box)
        row_box.append(remove_button)

        row_box.entries = entries
        self.rows.append(row_box)
        self.rows_box.append(row_box)
        self._update_add_button()
        return entries

    def _update_add_button(self):
        self.add_button.set_visible(len(self.rows) < self.max_rows)

    def get_values(self):
        """The rows with something written, each as a list of its boxes."""

        values = []

        for row in self.rows:
            texts = [entry.get_text().strip() for entry in row.entries]

            if len(texts) > 1:
                texts[0] = texts[0].replace(":", "").strip()

            if any(texts):
                values.append(texts)

        return values

    def is_valid(self):
        """«More about me» needs both: a title without text, or a text without a title, can't be read as a row by
        others (sdprofiletext._read_sections). The empty one is marked in red."""

        valid = True

        for row in self.rows:
            texts = [entry.get_text().strip() for entry in row.entries]
            is_incomplete = len(texts) > 1 and any(texts) and not all(texts)

            for entry, text in zip(row.entries, texts):
                if is_incomplete and not text:
                    add_css_class(entry, "error")
                    valid = False
                else:
                    remove_css_class(entry, "error")

        return valid

    def on_add(self, *_args):
        entries = self.add_row()
        entries[0].grab_focus()
        self.on_changed()

    def on_remove(self, _button, row_box):

        if row_box in self.rows:
            self.rows.remove(row_box)
            self.rows_box.remove(row_box)

        self._update_add_button()
        self.on_changed()

    def on_entry_changed(self, entry):

        remove_css_class(entry, "error")
        self.on_changed()


class ProfileForm:
    """The fields of «Edit profile» and what they hold; the dialog only places them."""

    def __init__(self, own_profile, on_changed):

        from pynicotine.sdprofiletext import get_profile_wishes  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import get_rules  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import get_sections  # pylint: disable=import-outside-toplevel

        self.own_profile = own_profile
        self.application = own_profile.users_view.window.application
        self.on_changed = on_changed
        options = config.sections["souldigger"]
        self.recommended = list(options["profile_recommended"])
        self.visibility_dropdowns = {}

        # Picture: the same 3:2 as in the profile, small; it has its own editor (D-406)
        self.picture_box = Gtk.Box(spacing=16)
        self._fill_picture()

        # About me: everyone reads it, in any Soulseek program; it can't be hidden
        self.about_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, top_margin=8,
                                       bottom_margin=8, left_margin=10, right_margin=10)
        add_css_class(self.about_view, "sd-report-text")
        self.about_view.get_buffer().set_text(unescape(config.sections["userinfo"]["descr"] or "").strip())
        self.about_placeholder = _label(_("Who you are, what you share, what you like…"),
                                        css_classes=("sd-t2",), wrap=True)
        self.about_placeholder.set_valign(Gtk.Align.START)
        self.about_placeholder.set_margin_top(8)
        self.about_placeholder.set_margin_start(12)
        self.about_placeholder.set_can_target(False)
        about_overlay = Gtk.Overlay(child=self.about_view)
        about_overlay.add_overlay(self.about_placeholder)
        self.about = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=about_overlay,
                                        min_content_height=104)
        add_css_class(self.about, "sd-report-field")
        self.about_view.get_buffer().connect("changed", self._on_about_changed)
        self._on_about_changed(notify=False)

        self.city = CityEntry(options["profile_city"], options.get("profile_city_country", ""), self._changed)
        self.city_error = _label(_("Choose a city from the list, or leave it empty."), css_classes=("error",),
                                 wrap=True)
        self.city_error.set_visible(False)

        self.sections = RowsEditor(
            [[title, text] for title, text in get_sections()], _("Add a line"), MAX_SECTIONS,
            (_("Title"), _("Text")), self._changed)

        self.rules = RowsEditor([[rule] for rule in get_rules()], _("Add a rule"), MAX_RULES,
                                (_("For example: Ask before taking a whole discography"),), self._changed)

        self.recommended_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.add_button = Gtk.Button(child=_icon_and_label("sd-add-symbolic", _("Add an album…")),
                                     halign=Gtk.Align.START)
        add_css_class(self.add_button, "flat")
        add_css_class(self.add_button, "sd-profile-add")
        self.add_button.connect("clicked", self.on_add_recommended)
        self.recommended_count = _label("", css_classes=("sd-t2", "sd-small"))
        self.recommended_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.recommended_content.append(self.recommended_box)
        self.recommended_content.append(self.add_button)
        self._fill_recommended()

        # «Looking for» is written in Wishes: here the same chips others see, and the way there
        from pynicotine.gtkgui.sdprofile import chips  # pylint: disable=import-outside-toplevel

        wishes = get_profile_wishes()
        self.wishes_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        if wishes:
            self.wishes_content.append(chips(wishes))
        else:
            self.wishes_content.append(_label(_("You have no Wishes yet."), css_classes=("sd-t2",), wrap=True))

        wishes_button = Gtk.Button(child=_icon_and_label("sd-star-symbolic", _("Open Wishes")),
                                   halign=Gtk.Align.START)
        add_css_class(wishes_button, "flat")
        add_css_class(wishes_button, "sd-profile-add")
        wishes_button.connect("clicked", lambda *_args: self.on_open_wishes())
        self.wishes_content.append(wishes_button)

        self.initial = self.get_values()

    # Pieces #

    def visibility_dropdown(self, visibility_key):
        """Who sees it, at the right of the title (a ComboBox, as Windows 11's)."""

        current = config.sections["souldigger"].get(visibility_key, "everyone")

        if current not in VISIBILITY:
            current = "everyone"

        dropdown = Gtk.DropDown.new_from_strings([_visibility_text(value) for value in VISIBILITY])
        dropdown.set_selected(VISIBILITY.index(current))
        dropdown.set_valign(Gtk.Align.CENTER)
        dropdown.set_tooltip_text(_("Who sees it"))
        dropdown.connect("notify::selected", self._changed)
        self.visibility_dropdowns[visibility_key] = dropdown
        return dropdown

    @staticmethod
    def everyone_badge():
        """«About me» and the picture: every Soulseek program shows them, so they can't be hidden. A grey lock
        and «Everyone» where the others have their dropdown, with the reason in the tooltip."""

        badge = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER,
                        tooltip_text=_("Every Soulseek program shows it, so it can't be hidden"))
        badge.append(Gtk.Image(icon_name="sd-lock-symbolic"))
        badge.append(Gtk.Label(label=_("Everyone")))
        add_css_class(badge, "sd-t2")
        add_css_class(badge, "sd-profile-everyone")
        return badge

    def _fill_picture(self):

        child = self.picture_box.get_first_child()

        while child is not None:
            next_child = child.get_next_sibling()
            self.picture_box.remove(child)
            child = next_child

        picture_path = config.sections["userinfo"]["pic"]
        frame = Gtk.Box(overflow=Gtk.Overflow.HIDDEN, valign=Gtk.Align.CENTER, hexpand=False)
        frame.set_size_request(120, 80)
        add_css_class(frame, "sd-profile-edit-picture")

        if picture_path and os.path.isfile(picture_path):
            picture = Gtk.Picture.new_for_filename(picture_path)
            picture.set_can_shrink(True)
            picture.set_content_fit(Gtk.ContentFit.COVER)
            picture.set_hexpand(True)
        else:
            from pynicotine.core import core  # pylint: disable=import-outside-toplevel
            username = core.users.login_username or config.sections["server"]["login"] or "?"
            picture = Gtk.Label(label=username[:1].upper(), hexpand=True)
            add_css_class(picture, "sd-profile-picture-empty")

        frame.append(picture)
        self.picture_box.append(frame)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER)
        text_box.append(_label(_("The picture others see next to your text. It's cut to 3:2, as in your profile."),
                               css_classes=("sd-t2",), wrap=True))
        change_button = Gtk.Button(child=_icon_and_label("sd-edit-symbolic", _("Change the picture…")),
                                   halign=Gtk.Align.START)
        change_button.connect("clicked", self.on_change_picture)
        text_box.append(change_button)
        self.picture_box.append(text_box)

    def _fill_recommended(self):

        from pynicotine.sdprofiletext import MAX_RECOMMENDED  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import get_folder_title  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdprofile import album_row  # pylint: disable=import-outside-toplevel

        child = self.recommended_box.get_first_child()

        while child is not None:
            next_child = child.get_next_sibling()
            self.recommended_box.remove(child)
            child = next_child

        for folder_path in self.recommended:
            row = album_row(get_folder_title(folder_path), folder_path)
            add_css_class(row, "sd-profile-edit-album")
            remove_button = Gtk.Button(icon_name="sd-dismiss-symbolic", tooltip_text=_("Remove from the profile"),
                                       valign=Gtk.Align.CENTER)
            add_css_class(remove_button, "flat")
            add_css_class(remove_button, "sd-icon-button")
            remove_button.connect("clicked", self.on_remove_recommended, folder_path)
            row.append(remove_button)
            self.recommended_box.append(row)

        self.recommended_box.set_visible(bool(self.recommended))
        self.add_button.set_visible(len(self.recommended) < MAX_RECOMMENDED)
        count = {"num": len(self.recommended), "total": MAX_RECOMMENDED}
        self.recommended_count.set_text(_("%(num)s of %(total)s") % count)

    # Values #

    def get_values(self):

        buffer = self.about_view.get_buffer()
        return {
            "about": buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip(),
            "city": self.city.get_value() if self.city.is_valid() else ("?", self.city.entry.get_text()),
            "sections": self.sections.get_values(),
            "rules": [values[0] for values in self.rules.get_values()],
            "recommended": [os.path.normpath(path) for path in self.recommended],
            "visibility": {key: VISIBILITY[dropdown.get_selected()]
                           for key, dropdown in self.visibility_dropdowns.items()}
        }

    def has_changes(self):
        return self.get_values() != self.initial

    def validate(self):

        city_valid = self.city.is_valid()
        self.city_error.set_visible(not city_valid)
        sections_valid = self.sections.is_valid()

        if not city_valid:
            self.city.entry.grab_focus()

        return city_valid and sections_valid

    # Events #

    def _changed(self, *_args):
        self.city_error.set_visible(False)
        self.on_changed()

    def _on_about_changed(self, *_args, notify=True):

        buffer = self.about_view.get_buffer()
        self.about_placeholder.set_visible(buffer.get_char_count() == 0)

        if notify:
            self.on_changed()

    def on_change_picture(self, *_args):

        from pynicotine.gtkgui.sdpicturedialog import edit_profile_picture  # pylint: disable=import-outside-toplevel

        def on_done(*_args):
            self._fill_picture()
            self.own_profile.refresh()

        edit_profile_picture(self.application, on_done)

    def on_add_recommended(self, *_args):

        from pynicotine.gtkgui.widgets.filechooser import FolderChooser  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import get_shared_folder_roots  # pylint: disable=import-outside-toplevel

        roots = get_shared_folder_roots()
        FolderChooser(
            application=self.application,
            title=_("Albums I recommend"),
            initial_folder=roots[0] if roots else None,
            callback=self.on_recommended_folder_selected
        ).present()

    def on_recommended_folder_selected(self, selected, _data):

        # A list, never a single path (D-600); kept here until you save
        from pynicotine.gtkgui.sdprofile import show_not_shared  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import add_recommended  # pylint: disable=import-outside-toplevel

        if add_recommended(selected, self.recommended) == "not_shared":
            show_not_shared(self.application)
            return

        self._fill_recommended()
        self.on_changed()

    def on_remove_recommended(self, _button, folder_path):

        if folder_path in self.recommended:
            self.recommended.remove(folder_path)

        self._fill_recommended()
        self.on_changed()

    def on_open_wishes(self, *_args):
        self.own_profile.on_open_wishes()


def field(title, control, side=None, hint=None, error=None):
    """A title, at its right who sees it (or a count), the control, the red error and a grey hint under it."""

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    header = Gtk.Box(spacing=8)
    header.append(_label(title, css_classes=("sd-profile-edit-field",), hexpand=True))

    if side is not None:
        header.append(side)

    box.append(header)
    box.append(control)

    if error is not None:
        box.append(error)

    if hint:
        box.append(_label(hint, css_classes=("sd-t2", "sd-small"), wrap=True))

    return box


def group_title(text):

    label = _label(text, css_classes=("sd-profile-edit-group",))
    label.set_margin_top(8)
    return label


class EditProfileDialog(Dialog):

    WIDTH = 600

    def __init__(self, own_profile):

        self.own_profile = own_profile
        self.application = own_profile.users_view.window.application
        self.save_button = None
        self.form = form = ProfileForm(own_profile, self.on_form_changed)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20, margin_start=24, margin_end=24,
                      margin_bottom=24)

        # Three groups, as the groups of a Settings page: who you are, about you, your music
        box.append(group_title(_("Who you are")))
        box.append(field(_("Picture"), form.picture_box, side=form.everyone_badge()))
        box.append(field(_("About me"), form.about, side=form.everyone_badge(),
                         hint=_("Others read it in your profile, in any Soulseek program.")))
        box.append(field(_("Where I live"), form.city.entry, side=form.visibility_dropdown("profile_city_visible"),
                         hint=_("Under your name, before the country. Empty, only the country shows."),
                         error=form.city_error))

        box.append(Gtk.Separator())
        box.append(group_title(_("About you")))
        box.append(field(_("More about me"), form.sections.widget,
                         side=form.visibility_dropdown("profile_sections_visible"),
                         hint=_("Two columns in your profile: favourite labels, gear, what you play…")))
        box.append(field(_("My rules"), form.rules.widget, side=form.visibility_dropdown("profile_rules_visible")))

        box.append(Gtk.Separator())
        box.append(group_title(_("Your music")))
        recommended_side = Gtk.Box(spacing=12)
        recommended_side.append(form.recommended_count)
        recommended_side.append(form.visibility_dropdown("profile_recommended_visible"))
        box.append(field(_("Albums I recommend"), form.recommended_content, side=recommended_side,
                         hint=_("Up to five of your shared folders, to show others where to start.")))
        box.append(field(_("Looking for"), form.wishes_content, side=form.visibility_dropdown("profile_wishes_visible"),
                         hint=_("Your open Wishes, the newest first.")))

        form.initial = form.get_values()
        form.on_open_wishes = self.on_open_wishes

        scrolled = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                      max_content_height=600, child=box)

        self.save_button = save_button = Gtk.Button(label=_("_Save"), use_underline=True, sensitive=False)
        add_css_class(save_button, "suggested-action")
        save_button.connect("clicked", self.on_save)
        cancel_button = Gtk.Button(label=_("_Cancel"), use_underline=True)
        cancel_button.connect("clicked", lambda *_args: self.close())

        footer = Gtk.Box()
        add_css_class(footer, "dialog-action-box")
        add_css_class(footer, "sd-dialog-footer")
        action_area = Gtk.Box(spacing=8, hexpand=True, homogeneous=True)
        add_css_class(action_area, "dialog-action-area")
        action_area.append(save_button)
        action_area.append(cancel_button)
        footer.append(action_area)

        title_label = Gtk.Label(label=_("Edit profile"), xalign=0)
        add_css_class(title_label, "sd-dialog-title")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        title_box = Gtk.Box(margin_start=24, margin_end=24, margin_bottom=4)
        title_box.append(title_label)
        content.append(title_box)
        content.append(scrolled)
        content.append(footer)

        super().__init__(
            application=self.application,
            content_box=content,
            default_button=save_button,
            title=_("Edit profile"),
            width=self.WIDTH,
            resizable=False
        )

        # As the other ContentDialogs (D-297): no title bar, only a strip to move it
        self.widget.set_titlebar(Gtk.WindowHandle(child=Gtk.Box(height_request=16)))

        for css_class in ("dialog", "messagedialog", "sd-content-dialog"):
            add_css_class(self.widget, css_class)

    def on_form_changed(self, *_args):

        # «Save» only when something changed (as Windows 11's dialogs)
        if self.save_button is not None:
            self.save_button.set_sensitive(self.form.has_changes())

    def on_open_wishes(self, *_args):
        self.close()
        self.own_profile.on_open_wishes()

    def on_save(self, *_args):

        if not self.form.validate():
            return

        values = self.form.get_values()
        self.own_profile.save_profile(**values)
        self.close()
