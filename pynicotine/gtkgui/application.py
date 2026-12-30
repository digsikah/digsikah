# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import sys
import threading
import time

import gi
from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk

import pynicotine
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.notifications import make_target
from pynicotine.notifications import parse_target
from pynicotine.privatechat import MessageTarget
from pynicotine.shares import PermissionLevel
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import open_uri
from pynicotine.gtkgui.widgets import sdturns
from pynicotine.gtkgui.widgets.sdidle import idle_add

GTK_API_VERSION = Gtk.get_major_version()
GTK_MINOR_VERSION = Gtk.get_minor_version()
GTK_MICRO_VERSION = Gtk.get_micro_version()
GTK_GUI_FOLDER_PATH = os.path.normpath(os.path.dirname(os.path.realpath(__file__)))
LIBADWAITA_API_VERSION = 0  # pylint: disable=invalid-name

if GTK_API_VERSION >= 4:
    try:
        if "NICOTINE_LIBADWAITA" not in os.environ:
            # Only attempt to use libadwaita in a standard GNOME session or Ubuntu's
            # GNOME session (identified as 'GNOME' and 'ubuntu:GNOME'). Filter out
            # other desktop environments that specify GNOME as a fallback, such as
            # Budgie (identified as 'Budgie:GNOME').
            current_desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()

            os.environ["NICOTINE_LIBADWAITA"] = str(int(
                sys.platform in {"win32", "darwin"}
                or current_desktop == "gnome"
                or ("ubuntu" in current_desktop and "gnome" in current_desktop)
            ))

        if os.environ.get("NICOTINE_LIBADWAITA") == "1":
            gi.require_version("Adw", "1")

            from gi.repository import Adw               # pylint: disable=ungrouped-imports
            LIBADWAITA_API_VERSION = Adw.MAJOR_VERSION  # pylint: disable=invalid-name

    except (ImportError, ValueError):
        pass


class Application:

    def __init__(self, start_hidden, ci_mode, isolated_mode, multi_instance):

        flags = Gio.ApplicationFlags.HANDLES_OPEN

        if multi_instance:
            flags |= Gio.ApplicationFlags.NON_UNIQUE

        self._instance = Gtk.Application(
            application_id=pynicotine.__application_id__, flags=flags, register_session=True
        )
        GLib.set_application_name(pynicotine.__application_name__)
        GLib.set_prgname(pynicotine.__application_id__)

        self.start_hidden = start_hidden
        self.ci_mode = ci_mode
        self.isolated_mode = isolated_mode

        self.window = None
        self.fast_configure = None
        self.sign_in_dialog = None
        self.chat_history = None
        self.room_list = None
        self.file_properties = None
        self.sd_settings = None
        self.is_rescan_asked = False
        self.sd_tray_menu = None
        self.sd_quit_from_tray = False
        self.sd_quit_dialog = None
        self.sd_has_taskbar_menu = False
        self.sd_tour = None
        self.sd_help = None
        self.tray_icon = None
        self.spell_checker = None

        self.previous_download_folder = None
        self.previous_file_download_folder = None

        self._pending_files = []
        self._inhibit_logout_cookie = None

        # Show errors in the GUI from here on
        sys.excepthook = self.on_critical_error

        # Always use LTR text direction for now. Once we add complete translations for a RTL
        # language, we need to revise this.
        Gtk.Widget.set_default_direction(Gtk.TextDirection.LTR)

        for signal_name, callback in (
            ("startup", self.on_startup),
            ("activate", self.on_activate),
            ("open", self.on_open),
            ("query-end", self.on_query_end),
            ("shutdown", self.on_shutdown)
        ):
            self._instance.connect(signal_name, callback)

    def run(self, argv):
        return self._instance.run(argv)

    def activate(self):
        self._instance.activate()

    def add_action(self, action):
        self._instance.add_action(action)

    def lookup_action(self, action_name):
        return self._instance.lookup_action(action_name)

    def remove_action(self, action):
        self._instance.remove_action(action)

    def add_window(self, window):
        self._instance.add_window(window)

    def remove_window(self, window):
        self._instance.remove_window(window)

    def get_accels_for_action(self, action_name):
        return self._instance.get_accels_for_action(action_name)

    def _inhibit_logout(self, reason):

        if self._inhibit_logout_cookie:
            return

        self._inhibit_logout_cookie = self._instance.inhibit(
            self.window.widget, Gtk.ApplicationInhibitFlags.LOGOUT, reason
        )

    def _uninhibit_logout(self):

        if not self._inhibit_logout_cookie:
            return

        self._instance.uninhibit(self._inhibit_logout_cookie)
        self._inhibit_logout_cookie = None

    def _set_up_actions(self):

        # Regular actions

        for action_name, callback, parameter_type, is_enabled in (
            # General
            ("disabled", None, None, False),
            ("connect", self.on_connect, None, True),
            ("disconnect", self.on_disconnect, None, False),
            ("soulseek-privileges", self.on_soulseek_privileges, None, False),
            ("away", self.on_away, None, True),
            ("away-accel", self.on_away_accelerator, None, False),
            ("chat-history", self.on_chat_history, None, True),
            ("room-list", self.on_room_list, None, True),
            ("message-downloading-users", self.on_message_downloading_users, None, False),
            ("message-buddies", self.on_message_buddies, None, False),
            ("wishlist", self.on_wishlist, None, True),
            ("personal-profile", self.on_personal_profile, None, True),
            ("configure-shares", self.on_configure_shares, None, True),
            ("configure-ignored-users", self.on_configure_ignored_users, None, True),
            ("preferences", self.on_preferences, None, True),
            ("confirm-quit", self.on_confirm_quit_request, None, True),
            ("force-quit", self.on_force_quit_request, None, True),
            ("quit", self.on_quit_request, None, True),

            # Shares
            ("rescan-shares", self.on_rescan_shares, None, True),
            ("stop-scanner", self.on_stop_scanner, None, True),
            ("browse-public-shares", self.on_browse_public_shares, None, True),
            ("browse-buddy-shares", self.on_browse_buddy_shares, None, True),
            ("browse-trusted-shares", self.on_browse_trusted_shares, None, True),
            ("load-shares-from-disk", self.on_load_shares_from_disk, None, True),

            # Notifications
            ("chatroom-notification-activated", self.on_chatroom_notification_activated, "s", True),
            ("download-notification-activated", self.on_downloads, None, True),
            ("private-chat-notification-activated", self.on_private_chat_notification_activated, "s", True),
            ("search-notification-activated", self.on_search_notification_activated, "s", True),
            ("upload-notification-activated", self.on_uploads, None, True),
            ("sd-notification-activated", self.on_sd_notification_activated, "s", True),

            # Help
            ("keyboard-shortcuts", self.on_keyboard_shortcuts, None, True),
            ("sign-out", self.on_sign_out, None, True),
            ("setup-assistant", self.on_fast_configure, None, True),
            ("guided-tour", self.on_guided_tour, None, True),
            ("sd-my-profile", self.on_sd_my_profile, None, True),
            ("transfer-statistics", self.on_transfer_statistics, None, True),
            ("report-bug", self.on_report_bug, None, True),
            ("about", self.on_about, None, True)
        ):
            if parameter_type:
                parameter_type = GLib.VariantType(parameter_type)

            action = Gio.SimpleAction(name=action_name, parameter_type=parameter_type, enabled=is_enabled)

            if callback:
                action.connect("activate", callback)

            self.add_action(action)

        self.lookup_action("away-accel").cooldown_time = 0  # needed to prevent server ban

        # Stateful actions

        enabled_logs = config.sections["logging"]["debugmodes"]

        for action_name, callback, state in (
            # Logging
            ("log-downloads", self.on_debug_downloads, ("download" in enabled_logs)),
            ("log-uploads", self.on_debug_uploads, ("upload" in enabled_logs)),
            ("log-searches", self.on_debug_searches, ("search" in enabled_logs)),
            ("log-chat", self.on_debug_chat, ("chat" in enabled_logs)),
            ("log-connections", self.on_debug_connections, ("connection" in enabled_logs)),
            ("log-messages", self.on_debug_messages, ("message" in enabled_logs)),
            ("log-transfers", self.on_debug_transfers, ("transfer" in enabled_logs)),
            ("log-miscellaneous", self.on_debug_miscellaneous, ("miscellaneous" in enabled_logs))
        ):
            action = Gio.SimpleAction(name=action_name, state=GLib.Variant.new_boolean(state))
            action.connect("change-state", callback)
            self.add_action(action)

    def _set_accels_for_action(self, action, accels):

        if GTK_API_VERSION >= 4 and sys.platform == "darwin":
            # Use Command key instead of Ctrl in accelerators on macOS
            for i, accelerator in enumerate(accels):
                accels[i] = accelerator.replace("<Primary>", "<Meta>")

        self._instance.set_accels_for_action(action, accels)

    def _set_up_action_accels(self):

        for action_name, accelerators in (
            # Global accelerators
            ("app.connect", ["<Shift><Primary>c"]),
            ("app.disconnect", ["<Shift><Primary>d"]),
            ("app.away-accel", ["<Shift><Primary>a"]),
            ("app.wishlist", ["<Shift><Primary>w"]),
            ("app.confirm-quit", ["<Primary>q"]),
            ("app.force-quit", ["<Primary><Alt>q"]),
            ("app.quit", ["<Primary>q"]),  # Only used to show accelerator in menus
            ("app.rescan-shares", ["<Shift><Primary>r"]),
            ("app.keyboard-shortcuts", ["F1", "<Primary>question"]),
            ("app.preferences", ["<Primary>comma", "<Primary>p"]),

            # Window accelerators
            ("win.main-menu", ["F10"]),
            ("win.context-menu", ["<Shift>F10"]),
            ("win.focus-top-bar", ["<Primary>l"]),
            ("win.change-focus-view", ["F6"]),
            ("win.show-log-pane", ["F9"]),
            ("win.reopen-closed-tab", ["<Primary><Shift>t"]),
            ("win.close-tab", ["<Primary>w", "<Primary>F4"]),
            ("win.cycle-tabs", ["<Control>Tab", "<Control>Page_Down"]),
            ("win.cycle-tabs-reverse", ["<Control><Shift>Tab", "<Control>Page_Up"]),

            # Other accelerators (logic defined elsewhere, actions only used for shortcuts dialog)
            ("accel.focus-next-widget", ["Tab"]),
            ("accel.focus-previous-widget", ["<Shift>Tab"]),
            ("accel.change-main-tab-start", ["<Alt>1"]),
            ("accel.change-main-tab-end", ["<Alt>9"]),
            ("accel.cut-clipboard", ["<Primary>x"]),
            ("accel.copy-clipboard", ["<Primary>c"]),
            ("accel.paste-clipboard", ["<Primary>v"]),
            ("accel.insert-emoji", ["<Control>period"]),
            ("accel.select-all", ["<Primary>a"]),
            ("accel.find", ["<Primary>f"]),
            ("accel.find-next-match", ["<Primary>g"]),
            ("accel.find-previous-match", ["<Shift><Primary>g"]),
            ("accel.refresh", ["<Primary>r", "F5"]),
            ("accel.remove", ["Delete"]),
            ("accel.toggle-row-expand", ["<Primary>backslash"]),
            ("accel.save", ["<Primary>s"]),
            ("accel.download-to", ["<Primary>Return"]),
            ("accel.file-properties", ["<Alt>Return"]),
            # No Ctrl+S / Ctrl+T beside Pause and Try again in Transfers' menu
            ("accel.retry-transfer", []),
            ("accel.abort-transfer", [])
        ):
            self._set_accels_for_action(action_name, accelerators)

        numpad_accels = []

        from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED

        if SOULDIGGER_THEME_ENABLED:
            # The shortcuts dialog shows Ctrl+1...6, the 6 tabs
            self._set_accels_for_action("accel.change-main-tab-start", ["<Primary>1"])
            self._set_accels_for_action("accel.change-main-tab-end", ["<Primary>6"])

        for num in range(1, 10):
            numpad_accels.append(f"<Alt>KP_{num}")
            self._set_accels_for_action(f"win.primary-tab-{num}", [f"<Primary>{num}", f"<Alt>{num}"])

        # Disable Alt+1-9 accelerators for numpad keys to avoid conflict with Alt codes
        self._set_accels_for_action("app.disabled", numpad_accels)

    def _open_pending_files(self):

        for file in self._pending_files:
            core.userbrowse.open_soulseek_url(file.get_uri())

        self._pending_files.clear()

    def _update_user_status(self, *_args):

        status = core.users.login_status
        is_online = (status != UserStatus.OFFLINE)

        self.lookup_action("connect").set_enabled(not is_online)

        for action_name in ("disconnect", "soulseek-privileges", "away-accel",
                            "message-downloading-users", "message-buddies"):
            self.lookup_action(action_name).set_enabled(is_online)

        self.tray_icon.update()

    # Notifications #

    def _show_notification(self, message, title=None, action=None, action_target=None, high_priority=False,
                           target=None):

        if target and not action:
            # Every notification takes you somewhere when clicked
            action, action_target = "app.sd-notification-activated", target

        if config.sections["notifications"].get("sd_dnd"):
            # Do Not Disturb: it waits in the bell
            return

        if title is None:
            title = pynicotine.__application_name__

        title = title.strip()
        message = message.strip()

        # The retro sounds are ours; the discreet ones are the notification's own
        from pynicotine import sdsounds  # pylint: disable=import-outside-toplevel
        sdsounds.play(sdsounds.MESSAGE if action in {"app.private-chat-notification-activated",
                                                     "app.chatroom-notification-activated"} else sdsounds.NOTICE)

        try:
            if sys.platform == "win32":
                self.tray_icon.show_notification(
                    title=title, message=message, action=action, action_target=action_target,
                    high_priority=high_priority
                )
                return

            priority = Gio.NotificationPriority.HIGH if high_priority else Gio.NotificationPriority.NORMAL

            notification = Gio.Notification.new(title)
            notification.set_body(message)
            notification.set_priority(priority)

            # Fix notification icon in Snap package
            snap_name = os.environ.get("SNAP_NAME")

            if snap_name:
                notification.set_icon(Gio.ThemedIcon(name=f"snap.{snap_name}.{pynicotine.__application_id__}"))

            # Unity doesn't support default click actions, and replaces the notification with a dialog.
            # Disable actions to prevent this from happening.
            if action and os.environ.get("XDG_CURRENT_DESKTOP", "").lower() != "unity":
                if action_target:
                    notification.set_default_action_and_target(action, GLib.Variant.new_string(action_target))
                else:
                    notification.set_default_action(action)

            self._instance.send_notification(id=None, notification=notification)

            if sdsounds.get_pack() == sdsounds.DISCREET:
                Gdk.Display.get_default().beep()

        except Exception as error:
            log.add(_("Unable to show notification: %s"), error)

    def _show_chatroom_notification(self, room_name, message, title=None, high_priority=False):

        self._show_notification(
            message, title, action="app.chatroom-notification-activated", action_target=room_name,
            high_priority=high_priority
        )

    @staticmethod
    def on_note(message, is_error):

        from pynicotine.gtkgui.widgets import sdnote

        if is_error:
            sdnote.show_error_note(message)
        else:
            sdnote.show_note(message)

    def _show_download_notification(self, message, title=None, high_priority=False):

        self._show_notification(
            message, title, action="app.download-notification-activated",
            high_priority=high_priority
        )

    def _show_private_chat_notification(self, username, message, title=None):

        self._show_notification(
            message, title, action="app.private-chat-notification-activated", action_target=username,
            high_priority=True
        )

    def _show_search_notification(self, search_token, message, title=None):

        self._show_notification(
            message, title, action="app.search-notification-activated", action_target=search_token,
            high_priority=True
        )

    def _show_upload_notification(self, message, title=None, username=None):

        if username:
            # Someone is downloading from you: Uploads, on that person's rows
            self._show_notification(message, title, target=make_target("uploads", username))
            return

        self._show_notification(
            message, title, action="app.upload-notification-activated"
        )

    # Core Events #

    def on_server_login(self, msg):

        if not msg.success:
            return

        self._update_user_status()
        self._open_pending_files()

    def on_server_disconnect(self, *_args):
        self._update_user_status()

    def on_confirm_quit_response(self, dialog, response_id, _data):

        should_finish_uploads = dialog.get_option_value()

        if response_id == "quit":
            if should_finish_uploads:
                core.uploads.request_shutdown()
            else:
                self.sd_quit_from_tray = False
                core.quit()

        elif response_id == "run_background":
            self.window.hide()

    def on_confirm_quit_closed(self, *_args):
        """Asked from the tray, and you don't quit yet: the window goes back to it. Once the dialog has closed, as
        hiding the window closes its dialogs."""

        if self.sd_quit_from_tray:
            self.sd_quit_from_tray = False
            idle_add(self.window.hide)

    def can_stay_in_tray(self):
        """Without its icon there would be no way back to the window."""
        return (config.sections["ui"]["trayicon"] and self.tray_icon is not None and self.tray_icon.available
                and self.tray_icon.implementation is not None)

    def on_confirm_quit(self):

        from pynicotine.gtkgui.widgets.dialogs import OptionDialog
        from pynicotine.gtkgui.widgets.window import Window

        has_active_uploads = core.uploads.has_active_uploads()

        if self.sd_quit_dialog is not None and self.sd_quit_dialog in Window.active_dialogs:
            # "Quit" again in the tray or the taskbar, with the question still open
            self.activate()
            return

        if not self.window.is_visible():
            if not has_active_uploads:
                core.quit()
                return

            # Somebody would lose their download: the question needs the window under it
            self.sd_quit_from_tray = True

        # Also from the taskbar with the window minimized or behind others: the question would be there, unseen
        self.activate()

        if has_active_uploads:
            message = _("You are still uploading files. Do you really want to exit?")
            option_label = _("Wait for uploads to finish")
        else:
            # The text doesn't repeat the title; it says what quitting means, which is also what sets it apart from
            # staying in the tray
            message = _("You'll stop sharing and won't receive messages until you open it again.")
            option_label = None

        buttons = [
            ("cancel", _("_Cancel")),
            ("quit", _("_Quit"))
        ]

        if self.can_stay_in_tray():
            buttons.append(("run_background", _("_Stay in the tray")))

        dialog = self.sd_quit_dialog = OptionDialog(
            application=self,
            title=_("Quit Digsikah"),
            message=message,
            buttons=buttons,
            option_label=option_label,
            callback=self.on_confirm_quit_response
        )
        dialog.widget.connect("close-request", self.on_confirm_quit_closed)
        dialog.present()

    def on_locate_share(self, virtual_name, old_folder_path):
        """One at a time: after the scan, it's the turn of the next one that is missing."""

        from pynicotine.gtkgui.widgets.filechooser import FolderChooser

        def on_selected(selected, _data):

            folder_path = next(iter(selected), None)

            if folder_path:
                core.shares.move_share(old_folder_path, folder_path)
                core.shares.rescan_shares()

        FolderChooser(
            application=self, title=_("Where is “%s” now?") % virtual_name, callback=on_selected).present()

    def on_invalid_password(self, *_args):
        self.on_fast_configure(invalid_password=True)

    def on_invalid_username(self, *_args):
        self.on_fast_configure(invalid_username=True)

    def on_room_invitation_rejected_response(self, _dialog, _response_id, username):
        core.privatechat.show_user(username)

    def on_room_invitation_rejected(self, username):

        from pynicotine.gtkgui.widgets.dialogs import OptionDialog

        OptionDialog(
            application=self,
            title=_("Room Invitation Rejected"),
            message=_("User %(user)s has not enabled private room invitations. Message them and ask "
                      "them to do so before inviting them again.") % {"user": username},
            buttons=[
                ("cancel", _("_Cancel")),
                ("open_chat", _("Open _Private Chat"))
            ],
            callback=self.on_room_invitation_rejected_response,
            callback_data=username
        ).present()

    def on_user_status(self, msg):
        if msg.username == core.users.login_username:
            self._update_user_status()

    # Actions #

    def on_connect(self, *_args):
        if core.users.login_status == UserStatus.OFFLINE:
            core.connect()

    def on_disconnect(self, *_args):
        if core.users.login_status != UserStatus.OFFLINE:
            core.disconnect()

    def on_sign_out(self, *_args):

        if config.need_config():
            self.on_fast_configure()
            return

        from pynicotine.gtkgui.sdsignin import create_sign_out_dialog
        create_sign_out_dialog(self).present()

    def on_soulseek_privileges(self, *_args):
        core.users.request_check_privileges(should_open_url=True)

    def on_preferences(self, *_args, page_id=None):
        """Settings in 12 sections. Nicotine+'s preferences window is gone."""

        if not self.window.is_visible():
            # Settings is a page of the window: with the window in the tray, it opened where nobody could see it
            self.activate()

        if page_id == "ignored-users":
            # Bans are in Social › ··· › Banned users
            if self.window.sd_users is not None:
                self.window.sd_users.on_show_banned()
            return

        if self.sd_settings is None:
            from pynicotine.gtkgui.sdsettings import SouldiggerSettings
            self.sd_settings = SouldiggerSettings(self)

        self.sd_settings.present()

        if page_id in {"shares", "tools", "about"}:
            self.sd_settings.show_section(page_id)

    def on_set_debug_level(self, action, state, level):

        if state.get_boolean():
            log.add_log_level(level)
        else:
            log.remove_log_level(level)

        action.set_state(state)

    def on_debug_downloads(self, action, state):
        self.on_set_debug_level(action, state, "download")

    def on_debug_uploads(self, action, state):
        self.on_set_debug_level(action, state, "upload")

    def on_debug_searches(self, action, state):
        self.on_set_debug_level(action, state, "search")

    def on_debug_chat(self, action, state):
        self.on_set_debug_level(action, state, "chat")

    def on_debug_connections(self, action, state):
        self.on_set_debug_level(action, state, "connection")

    def on_debug_messages(self, action, state):
        self.on_set_debug_level(action, state, "message")

    def on_debug_transfers(self, action, state):
        self.on_set_debug_level(action, state, "transfer")

    def on_debug_miscellaneous(self, action, state):
        self.on_set_debug_level(action, state, "miscellaneous")

    def on_fast_configure(self, *_args, invalid_password=False, invalid_username=False):

        is_first_run = self.fast_configure is not None and self.fast_configure.is_visible()

        if config.sections["server"]["login"] and not is_first_run:
            # You've already been through the assistant: only the account is missing
            from pynicotine.gtkgui.sdsignin import SignInDialog

            if self.sign_in_dialog is not None:
                self.sign_in_dialog.close()

            self.sign_in_dialog = SignInDialog(
                self, invalid_password=invalid_password, invalid_username=invalid_username)
            self.sign_in_dialog.present()
            return

        if self.fast_configure is None:
            # The first-run assistant in 4 steps
            from pynicotine.gtkgui.sdwizard import SouldiggerWizard
            self.fast_configure = SouldiggerWizard(self)

        if (invalid_password or invalid_username) and self.fast_configure.is_visible():
            self.fast_configure.show_account_error(invalid_password, invalid_username)
            return

        self.fast_configure.invalid_password = invalid_password
        self.fast_configure.invalid_username = invalid_username

        self.fast_configure.present()

    def on_guided_tour(self, *_args):
        self.start_tour()

    def on_sd_my_profile(self, *_args):
        """Your own profile, history and statistics."""

        users_view = getattr(self.window, "sd_users", None)

        if users_view is not None:
            users_view.show_own_profile()

    def start_tour(self):
        """The guided tour of 9 stops."""

        chrome = getattr(self.window, "sd_chrome", None)

        if chrome is None:
            return

        if self.sd_tour is None:
            from pynicotine.gtkgui.sdtour import GuidedTour
            self.sd_tour = GuidedTour(self.window, chrome)

        self.sd_tour.start()

    def show_help(self, topic_id=None):
        """The basic help, F1."""

        if self.sd_help is None:
            from pynicotine.gtkgui.sdhelp import HelpDialog
            self.sd_help = HelpDialog(self)

        self.sd_help.pending_topic = topic_id

        if self.sd_help.is_visible():
            self.sd_help.show_topic(topic_id or "soulseek")

        self.sd_help.present()

    def show_report_error(self, extra=None):
        """Report an Error."""

        from pynicotine.gtkgui.sddata import ReportErrorDialog
        ReportErrorDialog(self, extra=extra).present()

    def show_import(self, done_callback=None):
        """Bring Your Data from Nicotine+ or SoulseekQt."""

        from pynicotine.gtkgui.sdimportdialog import ImportDialog
        ImportDialog(self, done_callback=done_callback).present()

    def show_restore_backup(self, *_args):
        """Restore a Backup, on this computer or on a new one."""

        from pynicotine.gtkgui.sdrestoredialog import choose_backup
        choose_backup(self)

    def show_delete_data(self):
        """Delete My Data."""

        from pynicotine.gtkgui.sddata import DeleteDataDialog
        DeleteDataDialog(self).present()

    def on_keyboard_shortcuts(self, *_args):
        # The keyboard shortcuts are a topic of the help
        self.show_help()

    def on_chat_history(self, *_args):
        self.chat_history.present()

    def on_room_list(self, *_args):

        sd_chrome = getattr(self.window, "sd_chrome", None)

        if sd_chrome is not None:
            # All Rooms on the right of the Chat, not in a dialog
            sd_chrome.chat_sidebar.show_directory()
            return

        self.room_list.present()

    def on_transfer_statistics(self, *_args):
        """Your profile › Statistics; Nicotine+'s statistics window is gone."""

        users_view = getattr(self.window, "sd_users", None)

        if users_view is not None:
            users_view.show_own_profile(page_id="stats")

    def on_report_bug(self, *_args):
        self.show_report_error()

    def on_wishlist(self, *_args):
        # Wishes are inside Search
        self.window.search.show_wishes()

    def on_about(self, *_args):
        # Settings › About; Nicotine+ is credited there
        self.on_preferences(page_id="about")

    def on_chatroom_notification_activated(self, _action, room_variant):

        self.activate()

        room_name = room_variant.get_string()
        core.chatrooms.show_room(room_name)

    def on_private_chat_notification_activated(self, _action, user_variant):

        self.activate()

        username = user_variant.get_string()
        core.privatechat.show_user(username)

    def on_search_notification_activated(self, _action, search_token_variant):

        self.activate()

        search_token = int(search_token_variant.get_string())
        core.search.show_search(search_token)

    def on_sd_notification_activated(self, _action, target_variant):

        self.activate()
        self._open_notification_target(target_variant.get_string())

    def _open_notification_target(self, target):
        """The place each kind of notification leads to."""

        place, argument = parse_target(target)
        window = self.window

        if place == "uploads":
            window.change_main_page(window.uploads_page)

            if argument:
                self.select_upload_rows(argument)

        elif place == "downloads":
            if argument and window.sd_chrome is not None:
                # A finished album: selected and in sight, as the bell's line does
                window.sd_chrome.bell.show_download_folder(argument)
            else:
                window.change_main_page(window.downloads_page)

        elif place == "person":
            if argument and window.sd_users is not None:
                window.sd_users.show_user(argument)

        elif place == "shares":
            window.change_main_page(window.myshares.page)

        elif place == "requests":
            window.change_main_page(window.myshares.page)
            window.myshares.show_requests()

        elif place == "wishes":
            if argument:
                # A wish found: its results, as the bell's line does
                window.search.open_wish(argument)
            else:
                window.change_main_page(window.search_page)
                window.search.show_wishes()

        elif place == "url":
            if argument.startswith("https://github.com/"):
                open_uri(argument)

        elif place == "activity":
            # A summary of several notices: the page where they are one by one
            if window.sd_chrome is not None:
                window.sd_chrome.bell.show_page()

        return place

    def select_upload_rows(self, username):
        """Their first row in Uploads, selected and in sight. Also for the bell's lines about uploads."""

        tree_view = self.window.uploads.tree_view

        for iterator in list(tree_view.iterators.values()):
            if getattr(tree_view.get_row_value(iterator, "transfer_data"), "username", None) == username:
                tree_view.unselect_all_rows()
                tree_view.select_row(iterator)
                break

    def on_downloads(self, *_args):
        self.activate()
        self.window.change_main_page(self.window.downloads_page)

    def on_uploads(self, *_args):
        self.activate()
        self.window.change_main_page(self.window.uploads_page)

    def on_private_chat(self, *_args):
        self.activate()
        self.window.change_main_page(self.window.private_page)

    def on_chat_rooms(self, *_args):
        self.activate()
        self.window.change_main_page(self.window.chatrooms_page)

    def on_searches(self, *_args):
        self.activate()
        self.window.change_main_page(self.window.search_page)

    def on_message_users_response(self, dialog, _response_id, target):

        message = dialog.get_entry_value().strip()

        if message:
            core.privatechat.send_message_users(target, message)

    def on_message_downloading_users(self, *_args):

        from pynicotine.gtkgui.widgets.dialogs import EntryDialog

        EntryDialog(
            application=self,
            title=_("Message Downloading Users"),
            message=_("Send private message to all users who are downloading from you:"),
            action_button_label=_("_Send"),
            callback=self.on_message_users_response,
            callback_data=MessageTarget.DOWNLOADING,
            show_emoji_icon=True
        ).present()

    def on_message_buddies(self, *_args):

        from pynicotine.gtkgui.widgets.dialogs import EntryDialog

        EntryDialog(
            application=self,
            title=_("Message Buddies"),
            message=_("It goes in private to each one who is connected now."),
            action_button_label=_("_Send"),
            callback=self.on_message_users_response,
            callback_data=MessageTarget.BUDDIES,
            show_emoji_icon=True
        ).present()

    def on_rescan_shares(self, *_args):
        self.is_rescan_asked = True
        core.shares.rescan_shares()

    def on_shares_ready(self, successful):
        """Only for the scan you ask for: the ones it does by itself are told in the status bar."""

        from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED  # pylint: disable=import-outside-toplevel

        if self.is_rescan_asked and successful and SOULDIGGER_THEME_ENABLED:
            from pynicotine.gtkgui.myshares import get_missing_shares_text  # pylint: disable=import-outside-toplevel

            missing_text = get_missing_shares_text()
            self.on_note(missing_text or _("Shared folders up to date"), is_error=missing_text is not None)

        self.is_rescan_asked = False

    def on_stop_scanner(self, *_args):
        core.shares.stop_scanner()

    def on_browse_public_shares(self, *_args):
        core.userbrowse.browse_local_shares(permission_level=PermissionLevel.PUBLIC, new_request=True)

    def on_browse_buddy_shares(self, *_args):
        core.userbrowse.browse_local_shares(permission_level=PermissionLevel.BUDDY, new_request=True)

    def on_browse_trusted_shares(self, *_args):
        core.userbrowse.browse_local_shares(permission_level=PermissionLevel.TRUSTED, new_request=True)

    def on_load_shares_from_disk_selected(self, selected_file_paths, _data):
        for file_path in selected_file_paths:
            core.userbrowse.load_shares_list_from_disk(file_path)

    def on_load_shares_from_disk(self, *_args):

        from pynicotine.gtkgui.widgets.filechooser import FileChooser

        FileChooser(
            application=self,
            title=_("Select a Saved Shares List File"),
            callback=self.on_load_shares_from_disk_selected,
            initial_folder=core.userbrowse.create_user_shares_folder(),
            select_multiple=True
        ).present()

    def on_personal_profile(self, *_args):
        core.userinfo.show_user()

    def on_configure_shares(self, *_args):
        self.on_preferences(page_id="shares")

    def on_configure_ignored_users(self, *_args):
        self.on_preferences(page_id="ignored-users")

    def show_tray_menu(self, point):
        """A right click on the tray icon, on Windows. False with the classic look, that keeps the menu of Windows."""

        from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED  # pylint: disable=import-outside-toplevel

        if not SOULDIGGER_THEME_ENABLED or getattr(self.window, "sd_chrome", None) is None:
            return False

        if self.sd_tray_menu is None:
            from pynicotine.gtkgui.sdtraymenu import TrayMenu  # pylint: disable=import-outside-toplevel
            self.sd_tray_menu = TrayMenu(self)

        self.sd_tray_menu.show(point)
        return True

    def on_window_hide_unhide(self, *_args):

        if self.window.is_visible():
            self.window.hide()
            return

        self.activate()

    def on_away_accelerator(self, action, *_args):
        """Ctrl+H: Away/Online toggle."""

        current_time = time.monotonic()

        if (current_time - action.cooldown_time) >= 1:
            # Prevent rapid key-repeat toggling to avoid server ban
            self.on_away()
            action.cooldown_time = current_time

    def on_away(self, *_args):
        """Away/Online status button."""

        if core.users.login_status == UserStatus.OFFLINE:
            core.connect()
            return

        core.users.set_away_mode(core.users.login_status != UserStatus.AWAY, save_state=True)

    # Running #

    def _raise_exception(self, exc_value):
        raise exc_value

    def _show_critical_error_dialog_response(self, _dialog, response_id, data):

        loop, error = data

        if response_id == "sd_report":
            # The same dialog as Report an Error, with the error in it
            from pynicotine.gtkgui.sddata import ReportErrorDialog

            report_dialog = ReportErrorDialog(self, extra=error)
            report_dialog.close_callback = lambda *_args: self._show_critical_error_dialog(error, loop)
            report_dialog.present()
            return

        if response_id == "copy_report_bug":
            from pynicotine.gtkgui.widgets import clipboard

            clipboard.copy_text(error)
            open_uri(pynicotine.__issue_tracker_url__)

            self._show_critical_error_dialog(error, loop)
            return

        loop.quit()

    def _show_critical_error_dialog(self, error, loop):

        from pynicotine.gtkgui.widgets.dialogs import OptionDialog
        from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED

        if SOULDIGGER_THEME_ENABLED:
            OptionDialog(
                application=self,
                title=_("Digsikah has to close"),
                message=_("Something went wrong and Digsikah needs to close. If you tell us about it, we can fix "
                          "it: “Report the Error” shows you exactly what would be sent."),
                long_message=error,
                buttons=[
                    ("quit", _("_Close Digsikah")),
                    ("sd_report", _("_Report the error…"))
                ],
                callback=self._show_critical_error_dialog_response,
                callback_data=(loop, error)
            ).present()
            return

        OptionDialog(
            application=self,
            title=_("Critical Error"),
            message=_("Digsikah has encountered a critical error and needs to exit. "
                      "Please copy the following message and include it in a bug report:"),
            long_message=error,
            buttons=[
                ("quit", _("_Quit Digsikah")),
                ("copy_report_bug", _("_Copy & Report Bug"))
            ],
            callback=self._show_critical_error_dialog_response,
            callback_data=(loop, error)
        ).present()

    def _on_critical_error(self, exc_type, exc_value, exc_traceback):

        if self.ci_mode:
            core.quit()
            self._raise_exception(exc_value)
            return

        from traceback import format_tb

        # Check if exception occurred in a plugin
        if exc_traceback is not None:
            traceback = exc_traceback

            while traceback.tb_next:
                file_path = traceback.tb_frame.f_code.co_filename

                for plugin_name in core.pluginhandler.loaded_plugins:
                    plugin_path = core.pluginhandler.get_plugin_path(plugin_name)

                    if file_path.startswith(plugin_path):
                        core.pluginhandler.show_plugin_error(plugin_name, exc_value)
                        return

                traceback = traceback.tb_next

        # Show critical error dialog
        loop = GLib.MainLoop()
        gtk_version = f"{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}"
        error = (f"{pynicotine.__application_name__} Version: {pynicotine.__version__}\nGTK Version: {gtk_version}\n"
                 f"Python Version: {sys.version.split()[0]} ({sys.platform})\n\n"
                 f"Type: {exc_type}\nValue: {exc_value}\nTraceback: {''.join(format_tb(exc_traceback))}")

        if core.privacy is not None:
            core.privacy.error_log.add_crash(error)

        self._show_critical_error_dialog(error, loop)

        # Keep dialog open if error occurs on startup
        loop.run()

        # Dialog was closed, quit
        sys.excepthook = None
        core.quit()

        # Process 'quit' event after slight delay in case thread event loop is stuck
        GLib.idle_add(lambda: events.process_thread_events() == -1, priority=GLib.PRIORITY_HIGH_IDLE)

        # Log exception in terminal
        self._raise_exception(exc_value)

    def on_critical_error(self, exc_type, exc_value, exc_traceback):

        if threading.current_thread() is threading.main_thread():
            self._on_critical_error(exc_type, exc_value, exc_traceback)
            return

        # Raise exception in the main thread
        GLib.idle_add(self._raise_exception, exc_value, priority=GLib.PRIORITY_HIGH_IDLE)

    def on_process_thread_events(self):
        return events.process_thread_events()

    def on_startup(self, *_args):

        sdturns.install()
        core.init_components(isolated_mode=self.isolated_mode)

        for event_name, callback in (
            ("confirm-quit", self.on_confirm_quit),
            ("invalid-password", self.on_invalid_password),
            ("invalid-username", self.on_invalid_username),
            ("room-invitation-rejected", self.on_room_invitation_rejected),
            ("quit", self._instance.quit),
            ("server-login", self.on_server_login),
            ("server-disconnect", self.on_server_disconnect),
            ("setup", self.on_fast_configure),
            ("shares-ready", self.on_shares_ready),
            ("show-notification", self._show_notification),
            ("souldigger-note", self.on_note),
            ("show-chatroom-notification", self._show_chatroom_notification),
            ("show-download-notification", self._show_download_notification),
            ("show-private-chat-notification", self._show_private_chat_notification),
            ("show-search-notification", self._show_search_notification),
            ("show-upload-notification", self._show_upload_notification),
            ("user-status", self.on_user_status)
        ):
            events.connect(event_name, callback)

        from pynicotine.gtkgui.widgets.theme import load_icons
        from pynicotine.gtkgui.widgets.trayicon import TrayIcon

        load_icons()

        self._set_up_actions()
        self._set_up_action_accels()

        self.tray_icon = TrayIcon(self)

    def on_activate(self, *_args):

        if self.window:
            # Show the window of the running application instance
            self.window.present()
            return

        from pynicotine.sddb import is_from_newer_version

        if is_from_newer_version():
            self._show_newer_data()
            return

        from pynicotine.gtkgui.dialogs.chathistory import ChatHistory
        from pynicotine.gtkgui.dialogs.roomlist import RoomList
        from pynicotine.gtkgui.mainwindow import MainWindow

        self.window = MainWindow(self)
        self.chat_history = ChatHistory(self)
        self.room_list = RoomList(self)

        core.start()

        # Process thread events 10 times per second.
        # High priority to ensure there are no delays.
        GLib.timeout_add(100, self.on_process_thread_events, priority=GLib.PRIORITY_HIGH_IDLE)

        gtk_version = f"{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}"
        log.add(_("Loaded %(program)s %(version)s"), {"program": "GTK", "version": gtk_version})

        if config.sections["server"]["auto_connect_startup"]:
            core.connect()

        # The menu of the taskbar button, once there's nothing else to do
        GLib.timeout_add(1500, self._add_taskbar_menu, priority=GLib.PRIORITY_LOW)

        # Check command line option and config option
        start_hidden = self.start_hidden or config.sections["ui"]["startup_hidden"]
        is_tray_icon_enabled = self.tray_icon.available and config.sections["ui"]["trayicon"]

        if start_hidden and is_tray_icon_enabled:
            return

        self.window.present()

        if start_hidden:
            self.window.minimize()
            return

        # What's new, once, after an update
        from pynicotine.gtkgui import sdnews
        GLib.timeout_add(800, lambda: sdnews.show_if_updated(self) and False)

    def _add_taskbar_menu(self):

        if (self._instance.get_flags() & Gio.ApplicationFlags.NON_UNIQUE
                or self._instance.get_dbus_connection() is None):
            # Another copy opened with its own settings, or no way to pass it the order: it would do nothing
            return False

        from pynicotine import sdjumplist
        from pynicotine.gtkgui.widgets.theme import add_colors_listener

        sdjumplist.add_quit()
        add_colors_listener(sdjumplist.add_quit)
        self.sd_has_taskbar_menu = True
        return False

    def _show_newer_data(self):
        """An older Digsikah over the data of a newer one. Nothing opens, nothing is shared and nothing is written."""

        from pynicotine.gtkgui.widgets.dialogs import OptionDialog
        from pynicotine.gtkgui.widgets.theme import set_global_style
        from pynicotine.sdprivacy import RELEASES_URL

        # The window usually does it, and there's none here
        set_global_style(self.isolated_mode)

        loop = GLib.MainLoop()
        dialog = OptionDialog(
            application=self,
            title=_("This version of Digsikah is too old"),
            message=_("Your data was saved by a newer version of Digsikah. Install the latest one to open it.") + "\n\n"
            + _("Nothing has been changed or deleted."),
            buttons=[("cancel", _("_Close Digsikah")), ("download", _("See the latest version"))],
            callback=lambda *_args: open_uri(RELEASES_URL)
        )
        dialog.widget.connect("close-request", lambda *_args: loop.quit())
        dialog.present()
        loop.run()

        config.config_loaded = False
        sys.excepthook = None
        core.quit()
        GLib.idle_add(lambda: events.process_thread_events() == -1, priority=GLib.PRIORITY_HIGH_IDLE)

    def on_open(self, _application, files, _num_files, _hint):

        self.activate()

        self._pending_files.extend(files)
        core.connect()
        self.window.present()

        if core.users.login_status != UserStatus.OFFLINE:
            self._open_pending_files()

    def on_confirm_quit_request(self, *_args):
        core.confirm_quit()

    def on_force_quit_request(self, *_args):
        core.quit()

    def on_quit_request(self, *_args):

        if not core.uploads.has_active_uploads() or not config.sections["ui"]["exitdialog"]:
            # Nobody is halfway through a download, or you turned the question off in Settings
            core.quit()
            return

        core.confirm_quit()

    def on_query_end(self, *_args):
        self._inhibit_logout(_("Saving configuration…"))
        core.quit()

    def on_shutdown(self, *_args):

        sdturns.uninstall()

        if self.sd_has_taskbar_menu:
            from pynicotine import sdjumplist
            sdjumplist.remove_quit()

        if self.fast_configure is not None:
            self.fast_configure.destroy()

        if self.chat_history is not None:
            self.chat_history.destroy()

        if self.room_list is not None:
            self.room_list.destroy()

        if self.file_properties is not None:
            self.file_properties.destroy()

        if self.sd_settings is not None:
            self.sd_settings.destroy()

        if self.sd_tour is not None:
            self.sd_tour.destroy()

        if self.sd_tray_menu is not None:
            self.sd_tray_menu.destroy()

        if self.sd_help is not None:
            self.sd_help.destroy()

        if self.spell_checker is not None:
            self.spell_checker.destroy()

        if self.window is not None:
            self.window.destroy()

        if self.tray_icon is not None:
            self.tray_icon.destroy()

        self._uninhibit_logout()
        self.__dict__.clear()
