# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Edit profile: your own profile, where each thing is edited right where it's read. What can be clicked has a soft
background. Every change is saved when you leave the field, with "Undo" for a moment; Esc leaves it as it was. Who sees
each part, and how others see it all, are two flyouts at the top."""

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.widgets import sdnote
from pynicotine.gtkgui.widgets.sdclamp import form_field
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.sdprofiletext import get_city
from pynicotine.sdprofiletext import get_profile_wishes
from pynicotine.sdprofiletext import get_rules
from pynicotine.sdprofiletext import get_sections
from pynicotine.sdprofiletext import join_sections
from pynicotine.utils import unescape

VISIBILITY = ("everyone", "following", "nobody")
MAX_RULES = 10
CITY_WIDTH = 200
LONG_FIELD_HEIGHT = 72


def icon_and_label(icon_name, text):

    content = Gtk.Box(spacing=8)
    content.append(Gtk.Image(icon_name=icon_name))
    content.append(Gtk.Label(label=text))
    return content


def get_about():
    return unescape(config.sections["userinfo"]["descr"] or "").strip()


def _is_mouse_pressed(widget):

    native = widget.get_native()
    seat = widget.get_display().get_default_seat()
    pointer = seat.get_pointer() if seat is not None else None
    surface = native.get_surface() if native is not None else None

    if pointer is None or surface is None:
        return False

    modifiers = surface.get_device_position(pointer)[3]
    return bool(modifiers & Gdk.ModifierType.BUTTON1_MASK)


class InlineField:
    """A text that is read, and becomes a field in the same place with a click or Enter. Without a text there's only
    "+ add_text". on_save(text) is called when you leave it with another text."""

    def __init__(self, name, text, on_save, add_text, build_content=None, is_long=False, max_length=0, on_remove=None,
                 on_open=None, on_close=None, hint=None, has_pencil=True, placeholder=""):

        self.name = name
        self.text = text
        self.on_save = on_save
        self.add_text = add_text
        self.build_content = build_content or (lambda value: readable_text(new_label(value, wrap=True)))
        self.is_long = is_long
        self.max_length = max_length
        self.on_remove = on_remove
        self.on_open = on_open
        self.on_close = on_close
        self.hint = hint
        self.has_pencil = has_pencil
        self.placeholder = placeholder
        self.entry = None
        self.button = None
        self._close_timer = None
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._show_text()

    def is_open(self):
        return self.entry is not None

    def get_field_text(self):

        if not self.is_long:
            return " ".join(self.entry.get_text().split())

        buffer = self.entry.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip()

    def _show_text(self):

        clear_box(self.widget)
        self.entry = None

        if self.text:
            row = Gtk.Box(spacing=8)
            content = self.build_content(self.text)
            content.set_hexpand(True)
            row.append(content)

            if self.has_pencil:
                pencil = Gtk.Image(icon_name="sd-edit-symbolic", valign=Gtk.Align.START)
                add_css_class(pencil, "sd-inline-pencil")
                row.append(pencil)

            self.button = Gtk.Button(child=row)
            add_css_class(self.button, "sd-inline-text")
            self.button.update_property([Gtk.AccessibleProperty.LABEL], [f"{self.name}: {self.text}"])
        else:
            self.button = Gtk.Button(child=icon_and_label("sd-add-symbolic", self.add_text), halign=Gtk.Align.START)
            add_css_class(self.button, "flat")
            add_css_class(self.button, "sd-inline-add")

        self.button.connect("clicked", self.open)
        self.widget.append(self.button)

    def open(self, *_args):

        if self.is_open():
            self.entry.grab_focus()
            return

        clear_box(self.widget)
        self.button = None

        if self.is_long:
            self.entry = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, top_margin=4,
                                      bottom_margin=4, left_margin=8, right_margin=8)
            add_css_class(self.entry, "sd-report-text")
            self.entry.get_buffer().set_text(self.text)
            field = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.entry,
                                       min_content_height=LONG_FIELD_HEIGHT, max_content_height=3 * LONG_FIELD_HEIGHT,
                                       propagate_natural_height=True)
            add_css_class(field, "sd-report-field")
        else:
            self.entry = Gtk.Entry(text=self.text, hexpand=True, width_chars=1, max_length=self.max_length,
                                   placeholder_text=self.placeholder)
            self.entry.connect("activate", lambda *_args: self.close(has_focus=True))
            field = self.entry

            if self.on_remove is not None and self.text:
                add_css_class(self.entry, "sd-inline-removable")
                remove_button = Gtk.Button(icon_name="sd-dismiss-symbolic", tooltip_text=_("Remove"),
                                           halign=Gtk.Align.END, valign=Gtk.Align.CENTER, focusable=False,
                                           focus_on_click=False)
                add_css_class(remove_button, "flat")
                add_css_class(remove_button, "sd-inline-remove")
                remove_button.connect("clicked", self._on_remove_clicked)
                field = Gtk.Overlay(child=self.entry)
                field.add_overlay(remove_button)

        add_css_class(field, "sd-inline-field")
        self.entry.update_property([Gtk.AccessibleProperty.LABEL], [self.name])
        self.widget.append(field)

        if self.hint:
            self.widget.append(readable_text(new_label(self.hint, css_classes=("sd-t2", "sd-small"), wrap=True)))

        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", self._on_focus_leave)
        self.entry.add_controller(focus_controller)
        # Before the field and the page, that would go back with Esc
        key_controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        key_controller.connect("key-pressed", self._on_key_pressed)
        self.entry.add_controller(key_controller)

        if self.on_open is not None:
            self.on_open()

        self.entry.grab_focus()

        if self.is_long:
            buffer = self.entry.get_buffer()
            buffer.place_cursor(buffer.get_end_iter())
        else:
            self.entry.set_position(-1)

    def save(self):
        """What's written so far, with the field still open."""

        if not self.is_open():
            return

        text = self.get_field_text()

        if text != self.text:
            self.text = text
            self.on_save(text)

    def close(self, is_saved=True, has_focus=False):

        if not self.is_open():
            return

        if self._close_timer is not None:
            GLib.source_remove(self._close_timer)
            self._close_timer = None

        if is_saved:
            self.save()

        self._show_text()

        if has_focus:
            # The field goes away: without this GTK gives the focus to the first button of the window
            self.button.grab_focus()

        if self.on_close is not None:
            self.on_close(self)

    def _on_focus_leave(self, *_args):

        entry = self.entry

        if entry is None or self._close_timer is not None:
            return

        self.save()

        def close():

            if entry is not self.entry:
                self._close_timer = None
                return GLib.SOURCE_REMOVE

            if _is_mouse_pressed(self.widget):
                # What is being clicked would move from under the pointer, and the click would be lost
                return GLib.SOURCE_CONTINUE

            self._close_timer = None
            root = self.widget.get_root()
            focus_widget = root.get_focus() if root is not None else None

            if focus_widget is None or not (focus_widget == entry or focus_widget.is_ancestor(entry)):
                self.close()

            # Otherwise it was only another window, or the menu of the field: it's still being written
            return GLib.SOURCE_REMOVE

        self._close_timer = GLib.timeout_add(50, close)

    def _on_key_pressed(self, _controller, keyval, _keycode, state):

        if keyval == Gdk.KEY_Escape:
            self.close(is_saved=False, has_focus=True)
            return True

        if (self.is_long and keyval in {Gdk.KEY_Return, Gdk.KEY_KP_Enter}
                and state & Gdk.ModifierType.CONTROL_MASK):
            self.close(has_focus=True)
            return True

        return False

    def _on_remove_clicked(self, *_args):
        self.on_remove(self)


def offer_undo(callback):

    if sdnote.Note.current is not None:
        sdnote.Note.current.show(_("Saved"), show_time=sdnote.ACTION_TIME, button_label=_("Undo"), callback=callback)


def save_settings(own_profile, changes, has_undo=True):
    """Saves the settings of your profile that change, {key: value}, and offers to bring back the ones before."""

    before = {}

    for key, value in changes.items():
        section = config.sections["userinfo" if key == "descr" else "souldigger"]
        before[key] = section[key]
        section[key] = value

    config.write_configuration()

    if has_undo:
        offer_undo(lambda: save_settings(own_profile, before, has_undo=False))
    else:
        own_profile.on_edit_undone()


class ProfileEditor:
    """The card on the left of your profile while you edit it, and the two flyouts of the page."""

    def __init__(self, own_profile):

        self.own_profile = own_profile
        self.widget = None
        self.fields = []
        self.likes = []
        self.rule_fields = []
        self.notes = {}
        self.sections_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self._build_about()
        self._build_old_sections()
        self._build_rules()
        self._build_likes()
        self._build_wishes()

    # Saving #

    def commit(self):
        """Closing the page or the program saves what's being written."""

        for field in self.fields + self.rule_fields:
            field.close()

    def apply(self, changes):
        save_settings(self.own_profile, changes)

    # The card #

    def _add_section(self, title, visibility_key=None, spacing=4):

        from pynicotine.gtkgui.sdprofile import section_header  # pylint: disable=import-outside-toplevel

        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
        add_css_class(section, "sd-profile-section")
        header = section_header(title)
        section.append(header)

        if visibility_key is not None:
            note = new_label("", css_classes=("sd-t2", "sd-small"), ellipsize=False)
            header.append(note)
            self.notes[visibility_key] = note
            self.update_note(visibility_key)

        self.sections_box.append(section)
        return section

    def update_note(self, visibility_key):
        """Next to a title, who sees it, only when it isn't "Everyone"."""

        note = self.notes.get(visibility_key)

        if note is not None:
            text = self.own_profile.get_visibility_note(config.sections["souldigger"][visibility_key])
            note.set_label(text or "")
            note.set_visible(bool(text))

    def build_picture(self, picture):
        """The picture with a pencil at its edge, that opens its own editor."""

        overlay = Gtk.Overlay(child=picture, halign=Gtk.Align.CENTER)
        button = Gtk.Button(icon_name="sd-edit-symbolic", tooltip_text=_("Change the picture…"),
                            halign=Gtk.Align.END, valign=Gtk.Align.END)
        add_css_class(button, "sd-inline-badge")
        button.connect("clicked", self.on_change_picture)
        overlay.add_overlay(button)
        return overlay

    def build_city(self, country_and_status):
        """Under your name: the city, that you write, and the rest of the line, that comes by itself."""

        row = Gtk.Box(spacing=4, halign=Gtk.Align.CENTER)
        rest_label = new_label(country_and_status, css_classes=("sd-t2",), wrap=True, xalign=0.5)
        field = InlineField(
            _("Where I live"), get_city(), lambda text: self.apply({"profile_city": text}), _("Where you live"),
            build_content=new_label, max_length=60, has_pencil=False,
            placeholder=_("For example: Barcelona"),
            on_open=lambda: (rest_label.set_visible(False), field.widget.set_size_request(CITY_WIDTH, -1)),
            on_close=lambda _field: (rest_label.set_visible(True), field.widget.set_size_request(-1, -1)))
        add_css_class(field.widget, "sd-inline-city")
        self.fields.append(field)
        row.append(field.widget)
        row.append(rest_label)
        return row

    def _build_about(self):

        section = self._add_section(_("About me"))
        self.about = InlineField(
            _("About me"), get_about(), lambda text: self.apply({"descr": repr(text)}),
            _("Say who you are and what you like"), is_long=True, hint=_("Saved when you leave it. Esc undoes it."))
        self.fields.append(self.about)
        section.append(form_field(self.about.widget))

    def _build_old_sections(self):
        """"More about me" from before, only while it isn't for everyone: joining it with "About me" would publish it,
        so that's up to you."""

        sections = get_sections()

        if not sections:
            return

        from pynicotine.gtkgui.sdprofile import sections_grid  # pylint: disable=import-outside-toplevel

        section = self._add_section(_("More about me"), "profile_sections_visible")
        section.append(sections_grid(sections))

        def on_join(*_args):
            self.apply({"descr": join_sections(get_about(), sections), "profile_sections": []})
            self.own_profile.on_edit_undone()

        def on_remove(*_args):
            self.apply({"profile_sections": []})
            self.own_profile.on_edit_undone()

        buttons = Gtk.Box(spacing=8, margin_top=4)
        join_button = Gtk.Button(label=_("Move to About me"), tooltip_text=_("Then everyone sees it"))
        join_button.connect("clicked", on_join)
        remove_button = Gtk.Button(label=_("Remove"))
        remove_button.connect("clicked", on_remove)
        buttons.append(join_button)
        buttons.append(remove_button)
        section.append(buttons)

    def _build_rules(self):

        section = self._add_section(_("My rules"), "profile_rules_visible")
        self.rules_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        section.append(form_field(self.rules_box))

        for rule in get_rules():
            self._add_rule(rule)

        self.add_rule_button = Gtk.Button(child=icon_and_label("sd-add-symbolic", _("Add a rule")),
                                          halign=Gtk.Align.START)
        add_css_class(self.add_rule_button, "flat")
        add_css_class(self.add_rule_button, "sd-inline-add")
        self.add_rule_button.connect("clicked", self.on_add_rule)
        section.append(self.add_rule_button)
        self._update_add_rule()

    def _add_rule(self, text):

        from pynicotine.gtkgui.sdprofile import rule_row  # pylint: disable=import-outside-toplevel

        field = InlineField(_("My rules"), text, self._save_rules, _("Add a rule"), build_content=rule_row,
                            on_remove=self.on_remove_rule, on_close=self._on_rule_closed,
                            placeholder=_("For example: Ask before taking a whole discography"))
        self.rule_fields.append(field)
        self.rules_box.append(field.widget)
        return field

    def _save_rules(self, *_args):
        self.apply({"profile_rules": [field.text for field in self.rule_fields if field.text]})

    def _update_add_rule(self):
        self.add_rule_button.set_visible(
            len(self.rule_fields) < MAX_RULES and all(field.text or not field.is_open() for field in self.rule_fields))
        self.rules_box.set_visible(bool(self.rule_fields))

    def _on_rule_closed(self, field):
        """A rule left without a text goes away."""

        if not field.text and field in self.rule_fields:
            root = field.widget.get_root()
            focus_widget = root.get_focus() if root is not None else None
            has_focus = focus_widget is not None and focus_widget.is_ancestor(field.widget)
            self.rule_fields.remove(field)
            self._update_add_rule()

            if has_focus:
                self.add_rule_button.grab_focus()

            self.rules_box.remove(field.widget)

        self._update_add_rule()

    def on_add_rule(self, *_args):

        field = self._add_rule("")
        self.rules_box.set_visible(True)
        field.open()
        self._update_add_rule()

    def on_remove_rule(self, field):

        field.entry.set_text("")
        field.close(has_focus=True)

    def _build_likes(self):
        """Your Likes on Soulseek: the artists you share most come by themselves, and what you add."""

        section = self._add_section(_("Likes"), spacing=8)
        self.likes_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)  # its height follows the width it has
        section.append(self.likes_box)
        self.like_field = InlineField(_("Likes"), "", self.on_add_like, _("Add an artist or a genre"), max_length=100,
                                      on_close=self._on_like_closed)
        self.fields.append(self.like_field)
        section.append(form_field(self.like_field.widget))
        self._fill_likes()

    def _fill_likes(self):

        from pynicotine.gtkgui.sddiscover import create_removable_chip  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sddiscover import create_wrap_box  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sddiscover import get_like_name  # pylint: disable=import-outside-toplevel

        clear_box(self.likes_box)
        self.likes = list(config.sections["interests"]["likes"])
        wrap_box = create_wrap_box()

        if hasattr(wrap_box, "set_natural_line_length"):
            wrap_box.set_natural_line_length(200)

        for key in self.likes:
            wrap_box.append(create_removable_chip(get_like_name(key), _("Remove"), self.on_remove_like, key))

        self.likes_box.append(wrap_box)
        self.likes_box.set_visible(bool(self.likes))

    def _change_like(self, key, name, is_added, has_undo=True):

        self.own_profile.save_like(key, name, is_added)

        if has_undo:
            offer_undo(lambda: self._change_like(key, name, not is_added, has_undo=False))

        # Your Likes change in the next turn of the main loop
        idle_add(self._on_likes_changed)

    def _on_likes_changed(self):
        self._fill_likes()
        return GLib.SOURCE_REMOVE

    def on_add_like(self, text):

        from pynicotine.sdtastes import like_key  # pylint: disable=import-outside-toplevel

        key = like_key(text)

        if text and key not in config.sections["interests"]["likes"]:
            self._change_like(key, text, is_added=True)

    def _on_like_closed(self, field):
        """The name is already a chip: the field starts again from nothing."""

        if field.text:
            had_focus = field.button.has_focus()
            field.text = ""
            field._show_text()  # pylint: disable=protected-access

            if had_focus:
                field.button.grab_focus()

    def on_remove_like(self, button, key):

        from pynicotine.gtkgui.sddiscover import get_like_name  # pylint: disable=import-outside-toplevel

        button.set_has_tooltip(False)
        name = get_like_name(key)
        self.like_field.button.grab_focus()
        self._change_like(key, name, is_added=False)

    def _build_wishes(self):
        """"Looking for" is written in Wishes: here the same chips others see, and the way there."""

        from pynicotine.gtkgui.sdprofile import chips  # pylint: disable=import-outside-toplevel

        wishes = get_profile_wishes()
        section = self._add_section(_("Looking for"), "profile_wishes_visible", spacing=8 if wishes else 4)

        if wishes:
            section.append(chips(wishes))
            link = self.own_profile.create_link(_("Open Wishes"), self.own_profile.on_open_wishes)
            link.set_halign(Gtk.Align.START)
            add_css_class(link, "sd-dash-link-start")
            section.append(link)
        else:
            section.append(self.own_profile.text_with_link(
                _("You have no Wishes yet."), _("Open Wishes"), self.own_profile.on_open_wishes))

    def on_change_picture(self, *_args):
        self.own_profile.on_choose_picture()


class WhoSeesFlyout:
    """Who sees each part of your profile, all in one place."""

    PARTS = ("profile_city_visible", "profile_rules_visible", "profile_wishes_visible",
             "profile_recommended_visible", "profile_collection_visible")
    # So that it stays as wide with a longer option chosen, and when the boxes of the collection come
    WIDTH = 304

    def __init__(self, on_changed):

        self.on_changed = on_changed
        self.dropdowns = {}
        self.checks = {}
        self._is_updating = False
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.widget.set_size_request(self.WIDTH, -1)

        # What can't be chosen is said first: it's why it isn't in the list
        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        header.append(new_label(_("Who sees it"), css_classes=("sd-box-title",)))
        label = new_label(_("Picture, “About me” and “Likes”: always everyone."), css_classes=("sd-t2", "sd-small"),
                          wrap=True)
        label.set_max_width_chars(1)
        label.set_hexpand(True)
        header.append(label)
        self.widget.append(header)

        # Each drop-down beside its text, not across the box. "My collection" is the only one with more to choose, so
        # it goes last: its boxes come and go without moving the others
        grid = Gtk.Grid(column_spacing=16, row_spacing=8)

        titles = {
            "profile_city_visible": _("Where I live"), "profile_rules_visible": _("My rules"),
            "profile_wishes_visible": _("Looking for"), "profile_recommended_visible": _("Albums I recommend"),
            "profile_collection_visible": _("My collection")}

        for position, key in enumerate(self.PARTS):
            title = titles[key]
            dropdown = create_dropdown([_("Everyone"), _("People I follow"), _("Only me")], halign=Gtk.Align.START)
            dropdown.update_property([Gtk.AccessibleProperty.LABEL], [title])
            dropdown.connect("notify::selected", self._on_selected, key)
            self.dropdowns[key] = dropdown
            grid.attach(new_label(title, ellipsize=False), 0, position, 1, 1)
            grid.attach(dropdown, 1, position, 1, 1)

        self.widget.append(grid)
        self.widget.append(self._build_collection_parts())
        self.update()

    def _build_collection_parts(self):
        """What the summary of your collection says, only there when somebody sees it."""

        self.collection_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        checks = Gtk.Box(spacing=16)
        add_css_class(checks, "sd-inline-checks")

        for key, title, tooltip in (
            ("profile_collection_size", _("Size and formats"),
             _("How many files and albums, how much they take up and the main format")),
            ("profile_collection_genres", _("Genres"), _("The three you share most")),
            ("profile_collection_artists", _("Artists"), _("The five you have most files of"))
        ):
            check = Gtk.CheckButton(label=title, tooltip_text=tooltip, halign=Gtk.Align.START)
            check.connect("toggled", self._on_toggled, key)
            checks.append(check)
            self.checks[key] = check

        self.collection_box.append(checks)
        self.collection_box.append(new_label(_("Folders with a lock never count."), css_classes=("sd-t2", "sd-small")))
        return self.collection_box

    def update(self):

        options = config.sections["souldigger"]
        self._is_updating = True

        for key, dropdown in self.dropdowns.items():
            value = options.get(key, "everyone")
            dropdown.set_selected(VISIBILITY.index(value) if value in VISIBILITY else 0)

        for key, check in self.checks.items():
            check.set_active(bool(options[key]))

        self.collection_box.set_visible(options["profile_collection_visible"] != "nobody")
        self._is_updating = False

    def _save(self, key, value):

        if self._is_updating:
            return

        config.sections["souldigger"][key] = value
        config.write_configuration()
        self.collection_box.set_visible(config.sections["souldigger"]["profile_collection_visible"] != "nobody")
        self.on_changed(key)

    def _on_selected(self, dropdown, _pspec, key):
        self._save(key, VISIBILITY[dropdown.get_selected()])

    def _on_toggled(self, check, key):
        self._save(key, check.get_active())


class SeenByOthersFlyout:
    """Your profile as others see it, with Digsikah and with the other programs, that only show text."""

    WIDTH = 328
    MAX_HEIGHT = 520

    def __init__(self, own_profile):

        self.own_profile = own_profile
        self.program = "digsikah"
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        header = Gtk.Box(spacing=12)
        header.append(new_label(_("How others see you"), css_classes=("sd-box-title",), hexpand=True))
        # pylint: disable-next=protected-access
        self.selector = own_profile._segmented(
            (("digsikah", "Digsikah"), ("others", _("Other programs"))), self.program, self._on_toggled)
        self.selector.set_tooltip_text(_("The other Soulseek programs only show text"))
        header.append(self.selector)
        self.widget.append(header)
        self.preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scrolled = Gtk.ScrolledWindow(child=self.preview_box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      propagate_natural_height=True, max_content_height=self.MAX_HEIGHT)
        scrolled.set_size_request(self.WIDTH, -1)
        self.widget.append(scrolled)

    def _on_toggled(self, button, _pspec, _box, value):

        if button.get_active() and value != self.program:
            self.program = value
            self.update()

    def update(self):
        """As someone you follow, who sees the most."""

        from pynicotine.sdprofiletext import build_profile_text  # pylint: disable=import-outside-toplevel

        text = build_profile_text("", followed=True)
        clear_box(self.preview_box)

        if self.program == "others":
            card = self.own_profile.build_text_preview(text)
        else:
            card = self.own_profile.build_preview(
                core.users.login_username or config.sections["server"]["login"] or "—", text,
                list(config.sections["interests"]["likes"]))

        remove_css_class(card, "sd-card")
        card.set_can_target(False)  # a picture of the card, not to be used
        self.preview_box.append(card)

        if "following" in {config.sections["souldigger"].get(key) for key in WhoSeesFlyout.PARTS}:
            self.preview_box.append(new_label(_("This is how the people you follow see it."),
                                              css_classes=("sd-t2", "sd-small"), wrap=True))


def create_flyout_button(icon_name, text, flyout, on_open=None):
    """A button of the page with its flyout. Without room, only its icon."""

    popover = Gtk.Popover(child=flyout.widget, halign=Gtk.Align.END)
    add_css_class(popover, "sd-dash-flyout")
    content = icon_and_label(icon_name, text)
    button = Gtk.MenuButton(child=content, popover=popover, always_show_arrow=False, valign=Gtk.Align.CENTER)
    button.update_property([Gtk.AccessibleProperty.LABEL], [text])
    button.sd_label = content.get_last_child()

    if on_open is not None:
        popover.connect("show", lambda *_args: on_open())

    return button


def remove_cover_button(callback):
    """The ✕ on the cover of an album you recommend."""

    button = Gtk.Button(icon_name="sd-dismiss-symbolic", tooltip_text=_("Remove from the profile"),
                        halign=Gtk.Align.END, valign=Gtk.Align.START, margin_top=4, margin_end=4)
    add_css_class(button, "sd-inline-badge")
    add_css_class(button, "sd-inline-badge-small")
    button.connect("clicked", callback)
    return button
