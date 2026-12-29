# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Edit profile: your own profile, where each thing is edited right where it's read. What can be clicked has a soft
background. Every change is saved when you leave the field, with "Undo" for a moment; Esc leaves it as it was. Who sees
each part is said, and chosen, at the right of its title; how others see it all is a flyout at the top."""

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.widgets import sdnote
from pynicotine.gtkgui.widgets.sdclamp import form_field
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import set_flyout_gap
from pynicotine.sdprofiletext import get_city
from pynicotine.sdprofiletext import get_profile_wishes
from pynicotine.sdprofiletext import get_recommended
from pynicotine.sdprofiletext import get_rules
from pynicotine.sdprofiletext import get_sections
from pynicotine.sdprofiletext import join_sections
from pynicotine.utils import unescape

VISIBILITY = ("everyone", "following", "nobody")
VISIBILITY_ICONS = {"everyone": "sd-eye-symbolic", "following": "sd-users-symbolic", "nobody": "sd-eye-off-symbolic"}
VISIBILITY_KEYS = ("profile_city_visible", "profile_rules_visible", "profile_wishes_visible",
                   "profile_recommended_visible", "profile_collection_visible")
MAX_RULES = 10
CITY_WIDTH = 200
LONG_FIELD_HEIGHT = 72


def icon_and_label(icon_name, text):

    content = Gtk.Box(spacing=8)
    content.append(Gtk.Image(icon_name=icon_name))
    content.append(Gtk.Label(label=text))
    return content


def get_visibility_text(value):
    return {"following": _("Those you follow"), "nobody": _("Only you")}.get(value, _("Everyone"))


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


def is_in_open_field(widget):

    while widget is not None:
        field = getattr(widget, "sd_inline_field", None)

        if field is not None:
            return field.is_open()

        widget = widget.get_parent()

    return False


class InlineField:
    """A text that is read, and becomes a field in the same place with a click or Enter. Without a text there's only
    "+ add_text". on_save(text) is called when you leave it with another text."""

    def __init__(self, name, text, on_save, add_text, build_content=None, is_long=False, max_length=0, on_remove=None,
                 on_open=None, on_close=None, hint=None, has_pencil=True, placeholder="", create_footer=None):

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
        self.create_footer = create_footer  # what goes with the text, only while it's being written
        self.entry = None
        self.button = None
        self._close_timer = None
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.widget.sd_inline_field = self
        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", self._on_focus_leave)
        self.widget.add_controller(focus_controller)
        # Before the field and the page, that would go back with Esc
        key_controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        key_controller.connect("key-pressed", self._on_key_pressed)
        self.widget.add_controller(key_controller)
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
            # In the middle as a whole: a line alone is lower than the button, and its icons would stay at the top
            row = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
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

        if self.create_footer is not None:
            self.widget.append(self.create_footer())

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

            if focus_widget is None or not focus_widget.is_ancestor(self.widget):
                self.close()

            # Otherwise it was only another window, or the menu of the field: it's still being written
            return GLib.SOURCE_REMOVE

        self._close_timer = GLib.timeout_add(50, close)

    def _on_key_pressed(self, _controller, keyval, _keycode, state):

        root = self.widget.get_root()
        focus_widget = root.get_focus() if root is not None else None

        if not self.is_open() or (focus_widget is not None and focus_widget.get_ancestor(Gtk.Popover) is not None):
            # Esc closes the menu, not the field
            return False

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


class VisibilityTag:
    """Who sees a part of your profile, at the right of its title: an icon and a grey word, with a short menu to change
    it. The menu of your collection also says what they see of it."""

    PARTS = ("profile_collection_size", "profile_collection_genres", "profile_collection_artists")

    def __init__(self, own_profile, key, menu_align=Gtk.Align.END):

        self.own_profile = own_profile
        self.key = key
        self.menu_align = menu_align
        self.icon = Gtk.Image()
        self.label = Gtk.Label()
        content = Gtk.Box(spacing=4)
        content.append(self.icon)
        content.append(self.label)
        arrow = Gtk.Image(icon_name="sd-chevron-down-symbolic", margin_start=2)  # 8 px with what the drawing leaves
        add_css_class(arrow, "sd-visibility-arrow")
        content.append(arrow)
        self.widget = Gtk.MenuButton(child=content, always_show_arrow=False, valign=Gtk.Align.CENTER)
        add_css_class(self.widget, "sd-visibility-tag")

        group = Gio.SimpleActionGroup()
        self.who_action = Gio.SimpleAction.new_stateful("who", GLib.VariantType("s"), GLib.Variant("s", "everyone"))
        self.who_action.connect("activate", self._on_who)
        group.add_action(self.who_action)
        self.part_actions = {}

        for part_key in self.PARTS if key == "profile_collection_visible" else ():
            action = Gio.SimpleAction.new_stateful(part_key, None, GLib.Variant("b", False))
            action.connect("activate", self._on_part)
            group.add_action(action)
            self.part_actions[part_key] = action

        self.widget.insert_action_group("visibility", group)
        self.update()

    def update(self):

        options = config.sections["souldigger"]
        value = options.get(self.key)
        value = value if value in VISIBILITY else "everyone"
        text = get_visibility_text(value)
        self.icon.set_from_icon_name(VISIBILITY_ICONS[value])
        self.label.set_label(text)
        self.who_action.set_state(GLib.Variant("s", value))
        menu = Gio.Menu()

        for choice in VISIBILITY:
            menu.append(get_visibility_text(choice), f"visibility.who::{choice}")

        tooltip = _("Who sees it")

        if self.part_actions and value != "nobody":
            section = Gio.Menu()

            for part_key, title in zip(self.PARTS, (_("Size and formats"), _("Genres"), _("Artists"))):
                self.part_actions[part_key].set_state(GLib.Variant("b", bool(options[part_key])))
                section.append(title, f"visibility.{part_key}")

            menu.append_section(_("What they see"), section)
            tooltip = _("Folders with a lock never count.")

        self.widget.set_menu_model(menu)
        self.widget.set_tooltip_text(tooltip)
        self.widget.update_property([Gtk.AccessibleProperty.LABEL], [f"{_('Who sees it')}: {text}"])
        popover = self.widget.get_popover()
        popover.set_has_arrow(False)
        popover.set_halign(self.menu_align)
        set_flyout_gap(popover)

    def _save(self, key, value):

        if config.sections["souldigger"].get(key) == value:
            return

        save_settings(self.own_profile, {key: value})
        # Not while the menu that is closing is still there
        idle_add(self._on_saved)

    def _on_saved(self):
        self.update()
        self.own_profile.on_visibility_changed(self.key)
        return GLib.SOURCE_REMOVE

    def _on_who(self, _action, parameter):
        self._save(self.key, parameter.get_string())

    def _on_part(self, action, _parameter):
        self._save(action.get_name(), not action.get_state().get_boolean())


class ProfileEditor:
    """The card on the left of your profile while you edit it."""

    def __init__(self, own_profile):

        self.own_profile = own_profile
        self.widget = None
        self.fields = []
        self.likes = []
        self.rule_fields = []
        self.sections_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        self._build_about()
        self._build_old_sections()
        self._build_rules()
        self._build_likes()
        self._build_wishes()
        self._build_recommended()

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
            header.append(VisibilityTag(self.own_profile, visibility_key).widget)

        self.sections_box.append(section)
        return section

    def build_picture(self, picture):
        """The picture with a pencil at its edge, that opens its own editor."""

        overlay = Gtk.Overlay(child=picture, halign=Gtk.Align.CENTER)
        button = Gtk.Button(icon_name="sd-edit-symbolic", tooltip_text=_("Change the picture…"),
                            halign=Gtk.Align.END, valign=Gtk.Align.END)
        add_css_class(button, "sd-inline-badge")
        button.connect("clicked", self.on_change_picture)
        overlay.add_overlay(button)
        return overlay

    def build_city(self, country):
        """Under your name: the city, that you write, and the country, that comes by itself. Who sees the city goes
        with it, only while it's being written."""

        row = Gtk.Box(spacing=4, halign=Gtk.Align.CENTER)
        country_label = new_label(country, css_classes=("sd-t2",), wrap=True)
        country_label.set_visible(bool(country))

        def create_footer():
            tag = VisibilityTag(self.own_profile, "profile_city_visible", Gtk.Align.CENTER)
            tag.widget.set_halign(Gtk.Align.CENTER)
            return tag.widget

        def on_open():
            country_label.set_visible(False)
            field.widget.set_size_request(CITY_WIDTH, -1)

        def on_close(_field):
            country_label.set_visible(bool(country))
            field.widget.set_size_request(-1, -1)

        field = self.city = InlineField(
            _("Where I live"), get_city(), lambda text: self.apply({"profile_city": text}), _("Where you live"),
            build_content=new_label, max_length=60, has_pencil=False, placeholder=_("For example: Barcelona"),
            on_open=on_open, on_close=on_close, create_footer=create_footer)
        add_css_class(field.widget, "sd-inline-city")
        self.fields.append(field)
        row.append(field.widget)
        row.append(country_label)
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

        if _is_mouse_pressed(self.likes_box):
            # Leaving the field added what was written, and the ✕ being clicked would go away before the click
            GLib.timeout_add(50, self._on_likes_changed)
            return GLib.SOURCE_REMOVE

        self._fill_likes()
        return GLib.SOURCE_REMOVE

    def on_add_like(self, text):

        from pynicotine.sdtastes import like_key  # pylint: disable=import-outside-toplevel

        key = like_key(text)

        if not text:
            return

        if key in config.sections["interests"]["likes"]:
            sdnote.show_note(_("“%s” is already there") % text, sdnote.INFO_ICON)
            return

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
        # Still open when its ✕ is clicked right after writing: it only closes once the mouse button is up
        self.like_field.close()
        self.like_field.button.grab_focus()
        self._change_like(key, name, is_added=False)

    def _build_wishes(self):
        """"Looking for" is written in Wishes: here the same chips others see, and the way there."""

        from pynicotine.gtkgui.sdprofile import chips  # pylint: disable=import-outside-toplevel

        wishes = get_profile_wishes()

        if not wishes:
            return

        section = self._add_section(_("Looking for"), "profile_wishes_visible", spacing=8)
        section.append(chips(wishes))
        link = self.own_profile.create_link(_("Open Wishes"), self.own_profile.on_open_wishes)
        link.set_halign(Gtk.Align.START)
        add_css_class(link, "sd-dash-link-start")
        section.append(link)

    def _build_recommended(self):
        """The albums you recommend, until there are some: then they're on the right, by their cover."""

        self.recommended_tag = VisibilityTag(self.own_profile, "profile_recommended_visible")
        self.recommended_section = self._add_section(_("Albums I recommend"))
        self.recommended_section.get_first_child().append(self.recommended_tag.widget)
        self.recommended_section.append(self.own_profile.create_add_recommended())

    def update_recommended(self):
        self.recommended_section.set_visible(not get_recommended())
        self.recommended_tag.update()

    def on_change_picture(self, *_args):
        self.own_profile.on_choose_picture()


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

        if "following" in {config.sections["souldigger"].get(key) for key in VISIBILITY_KEYS}:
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
