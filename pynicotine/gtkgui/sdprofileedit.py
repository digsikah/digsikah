# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""«Edit profile» (D-602): every field of what others read in one dialog, each with who sees it, as GitHub's
«Edit profile». Nothing changes until you save."""

import os

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import unescape

VISIBILITY = ("everyone", "following", "nobody")


def _label(text, css_classes=(), wrap=False, hexpand=False):

    label = Gtk.Label(label=text, xalign=0, wrap=wrap, hexpand=hexpand)

    if wrap:
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    else:
        label.set_ellipsize(Pango.EllipsizeMode.END)

    for css_class in css_classes:
        add_css_class(label, css_class)

    return label


def _visibility_text(value):
    return {"everyone": _("Everyone"), "following": _("People I follow"), "nobody": _("Only me")}[value]


class EditProfileDialog(Dialog):

    WIDTH = 560

    def __init__(self, own_profile):

        from pynicotine.sdprofiletext import get_city  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import get_profile_wishes  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import get_rules  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import get_sections  # pylint: disable=import-outside-toplevel

        self.own_profile = own_profile
        self.application = own_profile.users_view.window.application
        options = config.sections["souldigger"]
        self.recommended = list(options["profile_recommended"])
        self.visibility_dropdowns = {}

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20, margin_start=24, margin_end=24,
                      margin_bottom=24)
        title_label = Gtk.Label(label=_("Edit profile"), xalign=0)
        add_css_class(title_label, "sd-dialog-title")

        # About me: everyone reads it, in any Soulseek program; it can't be hidden
        self.about_view = self._text_view(unescape(config.sections["userinfo"]["descr"] or "").strip(), lines=5)
        box.append(self._field(_("About me"), None, self._scrolled(self.about_view, 5),
                               _("Others see this text in your profile, in any Soulseek program.")))

        self.city_entry = Gtk.Entry(text=get_city(), max_length=60, hexpand=True)
        box.append(self._field(_("Where I live"), "profile_city_visible", self.city_entry,
                               _("Others see it under your name. Leave it empty to show only your country.")))

        current = "\n".join(f"{title}: {text}" if title and text else (title or text)
                            for title, text in get_sections())
        self.sections_view = self._text_view(current, lines=3)
        box.append(self._field(_("More about me"), "profile_sections_visible", self._scrolled(self.sections_view, 3),
                               _("One per line, as “Title: text”.")))

        self.rules_view = self._text_view("\n".join(get_rules()), lines=3)
        box.append(self._field(_("My rules"), "profile_rules_visible", self._scrolled(self.rules_view, 3),
                               _("One rule per line. Others read them in your profile.")))

        self.recommended_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.add_button = Gtk.Button(child=own_profile._icon_and_label(  # pylint: disable=protected-access
            "sd-add-symbolic", _("Add…")), halign=Gtk.Align.START)
        add_css_class(self.add_button, "flat")
        add_css_class(self.add_button, "sd-profile-add")
        self.add_button.connect("clicked", self.on_add_recommended)
        recommended_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        recommended_content.append(self.recommended_box)
        recommended_content.append(self.add_button)
        box.append(self._field(_("Albums I recommend"), "profile_recommended_visible", recommended_content,
                               _("Up to five of your shared folders, to show others where to start.")))
        self._fill_recommended()

        # «Looking for» is written in Wishes: here only who sees it, and the way there
        wishes = get_profile_wishes()
        wishes_content = Gtk.Box(spacing=8)
        wishes_text = " · ".join(wishes) if wishes else _("Your Wishes show up here, so others know what you're after.")
        wishes_content.append(_label(wishes_text, css_classes=() if wishes else ("sd-t2",), wrap=True, hexpand=True))
        wishes_button = Gtk.Button(child=own_profile._icon_and_label(  # pylint: disable=protected-access
            "sd-star-symbolic", _("Open Wishes")), valign=Gtk.Align.START)
        wishes_button.connect("clicked", self.on_open_wishes)
        wishes_content.append(wishes_button)
        box.append(self._field(_("Looking for"), "profile_wishes_visible", wishes_content, _("From your Wishes")))

        scrolled = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                      max_content_height=520, child=box)

        save_button = Gtk.Button(label=_("_Save"), use_underline=True)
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

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        title_box = Gtk.Box(margin_start=24, margin_end=24, margin_bottom=12)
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

    # Building #

    @staticmethod
    def _text_view(text, lines):

        view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, top_margin=6, bottom_margin=6,
                            left_margin=8, right_margin=8)
        view.get_buffer().set_text(text)
        add_css_class(view, "sd-report-text")  # the same box as «Report a problem»
        view.lines = lines
        return view

    @staticmethod
    def _scrolled(view, lines):

        scrolled = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=view,
                                      min_content_height=lines * 22 + 12)
        return scrolled

    def _field(self, title, visibility_key, control, hint=None):
        """A title, who sees it at the right (a dropdown, as Windows 11's ComboBox), the control and a grey
        hint under it."""

        field = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        header = Gtk.Box(spacing=8)
        header.append(_label(title, css_classes=("sd-wizard-field-title",), hexpand=True))

        if visibility_key is not None:
            current = config.sections["souldigger"].get(visibility_key, "everyone")

            if current not in VISIBILITY:
                current = "everyone"

            dropdown = Gtk.DropDown.new_from_strings([_visibility_text(value) for value in VISIBILITY])
            dropdown.set_selected(VISIBILITY.index(current))
            dropdown.set_valign(Gtk.Align.CENTER)
            dropdown.set_tooltip_text(_("Who sees it: %s") % _visibility_text(current))
            dropdown.connect("notify::selected", self.on_visibility_changed)
            self.visibility_dropdowns[visibility_key] = dropdown
            header.append(dropdown)

        field.append(header)
        field.append(control)

        if hint:
            field.append(_label(hint, css_classes=("sd-t2", "sd-small"), wrap=True))

        return field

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
            remove_button = Gtk.Button(icon_name="sd-dismiss-symbolic", tooltip_text=_("Remove from the profile"),
                                       valign=Gtk.Align.CENTER)
            add_css_class(remove_button, "flat")
            add_css_class(remove_button, "sd-icon-button")
            remove_button.connect("clicked", self.on_remove_recommended, folder_path)
            row.append(remove_button)
            self.recommended_box.append(row)

        self.add_button.set_visible(len(self.recommended) < MAX_RECOMMENDED)

    # Events #

    @staticmethod
    def on_visibility_changed(dropdown, *_args):
        dropdown.set_tooltip_text(_("Who sees it: %s") % _visibility_text(VISIBILITY[dropdown.get_selected()]))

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

    def on_remove_recommended(self, _button, folder_path):

        if folder_path in self.recommended:
            self.recommended.remove(folder_path)

        self._fill_recommended()

    def on_open_wishes(self, *_args):
        self.close()
        self.own_profile.on_open_wishes()

    @staticmethod
    def _text(view):
        buffer = view.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)

    def on_save(self, *_args):

        visibility = {key: VISIBILITY[dropdown.get_selected()]
                      for key, dropdown in self.visibility_dropdowns.items()}
        self.own_profile.save_profile(
            about=self._text(self.about_view),
            city=self.city_entry.get_text(),
            rules=self._text(self.rules_view),
            sections=self._text(self.sections_view),
            recommended=[os.path.normpath(path) for path in self.recommended],
            visibility=visibility
        )
        self.close()
