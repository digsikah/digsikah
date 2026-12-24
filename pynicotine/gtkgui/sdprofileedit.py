# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Edit profile: every field of what others read, each with who sees it, as a page of cards (Windows 11 Settings,
PowerToys) inside your profile, with the card others see beside it, kept up to date as you type. Nothing changes
until you save, except the picture, which has its own editor."""

import os

from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.utils import unescape
from pynicotine.gtkgui.sdcommon import new_label

VISIBILITY = ("everyone", "following", "nobody")
MAX_RULES = 10
MAX_SECTIONS = 8


def _icon_and_label(icon_name, text):

    content = Gtk.Box(spacing=8)
    content.append(Gtk.Image(icon_name=icon_name))
    content.append(Gtk.Label(label=text))
    return content


def _visibility_text(value):
    return {"everyone": _("Everyone"), "following": _("People I follow"), "nobody": _("Only me")}[value]


class RowsEditor:
    """A list you edit row by row: My rules (one box) and More about me (title and text), with ✕ on each row and Add
    at the end, like the lists in Windows 11 Settings, instead of a text with a hidden format."""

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
        """"More about me" needs both: a title without text, or a text without a title, can't be read as a row by
        others (sdprofiletext._read_sections). The empty one is marked in red, and the first one gets the cursor: it may
        be off the screen."""

        first_empty = None

        for row in self.rows:
            texts = [entry.get_text().strip() for entry in row.entries]
            is_incomplete = len(texts) > 1 and any(texts) and not all(texts)

            for entry, text in zip(row.entries, texts):
                if is_incomplete and not text:
                    add_css_class(entry, "error")
                    first_empty = first_empty or entry
                else:
                    remove_css_class(entry, "error")

        if first_empty is not None:
            first_empty.grab_focus()

        return first_empty is None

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
    """The fields of "Edit profile" and what they hold; the dialog only places them."""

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

        # Picture: the same square as in the profile, small; it has its own editor
        self.picture_box = Gtk.Box(spacing=16)
        self._fill_picture()

        # About me: everyone reads it, in any Soulseek program; it can't be hidden
        self.about_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, top_margin=8,
                                       bottom_margin=8, left_margin=10, right_margin=10)
        add_css_class(self.about_view, "sd-report-text")
        self.about_view.get_buffer().set_text(unescape(config.sections["userinfo"]["descr"] or "").strip())
        self.about_placeholder = new_label(_("Who you are, what you share, what you like…"),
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

        from pynicotine.sdprofiletext import get_city  # pylint: disable=import-outside-toplevel

        self.city_entry = Gtk.Entry(text=get_city(), max_length=60, hexpand=True,
                                    placeholder_text=_("For example: Barcelona"))
        self.city_entry.connect("changed", self._changed)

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
        self.recommended_count = new_label("", css_classes=("sd-t2", "sd-small"), ellipsize=False)
        self.recommended_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.recommended_content.append(self.recommended_box)
        self.recommended_content.append(self.add_button)
        self._fill_recommended()

        self._create_collection()

        # Your Likes on Soulseek: the artists you share most come by themselves, and what you add
        from pynicotine.gtkgui.sddiscover import get_like_name  # pylint: disable=import-outside-toplevel

        self.likes = {key: get_like_name(key) for key in config.sections["interests"]["likes"]}
        self.likes_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.likes_box = Gtk.Box()
        self.likes_content.append(self.likes_box)
        self.like_entry = Gtk.Entry(placeholder_text=_("Add an artist or a genre"), hexpand=True, max_length=100)
        self.like_entry.connect("activate", self.on_add_like)
        like_button = Gtk.Button(child=_icon_and_label("sd-add-symbolic", _("Add")))
        like_button.connect("clicked", self.on_add_like)
        like_row = Gtk.Box(spacing=8)
        like_row.append(self.like_entry)
        like_row.append(like_button)
        self.likes_content.append(like_row)
        self._fill_likes()

        # "Looking for" is written in Wishes: here the same chips others see, and the way there
        from pynicotine.gtkgui.sdprofile import chips  # pylint: disable=import-outside-toplevel

        wishes = get_profile_wishes()
        self.wishes_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        if wishes:
            self.wishes_content.append(chips(wishes))
        else:
            self.wishes_content.append(readable_text(new_label(
                _("You have no Wishes yet."), css_classes=("sd-t2",), wrap=True)))

        # It takes you to Wishes, so it's a link as "All your history ›"; the star is already on the card
        wishes_button = own_profile._dash_link(  # pylint: disable=protected-access
            _("Open Wishes"), lambda *_args: self.on_open_wishes())
        wishes_button.set_halign(Gtk.Align.START)
        self.wishes_content.append(wishes_button)

        self.initial = self.get_values()

    # Pieces #

    def visibility_dropdown(self, visibility_key):
        """Who sees it, at the right of the title (a ComboBox, as Windows 11's)."""

        current = config.sections["souldigger"].get(visibility_key, "everyone")

        if current not in VISIBILITY:
            current = "everyone"

        dropdown = create_dropdown([_visibility_text(value) for value in VISIBILITY])
        dropdown.set_selected(VISIBILITY.index(current))
        dropdown.set_valign(Gtk.Align.CENTER)
        dropdown.set_tooltip_text(_("Who sees it"))
        dropdown.connect("notify::selected", self._changed)
        self.visibility_dropdowns[visibility_key] = dropdown

        if visibility_key == "profile_collection_visible":
            dropdown.connect("notify::selected", self.update_collection_checks)

        return dropdown

    @staticmethod
    def everyone_badge():
        """The picture, "About me" and your Likes: every Soulseek program shows them, so they can't be hidden. A grey
        "Always everyone" where the others have their dropdown, with the reason in the tooltip. No lock: in the rest
        of the program it means that something is closed."""

        badge = Gtk.Label(label=_("Always everyone"), valign=Gtk.Align.CENTER,
                          tooltip_text=_("Every Soulseek program shows it, so it can't be hidden"))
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
        frame.set_size_request(80, 80)
        add_css_class(frame, "sd-profile-edit-picture")

        if picture_path and os.path.isfile(picture_path):
            picture = Gtk.Picture.new_for_filename(picture_path)
            picture.set_can_shrink(True)
            picture.set_content_fit(Gtk.ContentFit.COVER)
            picture.set_hexpand(True)
        else:
            from pynicotine.core import core  # pylint: disable=import-outside-toplevel
            username = core.users.login_username or config.sections["server"]["login"] or "?"
            from pynicotine.gtkgui.sdprofile import no_picture  # pylint: disable=import-outside-toplevel
            picture, _inner = no_picture(username, size=80)  # The whole circle, as in the preview

        frame.append(picture)
        self.picture_box.append(frame)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER)
        text_box.append(readable_text(new_label(
            _("The picture others see in your profile. It's shown round everywhere."),
            css_classes=("sd-t2",), wrap=True)))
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

    def _fill_likes(self):

        from pynicotine.gtkgui.sddiscover import create_removable_chip  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sddiscover import create_wrap_box  # pylint: disable=import-outside-toplevel

        if (old_box := self.likes_box.get_first_child()) is not None:
            self.likes_box.remove(old_box)

        wrap_box = create_wrap_box()

        for key, name in self.likes.items():
            wrap_box.append(create_removable_chip(name, _("Remove"), self.on_remove_like, key))

        self.likes_box.append(wrap_box)
        self.likes_box.set_visible(bool(self.likes))

    # Values #

    def get_values(self):

        buffer = self.about_view.get_buffer()
        return {
            "about": buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip(),
            "city": " ".join(self.city_entry.get_text().split()),
            "sections": self.sections.get_values(),
            "rules": [values[0] for values in self.rules.get_values()],
            "recommended": [os.path.normpath(path) for path in self.recommended],
            "likes": dict(self.likes),
            "collection": {key: check.get_active() for key, check in self.collection_checks.items()},
            "visibility": {key: VISIBILITY[dropdown.get_selected()]
                           for key, dropdown in self.visibility_dropdowns.items()}
        }

    def has_changes(self):
        return self.get_values() != self.initial

    def validate(self):
        return self.sections.is_valid()

    # Events #

    def _changed(self, *_args):
        self.on_changed()

    def _create_collection(self):
        """What the summary of your collection says: three parts, each with its box."""

        self.collection_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_css_class(self.collection_content, "sd-profile-edit-checks")
        self.collection_checks = {}

        for part, title, description in (
            ("size", _("Size and formats"), _("How many files and albums, how much they take up and the main format")),
            ("genres", _("Genres"), _("The three you share most")),
            ("artists", _("Artists"), _("The five you have most files of"))
        ):
            key = f"profile_collection_{part}"
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            texts.append(new_label(title, wrap=True))
            texts.append(readable_text(new_label(description, css_classes=("sd-t2", "sd-small"), wrap=True)))
            check = Gtk.CheckButton(child=texts, active=bool(config.sections["souldigger"][key]))
            check.connect("toggled", self._changed)
            self.collection_content.append(check)
            self.collection_checks[key] = check

    def update_collection_checks(self, *_args):
        """They only mean something when somebody sees it."""

        dropdown = self.visibility_dropdowns["profile_collection_visible"]
        self.collection_content.set_sensitive(VISIBILITY[dropdown.get_selected()] != "nobody")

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

        # A list, never a single path; kept here until you save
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

    def on_add_like(self, *_args):

        from pynicotine.sdtastes import like_key  # pylint: disable=import-outside-toplevel

        name = " ".join(self.like_entry.get_text().split())
        self.like_entry.set_text("")

        if not name:
            return

        self.likes.setdefault(like_key(name), name)
        self._fill_likes()
        self.on_changed()

    def on_remove_like(self, button, key):

        button.set_has_tooltip(False)
        self.likes.pop(key, None)
        self.like_entry.grab_focus()
        self._fill_likes()
        self.on_changed()

    def on_open_wishes(self, *_args):
        self.own_profile.on_open_wishes()


def group_title(text):

    label = new_label(text, css_classes=("sd-profile-edit-group",))
    label.set_margin_top(16)
    label.set_margin_bottom(4)
    return label


def settings_card(icon_name, title, description=None, side=None, body=None):
    """A card as Windows 11's Settings and PowerToys (SettingsCard): icon, title and a grey line at the left,
    the control at the right and, when it needs room, the control under it."""

    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    add_css_class(card, "sd-card")
    add_css_class(card, "sd-profile-card")
    add_css_class(card, "sd-profile-edit-card")

    header = Gtk.Box(spacing=16)
    icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER)
    add_css_class(icon, "sd-profile-edit-icon")
    header.append(icon)

    text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
    text_box.append(new_label(title, css_classes=("sd-profile-card-title",)))

    if description:
        text_box.append(readable_text(new_label(description, css_classes=("sd-t2", "sd-small"), wrap=True)))

    header.append(text_box)

    if side is not None:
        side.set_valign(Gtk.Align.CENTER)
        header.append(side)

    card.append(header)

    if body is not None:
        card.append(body)

    return card


def build_edit_cards(form):
    """Edit profile: every field as a card, in three groups, like a page of Settings."""

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

    box.append(group_title(_("Who you are")))
    # The empty sections of your profile open this page right at their card
    cards = form.cards = {}
    cards["picture"] = settings_card("sd-fl-image-symbolic", _("Picture"), side=form.everyone_badge(),
                                     body=form.picture_box)
    box.append(cards["picture"])
    cards["about"] = settings_card("sd-fl-contact-card-symbolic", _("About me"),
                                   _("Others read it in your profile, in any Soulseek program."),
                                   side=form.everyone_badge(), body=form.about)
    box.append(cards["about"])

    city_side = Gtk.Box(spacing=8)
    form.city_entry.set_hexpand(False)
    form.city_entry.set_width_chars(16)
    city_side.append(form.city_entry)
    city_side.append(form.visibility_dropdown("profile_city_visible"))
    cards["city"] = settings_card("sd-fl-location-symbolic", _("Where I live"),
                                  _("Under your name, before the country. Empty, only the country shows."),
                                  side=city_side)
    box.append(cards["city"])

    box.append(group_title(_("About you")))
    cards["sections"] = settings_card(
        "sd-fl-person-tag-symbolic", _("More about me"),
        _("Two columns in your profile: favourite labels, gear, what you play…"),
        side=form.visibility_dropdown("profile_sections_visible"), body=form.sections.widget)
    box.append(cards["sections"])
    cards["rules"] = settings_card("sd-fl-gavel-symbolic", _("My rules"),
                                   _("One per row. Others read them before downloading from you."),
                                   side=form.visibility_dropdown("profile_rules_visible"), body=form.rules.widget)
    box.append(cards["rules"])

    box.append(group_title(_("Your music")))
    recommended_side = Gtk.Box(spacing=12)
    form.recommended_count.set_valign(Gtk.Align.CENTER)
    recommended_side.append(form.recommended_count)
    recommended_side.append(form.visibility_dropdown("profile_recommended_visible"))
    cards["recommended"] = settings_card(
        "sd-fl-album-symbolic", _("Albums I recommend"),
        _("Up to five of your shared folders, to show others where to start."),
        side=recommended_side, body=form.recommended_content)
    box.append(cards["recommended"])
    cards["collection"] = settings_card(
        "sd-fl-library-symbolic", _("My collection"),
        _("A summary of what you share, without the folders with a lock."),
        side=form.visibility_dropdown("profile_collection_visible"), body=form.collection_content)
    box.append(cards["collection"])
    form.update_collection_checks()
    cards["likes"] = settings_card(
        "sd-heart-symbolic", _("Likes"),
        _("The 10 artists you share most come by themselves. Add others, or remove any."),
        side=form.everyone_badge(), body=form.likes_content)
    box.append(cards["likes"])
    cards["wishes"] = settings_card(
        "sd-star-symbolic", _("Looking for"), _("Your open Wishes, the newest first."),
        side=form.visibility_dropdown("profile_wishes_visible"), body=form.wishes_content)
    box.append(cards["wishes"])

    form.initial = form.get_values()
    return box
