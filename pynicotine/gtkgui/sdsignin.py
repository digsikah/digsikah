# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Signing out of your Soulseek account, and signing in with the same or with another one."""

from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import OptionDialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sdkeyboard import label_control
from pynicotine.gtkgui.sdlayout import use_own_peek_icon
from pynicotine.gtkgui.widgets.theme import add_css_class


def ask_to_sign_out(application):
    """The password can't be recovered, and signing out forgets it: it asks first."""

    def on_response(_dialog, response_id, _data):
        if response_id == "sign-out":
            core.users.log_out()
            chrome = getattr(application.window, "sd_chrome", None)

            if chrome is not None:
                chrome.update_me_button()

            SignInDialog(application).present()

    OptionDialog(
        application=application,
        title=_("Sign out of %s?") % config.sections["server"]["login"],
        message=_("You'll need the password to come back, and Soulseek can't recover it: write it down first.") + "\n\n"
        + _("Transfers stop. Your chats and the people you follow stay here, and whoever signs in next will see them."),
        buttons=[("cancel", _("Cancel")), ("sign-out", _("Sign out"))],
        callback=on_response
    ).present()


class SignInDialog(Dialog):

    def __init__(self, application, invalid_password=False, invalid_username=False):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, width_request=288)
        username = config.sections["server"]["login"]
        has_error = invalid_password or invalid_username

        if has_error:
            error_label = Gtk.Label(
                label=(_("This username already exists and the password is wrong.") if invalid_password else
                       _("This username isn't valid: only letters (A-Z), numbers and spaces.")),
                xalign=0, wrap=True, max_width_chars=1)
            add_css_class(error_label, "error")
            add_css_class(error_label, "sd-small")
            box.append(error_label)

        self.username_entry = Gtk.Entry(max_length=core.users.USERNAME_MAX_LENGTH, hexpand=True)
        self.password_entry = Gtk.PasswordEntry(show_peek_icon=True, hexpand=True)
        use_own_peek_icon(self.password_entry)
        self._add_field(box, _("Username"), self.username_entry)
        self._add_field(box, _("Password"), self.password_entry)

        note = Gtk.Label(label=_("If the username doesn't exist, it's created with this password."),
                         xalign=0, wrap=True, max_width_chars=1)
        add_css_class(note, "sd-t2")
        add_css_class(note, "sd-small")
        box.append(note)

        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())
        self.sign_in_button = Gtk.Button(label=_("Sign in"))
        add_css_class(self.sign_in_button, "suggested-action")
        self.sign_in_button.connect("clicked", self.on_sign_in)

        super().__init__(
            application=application,
            content_box=sd_content_dialog_box(
                _("Sign in to Soulseek"), box, (self.sign_in_button, cancel_button)),
            default_button=self.sign_in_button,
            show_callback=self.on_show,
            title=_("Sign in to Soulseek"),
            resizable=False
        )
        sd_content_dialog_finish(self)

        for entry in (self.username_entry, self.password_entry):
            entry.connect("changed", self.on_changed)
            entry.connect("activate", self.on_sign_in)

        if has_error:
            self.username_entry.set_text(username)
            self.username_entry.select_region(0, 0)

        self.on_changed()

    def on_show(self, *_args):

        if self.username_entry.get_text():
            self.password_entry.grab_focus()
            self.username_entry.select_region(0, 0)  # what isn't being written doesn't look selected
        else:
            self.username_entry.grab_focus()

    @staticmethod
    def _add_field(box, caption, control):

        field = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        caption_label = Gtk.Label(label=caption, xalign=0)
        add_css_class(caption_label, "sd-dialog-label")
        field.append(caption_label)
        field.append(control)
        box.append(field)
        label_control(control, caption_label)

    def on_changed(self, *_args):
        self.sign_in_button.set_sensitive(
            bool(self.username_entry.get_text().strip() and self.password_entry.get_text()))

    def on_sign_in(self, *_args):

        if not self.sign_in_button.get_sensitive():
            return

        core.users.log_in_as(self.username_entry.get_text().strip(), self.password_entry.get_text())
        self.close()
