# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Signing out of your Soulseek account, and signing in with the same or with another one."""

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdlayout import use_own_peek_icon
from pynicotine.gtkgui.widgets.dialogs import OptionDialog
from pynicotine.gtkgui.widgets.sdkeyboard import label_control
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.gtkgui.widgets.theme import add_css_class


def create_sign_out_dialog(application):
    """The password can't be recovered, and signing out forgets it: it asks first."""

    def on_response(_dialog, response_id, _data):
        if response_id == "sign-out":
            core.users.log_out()
            chrome = getattr(application.window, "sd_chrome", None)

            if chrome is not None:
                chrome.update_me_button()

            application.on_fast_configure()

    return OptionDialog(
        application=application,
        title=_("Sign out of %s?") % config.sections["server"]["login"],
        message=_("Write down your password: Soulseek can't recover it. Whoever signs in next will see your chats."),
        buttons=[("cancel", _("Cancel")), ("sign-out", _("Sign out"))],
        callback=on_response
    )


class SignInPage(Gtk.Box):
    """Takes the place of everything under the title bar while nobody is signed in: with the program in sight behind a
    dialog, it looked as if signing out hadn't worked. "Continue offline" goes back to the program."""

    CONNECT_TIMEOUT = 15

    def __init__(self, application, continue_callback):

        super().__init__(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=True, vexpand=True)

        self.application = application
        self.is_connecting = False
        self._timer_id = None

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, width_request=352)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-sign-in")

        title_label = Gtk.Label(label=_("Sign in to Soulseek"), xalign=0, margin_bottom=4)
        add_css_class(title_label, "sd-subtitle")
        card.append(title_label)

        self.username_entry = Gtk.Entry(max_length=core.users.USERNAME_MAX_LENGTH, hexpand=True)
        self.password_entry = Gtk.PasswordEntry(show_peek_icon=True, hexpand=True)
        use_own_peek_icon(self.password_entry)

        self.note_label = self._create_text(_("If the username doesn't exist, a new account is created."))
        add_css_class(self.note_label, "sd-t2")
        self.username_error, self.username_error_label = self._create_error()
        self.password_error, self.password_error_label = self._create_error()

        card.append(self._create_field(
            _("Username"), self.username_entry, self.note_label, self.username_error))
        card.append(self._create_field(_("Password"), self.password_entry, self.password_error))

        # While it connects, a spinner in the place of the text: the button keeps its width
        self.spinner = Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.button_stack = Gtk.Stack()
        self.button_stack.add_named(Gtk.Label(label=_("Sign in")), "text")
        self.button_stack.add_named(self.spinner, "spinner")
        self.sign_in_button = Gtk.Button(child=self.button_stack)
        self.sign_in_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Sign in")])
        add_css_class(self.sign_in_button, "suggested-action")
        self.sign_in_button.connect("clicked", self.on_sign_in)
        self.continue_button = Gtk.Button(label=_("Continue offline"))
        self.continue_button.connect("clicked", lambda *_args: continue_callback())

        buttons = Gtk.Box(spacing=8, margin_top=12)
        buttons.append(self.sign_in_button)
        buttons.append(self.continue_button)
        card.append(buttons)
        self.append(card)

        for entry in (self.username_entry, self.password_entry):
            entry.connect("changed", self.on_changed)
            entry.connect("activate", self.on_sign_in)

        for event_name in ("server-connect-failed", "server-disconnect"):
            events.connect(event_name, self.on_connect_failed)

    @staticmethod
    def _create_text(text=""):

        label = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=1, hexpand=True)
        add_css_class(label, "sd-small")
        return label

    def _create_error(self):

        box = Gtk.Box(spacing=8, visible=False)
        add_css_class(box, "error")
        label = self._create_text()
        box.append(Gtk.Image(icon_name="sd-error-circle-symbolic", pixel_size=16, valign=Gtk.Align.START))
        box.append(label)
        return box, label

    @staticmethod
    def _create_field(caption, control, *texts):

        field = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        caption_label = Gtk.Label(label=caption, xalign=0)
        add_css_class(caption_label, "sd-wizard-field-title")
        field.append(caption_label)
        field.append(control)
        label_control(control, caption_label)

        for text in texts:
            text.set_margin_top(4)
            field.append(text)

        return field

    def start(self, invalid_password=False, invalid_username=False):
        """Empty, for anybody, or with the name the server refused."""

        self._set_connecting(False)
        has_error = invalid_password or invalid_username
        self.username_entry.set_text(config.sections["server"]["login"] if has_error else "")
        self.password_entry.set_text("")

        if invalid_password:
            self._show_error(self.password_error, _("This username exists, but the password is wrong."))

        elif invalid_username:
            self._show_error(
                self.username_error, _("This username isn't valid: only letters (A-Z), numbers and spaces."))
        else:
            self._show_error(None)

        self.on_changed()
        self._focus_entry(self.password_entry if invalid_password else self.username_entry)

    @staticmethod
    def _focus_entry(entry):
        entry.grab_focus()
        entry.set_position(-1)

    def _show_error(self, shown_error, text=""):

        for error, label in ((self.username_error, self.username_error_label),
                             (self.password_error, self.password_error_label)):
            error.set_visible(error is shown_error)

            if error is shown_error:
                label.set_label(text)

        self.note_label.set_visible(shown_error is None)

    def _set_connecting(self, is_connecting):

        self.is_connecting = is_connecting

        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None

        if is_connecting:
            self._timer_id = GLib.timeout_add_seconds(self.CONNECT_TIMEOUT, self._on_timeout)

        self.spinner.set_spinning(is_connecting)
        self.button_stack.set_visible_child_name("spinner" if is_connecting else "text")
        self.username_entry.set_sensitive(not is_connecting)
        self.password_entry.set_sensitive(not is_connecting)
        self.on_changed()

    def stop(self):
        """Signed in, or back to the program without an account: the password doesn't stay written."""

        self._set_connecting(False)
        self.password_entry.set_text("")

    def _on_timeout(self):

        self._timer_id = None
        self.on_connect_failed()
        return False

    def on_connect_failed(self, *_args):

        if not self.is_connecting:
            return

        self._set_connecting(False)
        self._show_error(self.password_error, _("We couldn't connect. Try again."))
        self._focus_entry(self.password_entry)

    def on_changed(self, *_args):
        self.sign_in_button.set_sensitive(not self.is_connecting and bool(
            self.username_entry.get_text().strip() and self.password_entry.get_text()))

    def on_sign_in(self, *_args):

        if not self.sign_in_button.get_sensitive():
            return

        self._show_error(None)
        self._set_connecting(True)
        self.application.window.sd_chrome.start_connecting()
        core.users.log_in_as(self.username_entry.get_text().strip(), self.password_entry.get_text())

    def destroy(self):
        self._set_connecting(False)
