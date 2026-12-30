# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The first-run assistant in 3 steps.

Your account, what you share and how it looks, then a last page with the port check, what you share and the offer of
the guided tour. Everything here can be changed later in Settings. Locks aren't here: they need folders first, and
Shared folders explains them the first time you can use one."""

import os
import threading

from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine import sdport
from pynicotine.sdmusicfolder import find_suggestion
from pynicotine.sdmusicfolder import is_already_shared
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import is_collection_shown
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import use_own_peek_icon
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.filechooser import FolderChooser
from pynicotine.gtkgui.widgets.sdclamp import card_text
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdkeyboard import ChoiceBox
from pynicotine.gtkgui.widgets.sdkeyboard import label_control
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words
from pynicotine.gtkgui.widgets.sdselector import SelectorBar
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.i18n import OFFERED_LANGUAGES
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import folder_sort_key
from pynicotine.utils import humanize

MAX_FILES_COUNTED = 200000


def _count_files(folder_path):
    """Files and folders under a folder, without following links. Stops at MAX_FILES_COUNTED."""

    num_files = num_folders = 0

    for _root, folder_names, file_names in os.walk(folder_path):
        num_folders += len(folder_names)
        num_files += len(file_names)

        if num_files >= MAX_FILES_COUNTED:
            break

    return num_files, num_folders


def _is_empty(folder_path):

    try:
        return not os.listdir(folder_path)

    except FileNotFoundError:
        return True

    except OSError:
        return False


def _label(text="", css_class=None, wrap=True, xalign=0, **kwargs):

    label = Gtk.Label(label=text, wrap=wrap, xalign=xalign, **kwargs)

    if wrap:
        label.set_max_width_chars(60)
        tie_label_words(label)

    if css_class:
        add_css_class(label, css_class)

    return label


def _note_text(text="", css_class=None):
    """The text of a box: as wide as in a card of Settings. In lines of 60 letters it left a third of the box empty."""

    label = Gtk.Label(label=text, wrap=True, xalign=0)

    if css_class:
        add_css_class(label, css_class)

    return label


class SouldiggerWizard(Dialog):

    STEPS = 3

    def __init__(self, application):

        self.invalid_password = False
        self.invalid_username = False
        self.step = 0
        self.folder_counts = {}   # folder path: (files, folders) or None while counting
        self.port_result = None
        self.wants_tour = False
        self._updating = False
        self._shares_on_show = None
        self._finished = False
        self._port_timer_id = None
        self._account_timer_id = None    # Set while the account of the first step is being checked
        self._is_changing_account = False
        self.music_suggestion = None  # (Music folder, local music files) or None

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True, hexpand=True)
        add_css_class(content, "sd-wizard")

        content.append(self._create_progress())
        self.stack = Gtk.Stack(vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.pages = [
            self._create_account_page(),
            self._create_folders_page(),
            self._create_appearance_page(),
            self._create_done_page()
        ]

        for page in self.pages:
            scrolled = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, child=page)
            self.stack.add_child(scrolled)

        content.append(self.stack)
        content.append(self._create_footer())

        super().__init__(
            application=application,
            content_box=content,
            show_callback=self.on_show,
            close_callback=self.on_close,
            title=_("Welcome to Digsikah"),
            width=640,
            height=560,
            resizable=False,
            show_title=False
        )
        self._add_brand()

        self._event_callbacks = (
            ("server-login", self._server_login),
            ("server-connect-failed", self._account_check_failed),
            ("server-disconnect", self._server_disconnect),
            ("check-port-status", self._check_port_status)
        )

        for event_name, callback in self._event_callbacks:
            events.connect(event_name, callback)

    def destroy(self):

        for event_name, callback in self._event_callbacks:
            try:
                events.disconnect(event_name, callback)

            except ValueError:
                # Already gone: on shutdown the events are cleared first
                pass

        super().destroy()

    def _add_brand(self):
        """The name of the program at the start of the title bar, as in the main window."""

        header_bar = self.widget.get_titlebar()

        if header_bar is None:
            return

        brand = Gtk.Box(spacing=8)
        add_css_class(brand, "sd-wizard-brand")
        logo = Gtk.Image(icon_name="sd-logo-symbolic")
        add_css_class(logo, "sd-logo")
        brand.append(logo)
        brand.append(_label("Digsikah", "sd-brand", wrap=False))
        header_bar.pack_start(brand)

    def _create_progress(self):
        """"Step 1 of 3" and a line for each step, the same ones as in the guided tour."""

        progress = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_css_class(progress, "sd-wizard-progress")
        lines = Gtk.Box(spacing=4, homogeneous=True)
        self.step_lines = []

        for _step in range(self.STEPS):
            line = Gtk.Box(hexpand=True)
            add_css_class(line, "sd-tour-dot")
            lines.append(line)
            self.step_lines.append(line)

        self.step_label = _label("", "sd-t2", wrap=False)
        add_css_class(self.step_label, "sd-small")
        progress.append(self.step_label)
        progress.append(lines)
        return progress

    def _create_footer(self):

        footer = Gtk.Box(spacing=8)
        add_css_class(footer, "sd-wizard-footer")

        # In the corner: who needs another language finds it without reading, and the rest start with their account
        self.languages = list(OFFERED_LANGUAGES)
        self.language_dropdown = create_dropdown([name for _code, name in self.languages])
        self.language_dropdown.set_tooltip_text(_("Language"))
        self.language_dropdown.connect("notify::selected", self.on_language_changed)
        self.language_field = Gtk.Box(spacing=8, hexpand=True)
        self.language_field.append(Gtk.Image(icon_name="sd-fl-local-language-symbolic", css_classes=["sd-t2"]))
        self.language_field.append(self.language_dropdown)
        footer.append(self.language_field)

        self.footer_label = _label("", hexpand=True)
        footer.append(self.footer_label)

        self.back_button = Gtk.Button(label=_("Back"))
        self.back_button.connect("clicked", self.on_back)
        self.next_button = Gtk.Button(label=_("Next"))
        add_css_class(self.next_button, "suggested-action")
        self.next_button.connect("clicked", self.on_next)

        footer.append(self.back_button)
        footer.append(self.next_button)
        return footer

    @staticmethod
    def _card():

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-settings-card")
        return card

    @staticmethod
    def _card_row(icon_name, title, subtitle="", control=None, is_path=False):
        """An option as a card of Settings: icon, title, a grey line and the control at the end. Returns the row and its
        two labels."""

        row = Gtk.Box(spacing=24, margin_start=16, margin_end=16, margin_top=12, margin_bottom=12)
        head = Gtk.Box(spacing=16, hexpand=True)
        icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-settings-row-icon")
        head.append(icon)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        title_label = Gtk.Label(label=title, xalign=0, wrap=not is_path)
        add_css_class(title_label, "sd-settings-row-title")
        subtitle_label = Gtk.Label(label=subtitle, xalign=0, wrap=not is_path)
        add_css_class(subtitle_label, "sd-t2")
        add_css_class(subtitle_label, "sd-small")

        if is_path:
            for label in (title_label, subtitle_label):
                label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
                full_text_when_cut(label)

        subtitle_box = subtitle_label if is_path else card_text(subtitle_label)

        def on_subtitle_changed(*_args):
            subtitle_box.set_visible(bool(subtitle_label.get_label()))  # Without one, the title is in the middle

        subtitle_label.connect("notify::label", on_subtitle_changed)
        on_subtitle_changed()
        texts.append(title_label)
        texts.append(subtitle_box)
        head.append(texts)
        row.append(head)

        if control is not None:
            control.set_valign(Gtk.Align.CENTER)
            add_css_class(control, "sd-settings-control")
            row.append(control)
            label_control(control, title_label, subtitle_label)

        return row, title_label, subtitle_label

    @staticmethod
    def _set_state(row, is_good, icon_name, pending_icon_name):
        """On the last page, what is right has a green ✓ and what needs something its icon in amber. None: neither."""

        icon = row.get_first_child().get_first_child()
        remove_css_class(icon, "sd-wizard-good")
        remove_css_class(icon, "sd-wizard-pending")

        if is_good is None:
            icon.set_from_icon_name(icon_name)
            return

        icon.set_from_icon_name("sd-fl-checkmark-circle-symbolic" if is_good else pending_icon_name)
        add_css_class(icon, "sd-wizard-good" if is_good else "sd-wizard-pending")

    @staticmethod
    def _switch():
        """A switch with "On" or "Off" before it, as in Settings. Returns the box and the switch."""

        box = Gtk.Box(spacing=12)
        state_label = Gtk.Label(xalign=1)
        add_css_class(state_label, "sd-switch-state")
        switch = Gtk.Switch(valign=Gtk.Align.CENTER)

        def on_switched(*_args):
            state_label.set_label(_("On") if switch.get_active() else _("Off"))

        switch.connect("notify::active", on_switched)
        on_switched()
        box.append(state_label)
        box.append(switch)
        return box, switch

    @staticmethod
    def _page():

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        add_css_class(page, "sd-wizard-page")
        return page

    @staticmethod
    def _field(title, widget):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(_label(title, "sd-wizard-field-title", wrap=False))
        box.append(widget)
        return box

    # Step 1: your account #

    def _create_account_page(self):

        page = self._page()
        page.append(_label(_("Welcome to Digsikah"), "sd-wizard-title"))
        page.append(card_text(_note_text(_("Sign in with your Soulseek account or choose a new one."))))

        self.account_error_label = _note_text(css_class="error")
        page.append(card_text(self.account_error_label))

        self.username_entry = Gtk.Entry(max_length=core.users.USERNAME_MAX_LENGTH, width_chars=28,
                                        halign=Gtk.Align.START)
        self.password_entry = Gtk.PasswordEntry(show_peek_icon=True, width_chars=28, halign=Gtk.Align.START)
        use_own_peek_icon(self.password_entry)

        for entry in (self.username_entry, self.password_entry):
            entry.connect("changed", self.on_entry_changed)
            entry.connect("activate", self.on_entry_activate)

        page.append(self._field(_("Username"), self.username_entry))
        password_field = self._field(_("Password"), self.password_entry)
        self.password_note = card_text(_note_text(
            _("Write it down: Soulseek can't recover it.") + "\n"
            + _("And don't reuse one from another site: it's sent without encryption."), "dim-label"))
        password_field.append(self.password_note)
        page.append(password_field)

        # Who comes from another program or computer
        self.import_button = Gtk.Button(label=_("SoulseekQt or Nicotine+…"))
        self.import_button.connect("clicked", self.on_import)
        self.restore_button = Gtk.Button(label=_("Digsikah backup…"))
        self.restore_button.connect("clicked", self.on_restore_backup)

        buttons = Gtk.Box(spacing=8)
        buttons.append(self.import_button)
        buttons.append(self.restore_button)
        self.earlier_label = _label("", "sd-wizard-field-title", wrap=False)
        self.earlier_field = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12)
        self.earlier_field.append(self.earlier_label)
        self.earlier_field.append(buttons)
        page.append(self.earlier_field)
        return page

    def _show_import_offer(self, is_found):
        """With Nicotine+ on this computer, it says so. Its account isn't new either: nothing to write down."""

        self.earlier_label.set_label(
            _("We found Nicotine+ on this computer") if is_found else _("Import your data"))
        self.password_note.set_visible(not is_found)

    def on_import(self, *_args):
        self.application.show_import(done_callback=self.on_imported)

    def on_restore_backup(self, *_args):
        self.application.show_restore_backup()

    def on_imported(self):

        self.username_entry.set_text(config.sections["server"]["login"])
        self.password_entry.set_text(config.sections["server"]["passw"])
        self._show_import_offer(False)
        self.password_note.set_visible(False)  # The account isn't new
        self.update_shares()
        self.update_download_folder()
        self.update_buttons()

    def on_language_changed(self, *_args):

        selected = self.language_dropdown.get_selected()

        if 0 <= selected < len(self.languages) and self.languages[selected][0] != config.sections["ui"]["language"]:
            config.sections["ui"]["language"] = self.languages[selected][0]
            config.write_configuration()

            # The assistant starts again in the new language
            from pynicotine.gtkgui.sdsettings import ask_to_restart  # pylint: disable=import-outside-toplevel
            ask_to_restart(self.application)

    def on_entry_changed(self, *_args):
        self.update_buttons()

    def on_entry_activate(self, *_args):

        if not self.username_entry.get_text():
            self.username_entry.grab_focus()
            return

        if not self.password_entry.get_text():
            self.password_entry.grab_focus()
            return

        self.on_next()

    def _check_account(self):
        """"Next" in the first step signs in, so a taken username or a wrong password shows here and not after the last
        step. Without a connection you go on, and the account is checked when there is one."""

        username = self.username_entry.get_text().strip()  # The server refuses spaces around it
        password = self.password_entry.get_text()
        server_config = config.sections["server"]
        is_same_account = (username == server_config["login"] and password == server_config["passw"])
        is_online = core.users.login_status != UserStatus.OFFLINE

        self.invalid_password = self.invalid_username = False
        self.account_error_label.set_visible(False)

        if is_same_account and is_online:
            self._finish_account_check()
            return

        # With another account open, that one is closed first and the server is called 5 seconds later
        self._is_changing_account = is_online
        self._account_timer_id = GLib.timeout_add_seconds(15 if is_online else 10, self._account_check_failed)
        self.update_buttons()
        self._show_connecting()

        if is_same_account:
            core.connect()
        else:
            core.users.log_in_as(username, password)

    def _stop_account_check(self):

        if self._account_timer_id is not None:
            GLib.source_remove(self._account_timer_id)
            self._account_timer_id = None

    def _finish_account_check(self, is_checked=True):

        self._stop_account_check()
        self._show_footer_note(is_checked)
        self.set_step(1)
        self.next_button.grab_focus()  # It lost the focus while it was off

    def _account_check_failed(self, *_args):

        if self._account_timer_id is not None:
            self._finish_account_check(is_checked=False)

        elif self._port_timer_id is not None and core.users.login_status == UserStatus.OFFLINE:
            # In the last step: no need to wait to say it
            self._cancel_port_timer()
            self._port_check_timed_out()

        return False

    def _server_disconnect(self, *_args):

        if self._is_changing_account:
            self._is_changing_account = False
            return

        self._account_check_failed()

    def _show_footer_note(self, is_checked=True):

        if is_checked:
            add_css_class(self.footer_label, "dim-label")
            self.footer_label.set_label(_("You can change everything later in Settings"))
        else:
            remove_css_class(self.footer_label, "dim-label")
            self.footer_label.set_label(_("There's no connection. We'll check your account later"))

    def show_account_error(self, invalid_password, invalid_username):
        """The server refused the account, in the first step or, with no connection until now, in a later one."""

        self.invalid_password = invalid_password
        self.invalid_username = invalid_username
        self._stop_account_check()
        self._cancel_port_timer()
        self._show_footer_note()
        self._show_account_error()
        self.set_step(0)

    def _show_account_error(self):

        username = config.sections["server"]["login"]

        if self.invalid_password:
            self.account_error_label.set_label(
                _("The user %s already exists and the password is wrong. If this is your first time, choose "
                  "another username.") % username)

        elif self.invalid_username:
            self.account_error_label.set_label(
                _("The username %s isn't valid. Choose another one: only letters (A-Z), numbers and "
                  "spaces.") % username)

        has_error = self.invalid_password or self.invalid_username
        self.account_error_label.set_visible(has_error)
        self.earlier_field.set_visible(not has_error)  # Room for the error, without scrolling

    # Step 2: your folders #

    def _create_folders_page(self):

        page = self._page()
        page.append(_label(_("Your folders"), "sd-wizard-title"))
        self.sharing_label = _note_text()
        self.sharing_label.set_margin_bottom(4)
        page.append(card_text(self.sharing_label))

        cards = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.shares_card = self._card()
        self.add_share_button = Gtk.Button(label=_("Add folder"))
        self.add_share_button.connect("clicked", self.on_add_share)
        row, _title, self.shares_note = self._card_row(
            "sd-fl-folder-multiple-symbolic", _("Shared folders"), "", self.add_share_button)
        self.shares_card.append(row)
        self.shares_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.shares_card.append(self.shares_box)
        cards.append(self.shares_card)

        control, self.share_downloads_switch = self._switch()
        self.share_downloads_switch.connect("notify::active", self.on_share_downloads_switched)
        card = self._card()
        card.append(self._card_row("sd-fl-share-symbolic", _("Also share what you download"),
                                   _("This way there's more music for everyone"), control)[0])
        cards.append(card)

        choose_button = Gtk.Button(label=_("Change…"))
        choose_button.connect("clicked", self.on_choose_download_folder)
        row, _title, self.download_label = self._card_row(
            "sd-folder-symbolic", _("Download folder"), "", choose_button, is_path=True)
        card = self._card()
        card.append(row)
        cards.append(card)
        page.append(cards)
        return page

    def _get_own_shares(self):

        from pynicotine.shares import Shares
        downloads_name = getattr(Shares, "DOWNLOADS_SHARE_NAME", None)
        download_path = os.path.normpath(core.downloads.get_default_download_folder())
        shares = []

        for virtual_name, folder_path, *_unused in config.sections["transfers"]["shared"]:
            if virtual_name != downloads_name and os.path.normpath(os.path.expandvars(folder_path)) != download_path:
                shares.append((virtual_name, folder_path))

        for virtual_name, folder_path, *_unused in config.sections["transfers"]["buddyshared"]:
            shares.append((virtual_name, folder_path))

        return sorted(shares, key=lambda share: folder_sort_key(share[1]))

    def update_shares(self):

        while (child := self.shares_box.get_first_child()) is not None:
            self.shares_box.remove(child)

        shares = self._get_own_shares()

        for virtual_name, folder_path in shares:
            remove_button = Gtk.Button(icon_name="sd-dismiss-symbolic", tooltip_text=_("Stop sharing"))
            add_css_class(remove_button, "flat")
            add_css_class(remove_button, "sd-icon-button")
            remove_button.connect("clicked", self.on_remove_share, virtual_name)
            self._append_share(folder_path, self._get_count_text(folder_path), remove_button)

            if folder_path not in self.folder_counts:
                self._start_counting(folder_path)

        # The Windows Music folder, as a suggestion you press (never shared by itself)
        suggestion = self.music_suggestion

        if suggestion is not None and not is_already_shared(suggestion[0], [path for _name, path in shares]):
            suggest_button = Gtk.Button(label=_("Add"))
            suggest_button.connect("clicked", self.on_add_music_folder)
            self._append_share(suggestion[0], _("Suggested · %s") % self._get_files_text(suggestion[1]),
                               suggest_button)

        self.shares_note.set_label(self._get_shares_note())
        self.update_sharing_text()

    def _append_share(self, folder_path, note, button):
        """A folder under the card of what you share, with its texts under those of the card."""

        row = Gtk.Box(spacing=24, margin_start=48, margin_end=16, margin_top=8, margin_bottom=8)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)

        for text, css_class in ((folder_path, "sd-t0"), (note, "sd-t2")):
            label = Gtk.Label(label=text, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
            add_css_class(label, "sd-small")
            add_css_class(label, css_class)
            full_text_when_cut(label)
            texts.append(label)

        button.set_valign(Gtk.Align.CENTER)
        row.append(texts)
        row.append(button)
        self.shares_box.append(Gtk.Separator())
        self.shares_box.append(row)

    @staticmethod
    def _get_files_text(num_files):
        return ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)}

    def _get_num_files(self):
        """How many files you share, or None while a folder is still being counted. What you have already downloaded
        counts too, if you share it."""

        paths = [path for _name, path in self._get_own_shares()]
        download_path = core.downloads.get_default_download_folder()

        if self.share_downloads_switch.get_active() and not is_already_shared(download_path, paths):
            paths.append(download_path)

            if download_path not in self.folder_counts:
                self._start_counting(download_path)

        counts = [self.folder_counts.get(path) for path in paths]
        return None if None in counts else sum(num_files for num_files, _num_folders in counts)

    def _get_shares_note(self):
        """What you still need to share, or that it's enough."""

        num_files = self._get_num_files()
        minimum = self._get_minimum()

        if num_files is None:
            return _("Counting files…")

        if num_files >= minimum:
            return _("You already share enough to download") if num_files else _("You don't share any folders yet")

        missing = minimum - num_files
        days = core.leechrules.get_own_grace_days_left()

        if not days:
            return ngettext("You need %s more file to download", "You need %s more files to download",
                            missing) % humanize(missing)

        return ngettext("In %(days)s day you'll need %(num)s files to download",
                        "In %(days)s days you'll need %(num)s files to download",
                        days) % {"num": humanize(minimum), "days": days}

    def _get_count_text(self, folder_path):

        counts = self.folder_counts.get(folder_path)

        if counts is None:
            return _("Counting files…")

        num_files, num_folders = counts
        return (self._get_files_text(num_files) + " · "
                + ngettext("%(num)s folder", "%(num)s folders", num_folders) % {"num": humanize(num_folders)})

    @staticmethod
    def _get_minimum():
        return core.leechrules.get_minimum() if core.leechrules is not None else 0

    def _start_counting(self, folder_path):

        self.folder_counts[folder_path] = None

        def count():
            counts = _count_files(os.path.expandvars(folder_path))
            call_from_thread(self._counted, folder_path, counts)

        threading.Thread(target=count, name="DigsikahCountFiles", daemon=True).start()

    def _counted(self, folder_path, counts):

        self.folder_counts[folder_path] = counts

        if self.widget.get_visible():
            self.update_shares()

            if self.step == self.STEPS:
                # A big folder can still be counting when the summary comes up
                self.update_summary_text()

        return False

    def update_sharing_text(self):

        minimum = self._get_minimum()

        text = _("Each album is on the computer of someone who chose to share it.")

        if minimum:
            text += "\n" + ngettext("That's why we ask everyone for at least %s file.",
                                    "That's why we ask everyone for at least %s files.", minimum) % humanize(minimum)

        self.sharing_label.set_label(text)

    def _start_music_suggestion(self):

        shared_paths = [folder_path for _name, folder_path in self._get_own_shares()]

        def find():
            suggestion = find_suggestion(shared_paths)
            call_from_thread(self._music_suggestion_found, suggestion)

        threading.Thread(target=find, name="DigsikahMusicFolder", daemon=True).start()

    def _music_suggestion_found(self, suggestion):

        self.music_suggestion = suggestion

        if suggestion is not None and self.widget.get_visible():
            self.update_shares()

        return False

    def on_add_music_folder(self, *_args):

        if self.music_suggestion is not None:
            self.on_add_share_selected([self.music_suggestion[0]], None)

    def on_add_share_selected(self, selected, _data):

        from pynicotine.gtkgui.myshares import check_inner_shares        # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.myshares import check_personal_documents  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.myshares import tell_already_shared       # pylint: disable=import-outside-toplevel
        folder_paths, shared_folders = core.shares.split_shared_folders(selected)

        if not folder_paths:
            # Nothing to take you to: the list is right here
            tell_already_shared(self.application, shared_folders, 0)
            return

        def check_documents():
            check_personal_documents(
                self.application, folder_paths, lambda: self._add_shares(folder_paths, shared_folders))

        check_inner_shares(self.application, folder_paths, check_documents)

    def _add_shares(self, folder_paths, shared_folders=()):

        from pynicotine.gtkgui.myshares import tell_already_shared  # pylint: disable=import-outside-toplevel
        added_paths = [folder_path for folder_path in folder_paths if core.shares.add_containing_share(folder_path)]
        self.update_shares()
        tell_already_shared(self.application, shared_folders, len(added_paths))

    def on_add_share(self, *_args):

        FolderChooser(
            application=self.application,
            title=_("Add folder"),
            callback=self.on_add_share_selected,
            select_multiple=True
        ).present()

    def on_remove_share(self, _button, virtual_name):
        core.shares.remove_share(virtual_name)
        self.update_shares()

    def on_share_downloads_switched(self, *_args):
        if self.step == 1:
            self.update_shares()

    def on_download_folder_selected(self, selected, _data):

        for folder_path in selected:
            if _is_empty(core.downloads.get_default_download_folder()):
                # Nothing was downloaded there: it would stay shared, empty, next to the new one
                core.shares.set_share_downloads(False)

            config.sections["transfers"]["downloaddir"] = folder_path
            core.shares.set_share_downloads(self.share_downloads_switch.get_active())
            break

        self.update_download_folder()
        self.update_shares()

    def on_choose_download_folder(self, *_args):

        FolderChooser(
            application=self.application,
            title=_("Download folder"),
            callback=self.on_download_folder_selected,
            initial_folder=core.downloads.get_default_download_folder()
        ).present()

    def update_download_folder(self):
        self.download_label.set_label(core.downloads.get_default_download_folder())

    # Step 3: appearance #

    def _create_appearance_page(self):

        from pynicotine.gtkgui.sdsettings import accent_labels
        from pynicotine.gtkgui.widgets import sdtheme

        page = self._page()
        page.append(_label(_("How do you want to see Digsikah?"), "sd-wizard-title"))

        theme_box = self.theme_box = SelectorBar(halign=Gtk.Align.START)
        add_css_class(theme_box, "sd-segmented")
        self.theme_buttons = {}
        group_button = None

        for theme_id, name in (("light", _("Light")), ("dark", _("Dark")), ("system", _("Same as Windows"))):
            button = Gtk.ToggleButton(label=name)

            if group_button is None:
                group_button = button
            else:
                button.set_group(group_button)

            theme_box.append(button)
            # After append(), so the piece is already on its way when the whole program is painted again
            button.connect("notify::active", self.on_theme_toggled, theme_id)
            self.theme_buttons[theme_id] = button

        cards = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card = self._card()
        card.append(self._card_row("sd-theme-dark-symbolic", _("Theme"), "", theme_box)[0])
        cards.append(card)

        accents = accent_labels()
        self.accent_names = accents
        # Small circles in one row, with a ring round the chosen one, as in Settings
        flow = ChoiceBox(spacing=8, halign=Gtk.Align.START)
        add_css_class(flow, "sd-swatches")
        self.accent_buttons = {}
        group_button = None

        for accent_id in (*sdtheme.ACCENTS, sdtheme.WINDOWS_ACCENT):
            button = Gtk.ToggleButton(tooltip_text=accents.get(accent_id, accent_id), group=group_button,
                                      valign=Gtk.Align.CENTER)
            add_css_class(button, "sd-swatch")
            add_css_class(button, f"sd-swatch-{accent_id.replace('_', '-')}")

            if accent_id == sdtheme.WINDOWS_ACCENT:
                button.set_child(Gtk.Image(icon_name="sd-windows-symbolic"))
                add_css_class(button, "sd-swatch-windows")

            button.connect("toggled", self.on_accent_clicked, accent_id)
            flow.append(button)
            self.accent_buttons[accent_id] = button
            group_button = group_button or button

        # The circles go under their title, as in Settings when they don't fit beside it
        card = self._card()
        row, _title, self.accent_label = self._card_row("sd-color-symbolic", _("Accent color"))
        row.set_margin_bottom(0)
        flow.set_margin_start(48)
        flow.set_margin_top(12)
        flow.set_margin_bottom(16)
        card.append(row)
        card.append(flow)
        cards.append(card)

        control, self.collection_switch = self._switch()
        self.collection_switch.connect("notify::active", self.on_collection_switched)
        card = self._card()
        card.append(self._card_row("sd-fl-music-note-2-symbolic", _("Your collection"),
                                   _("A tab with your music by artists and albums"), control)[0])
        cards.append(card)
        page.append(cards)
        return page

    def update_appearance(self):

        from pynicotine.gtkgui.sdsettings import _get_theme  # pylint: disable=import-private-name
        from pynicotine.gtkgui.widgets import sdtheme

        theme_id = _get_theme()
        button = self.theme_buttons.get(theme_id)

        if button is not None and not button.get_active():
            self._updating = True
            button.set_active(True)
            self._updating = False

        accent = config.sections["ui"]["sd_accent"] or sdtheme.DEFAULT_ACCENT

        button = self.accent_buttons.get(accent)

        if button is not None and not button.get_active():
            self._updating = True
            button.set_active(True)
            self._updating = False

        self.accent_label.set_label(self.accent_names.get(accent, accent))
        self.collection_switch.set_active(is_collection_shown())

    def on_collection_switched(self, switch, *_args):

        if switch.get_active() == is_collection_shown():
            return

        config.sections["souldigger"]["collection_tab"] = switch.get_active()
        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            chrome.update_tab_order()

    def on_theme_toggled(self, button, _pspec, theme_id):

        if self._updating or not button.get_active():
            return

        self.theme_box.call_when_there(lambda: self._set_theme(theme_id))

    def _set_theme(self, theme_id):

        from pynicotine.gtkgui.sdsettings import _set_theme  # pylint: disable=import-private-name
        from pynicotine.gtkgui.widgets.theme import set_dark_mode

        _set_theme(theme_id)
        set_dark_mode(config.sections["ui"]["dark_mode"])

        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            chrome.update_theme_button()

    def on_accent_clicked(self, button, accent_id):

        if self._updating or not button.get_active():
            return

        from pynicotine.gtkgui.widgets.theme import update_souldigger_css

        config.sections["ui"]["sd_accent"] = accent_id
        update_souldigger_css()
        self.update_appearance()

    # All set #

    def _create_done_page(self):

        page = self._page()
        page.append(_label(_("You can start now"), "sd-wizard-title"))
        cards = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        self.port_fix_button = Gtk.Button(label=_("How to fix it"), visible=False)
        self.port_fix_button.connect("clicked", self.on_fix_port)
        self.port_row, self.port_title_label, self.port_subtitle_label = self._card_row(
            "sd-globe-symbolic", "", "", self.port_fix_button)
        card = self._card()
        card.append(self.port_row)
        cards.append(card)

        self.done_add_button = Gtk.Button(label=_("Add folder"))
        self.done_add_button.connect("clicked", self.on_add_share)
        self.summary_row, self.summary_label, self.summary_note = self._card_row(
            "sd-fl-folder-multiple-symbolic", "", "", self.done_add_button)
        card = self._card()
        card.append(self.summary_row)
        cards.append(card)

        tour_button = Gtk.Button(label=_("Take the tour"))
        tour_button.connect("clicked", self.on_take_tour)
        card = self._card()
        card.append(self._card_row("sd-fl-location-symbolic", _("Guided tour"),
                                   _("It takes 2 minutes, and it's also in Help (F1)"), tour_button)[0])
        cards.append(card)
        page.append(cards)
        return page

    def update_summary(self):
        self.update_summary_text()
        self.update_port_text()

    def update_summary_text(self):

        num_files = self._get_num_files()
        is_enough = num_files is not None and num_files >= self._get_minimum()

        if num_files is None:
            title = _("Counting files…")
            note = ""
        else:
            title = _("You share %s") % self._get_files_text(num_files)
            note = _("And also what you download") if self.share_downloads_switch.get_active() else ""

        self.summary_label.set_label(title)
        self.summary_note.set_label(note if is_enough or num_files is None else self._get_shares_note())
        self.done_add_button.set_visible(num_files is not None and not is_enough)
        self._set_state(self.summary_row, None if num_files is None else is_enough, "sd-fl-folder-multiple-symbolic",
                        "sd-fl-hourglass-half-symbolic")

    def update_port_text(self):

        if self.port_result is None:
            title = _("Checking the connection…")
            subtitle = _("We're checking that other people can reach you")
        elif self.port_result:
            title = _("The connection works well")
            subtitle = _("The port is open: other people can reach you")
        else:
            title = _("The port is closed")
            subtitle = _("You can download, but fewer people will be able to download from you")

        self.port_title_label.set_label(title)
        self.port_subtitle_label.set_label(subtitle)
        self.port_fix_button.set_visible(self.port_result is False)
        self._set_state(self.port_row, self.port_result, "sd-globe-symbolic", "sd-error-circle-symbolic")

    def _log_in(self):

        username = self.username_entry.get_text().strip()  # The server refuses spaces around it
        password = self.password_entry.get_text()
        server_config = config.sections["server"]
        account_changed = (username != server_config["login"] or password != server_config["passw"])

        if account_changed or self.invalid_password or self.invalid_username or config.need_config():
            self._wait_for_login()
            core.users.log_in_as(username, password)

        elif core.users.login_status == UserStatus.OFFLINE:
            self._wait_for_login()
            core.connect()

        else:
            self._check_port()

    def _wait_for_login(self):

        self.port_result = None
        self._cancel_port_timer()
        # If the server answers later, _server_login checks the port all the same
        self._port_timer_id = GLib.timeout_add_seconds(15, self._port_check_timed_out)
        self._show_connecting()

    def _show_connecting(self):

        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            chrome.start_connecting()

    def _check_port(self):

        if core.port_checker is None:
            self.port_result = None
            self.port_title_label.set_label(_("We couldn't check the connection"))
            self.port_subtitle_label.set_label(_("You can check it later in Settings › Connection"))
            return

        self.port_result = None
        self.update_port_text()
        self._cancel_port_timer()
        self._port_timer_id = GLib.timeout_add_seconds(20, self._port_check_timed_out)
        core.port_checker.check_status(sdport.get_port())

    def _cancel_port_timer(self):

        if self._port_timer_id is not None:
            GLib.source_remove(self._port_timer_id)
            self._port_timer_id = None

    def _port_check_timed_out(self):

        self._port_timer_id = None

        if self.port_result is None:
            if core.users.login_status == UserStatus.OFFLINE:
                self.port_title_label.set_label(_("We couldn't connect to Soulseek"))
                self.port_subtitle_label.set_label(
                    _("Check your internet connection. Digsikah keeps trying on its own"))
            else:
                self.port_title_label.set_label(_("We couldn't check the connection"))
                self.port_subtitle_label.set_label(_("You can check it later in Settings › Connection"))

        return False

    def _server_login(self, msg):

        if not self.widget.get_visible():
            return

        if not getattr(msg, "success", False):
            # A wrong account comes back through show_account_error()
            self._account_check_failed()
            return

        self._show_footer_note()

        if self._account_timer_id is not None:
            self._finish_account_check()

        elif self.step == self.STEPS:
            self._check_port()

    def _check_port_status(self, _port, is_successful):

        if not self.widget.get_visible():
            return

        self._cancel_port_timer()

        if is_successful is None:
            self._port_check_timed_out()
            return

        self.port_result = bool(is_successful)
        self.update_port_text()

    def on_fix_port(self, *_args):
        self.close()
        self.application.on_preferences(None, None)

        settings = getattr(self.application, "sd_settings", None)

        if settings is not None:
            settings.show_section("connection")

    def on_take_tour(self, *_args):
        self.wants_tour = True
        self.on_finished()

    # Moving between steps #

    def set_step(self, step):

        self.step = max(0, min(step, self.STEPS))
        self.stack.set_visible_child(self.stack.get_pages().get_item(self.step).get_child())

        for index, line in enumerate(self.step_lines):
            if index <= self.step:
                add_css_class(line, "sd-tour-dot-done")
            else:
                remove_css_class(line, "sd-tour-dot-done")

        if self.step < self.STEPS:
            self.step_label.set_label(_("Step %(num)s of %(total)s") % {"num": self.step + 1, "total": self.STEPS})
        else:
            self.step_label.set_label(_("Done"))

        if self.step == 1:
            self.update_shares()
            self.update_download_folder()

        elif self.step == 2:
            self.update_appearance()

        elif self.step == self.STEPS:
            self._log_in()
            self.update_summary()

        if self.step == 0:
            self.username_entry.grab_focus_without_selecting()

        self.update_buttons()

    def update_buttons(self):

        complete = True

        is_checking = self._account_timer_id is not None

        if self.step == 0:
            complete = bool(self.username_entry.get_text().strip() and self.password_entry.get_text())

        for entry in (self.username_entry, self.password_entry):
            entry.set_editable(not is_checking)

        for widget in (self.language_dropdown, self.import_button, self.restore_button):
            widget.set_sensitive(not is_checking)

        self.back_button.set_visible(self.step > 0)
        self.language_field.set_visible(self.step == 0 and len(self.languages) > 1)
        # On the last page nothing is chosen; "There's no connection" does stay
        is_offline_note = not self.footer_label.has_css_class("dim-label")
        self.footer_label.set_opacity(1 if self.step < self.STEPS or is_offline_note else 0)
        self.footer_label.set_visible(self.step > 0)
        self.next_button.set_sensitive(complete and not is_checking)

        if is_checking:
            self.next_button.set_label(_("Checking…"))
        else:
            self.next_button.set_label(_("Start") if self.step == self.STEPS else _("Next"))

    def on_next(self, *_args):

        if not self.next_button.get_sensitive():
            return

        if self.step == self.STEPS:
            self.on_finished()
            return

        if self.step == 0:
            self._check_account()
            return

        if self.step == 1:
            core.shares.set_share_downloads(False)
            core.shares.set_share_downloads(self.share_downloads_switch.get_active())

        self.set_step(self.step + 1)

    def on_back(self, *_args):
        self.set_step(self.step - 1)

    def on_finished(self, *_args):

        wants_tour = self.wants_tour
        self._finished = True
        self.close()

        if wants_tour:
            self.application.start_tour(is_first_time=True)

    def _get_shared_folders(self):
        return [list(shares) for shares in core.shares.get_shared_folders()]

    def on_close(self, *_args):
        """However you leave (Start, the tour, How to fix it or the ✕), the folders you chose are shared."""

        self._cancel_port_timer()
        self._stop_account_check()

        if self._finished or self._get_shared_folders() != self._shares_on_show:
            self._finished = False
            self._shares_on_show = self._get_shared_folders()
            myshares = getattr(self.application.window, "myshares", None)

            if myshares is not None and self._get_own_shares():
                # It opens on your music, not on the empty folder of the downloads, the only one until now
                myshares.current_folder = None

            core.shares.rescan_shares()

        config.write_configuration()
        self.invalid_password = False
        self.invalid_username = False
        self.wants_tour = False

    def on_show(self, *_args):

        if not self.invalid_password and not self.invalid_username:
            # Back here after a wrong password, the folders chosen before it are still to be scanned
            self._shares_on_show = self._get_shared_folders()

        transition_type = self.stack.get_transition_type()
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)

        language = config.sections["ui"]["language"]
        codes = [code for code, _name in self.languages]
        self.language_dropdown.set_selected(codes.index(language) if language in codes else 0)

        self.username_entry.set_text(config.sections["server"]["login"])
        self.password_entry.set_text(config.sections["server"]["passw"])
        self.share_downloads_switch.set_active(config.sections["transfers"]["sd_share_downloads"])

        from pynicotine.sdimport import find_nicotine
        self._show_import_offer(
            not config.sections["souldigger"]["last_import"] and find_nicotine(config.defaults) is not None)
        self.port_result = None
        self.music_suggestion = None
        self._start_music_suggestion()

        self._show_account_error()
        self._show_footer_note()
        self.set_step(0)
        self.stack.set_transition_type(transition_type)
