# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Home (D-447), as the Dashboard of PowerToys: the state of everything at a glance, with a few quick
actions. It opens from the house button at the top right (Víctor, 12-12) and takes the place of the content,
as Settings and Help, with ← and Esc to go back. It isn't the start page: that's still Downloads."""

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_speed

REFRESH_TIME = 2  # seconds, only while it's open


def describe_connection(window=None):
    """«Connected as víctor», also in the quick access of the tray (D-452). While it tries again on its own,
    «Reconnecting…», as the strip at the top of the window and the status bar."""

    status = core.users.login_status

    if status == UserStatus.OFFLINE:
        if getattr(getattr(window, "sd_chrome", None), "offline_connecting", False):
            return _("Reconnecting…")

        return _("You're not connected")

    if status == UserStatus.AWAY:
        return _("Connected as %s · away") % core.users.login_username

    return _("Connected as %s") % core.users.login_username


def _get_waiting_statuses():

    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel
    return {TransferStatus.QUEUED, TransferStatus.QUEUED_PRIORITIZED, TransferStatus.QUEUED_PRIVILEGED,
            TransferStatus.GETTING_STATUS}


def describe_transfers(transfers):
    """«2 in progress at 1.2 MB/s · 5 waiting», for the downloads or the uploads."""

    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

    waiting = _get_waiting_statuses()
    values = list(transfers.transfers.values()) if transfers is not None else []
    running = [transfer for transfer in values if transfer.status == TransferStatus.TRANSFERRING]
    num_waiting = sum(1 for transfer in values if transfer.status in waiting)
    speed = sum(transfer.speed or 0 for transfer in running)

    if not running and not num_waiting:
        return _("Nothing on its way")

    return _("%(running)s in progress at %(speed)s · %(waiting)s waiting") % {
        "running": len(running), "speed": human_speed(speed), "waiting": num_waiting}


def has_downloads_on_their_way():

    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

    on_their_way = _get_waiting_statuses() | {TransferStatus.TRANSFERRING}
    return any(transfer.status in on_their_way
               for transfer in (core.downloads.transfers.values() if core.downloads is not None else []))


def pause_downloads():
    """Stops the downloads on their way; they stay in the list, to resume them (also the command palette)."""

    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

    on_their_way = {TransferStatus.TRANSFERRING, TransferStatus.QUEUED, TransferStatus.QUEUED_PRIORITIZED,
                    TransferStatus.QUEUED_PRIVILEGED, TransferStatus.GETTING_STATUS}
    downloads = {transfer: None for transfer in core.downloads.transfers.values()
                 if transfer.status in on_their_way}
    core.downloads.abort_downloads(downloads)


class _Card:

    def __init__(self, icon_name, title, button_label, callback):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self.widget, "sd-card")
        add_css_class(self.widget, "sd-settings-card")

        row = Gtk.Box(spacing=16, margin_start=16, margin_end=16, margin_top=8, margin_bottom=8)
        icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-settings-row-icon")
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        title_label = Gtk.Label(label=title, xalign=0, wrap=True)
        add_css_class(title_label, "sd-settings-row-title")
        self.value_label = Gtk.Label(xalign=0, wrap=True)
        add_css_class(self.value_label, "sd-t2")
        add_css_class(self.value_label, "sd-small")
        texts.append(title_label)
        texts.append(self.value_label)

        row.append(icon)
        row.append(texts)

        if button_label is None:
            # A place to go: the whole card is clickable, with ›, as the cards of Settings that take you
            # somewhere (D-338) and Windows 11 Settings
            chevron = Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER)
            add_css_class(chevron, "sd-t2")
            row.append(chevron)
            self.button = Gtk.Button(child=row)
            add_css_class(self.button, "sd-settings-link")
            self.button.connect("clicked", callback)
            self.widget.append(self.button)
            return

        self.button = Gtk.Button(label=button_label, valign=Gtk.Align.CENTER)
        self.button.connect("clicked", callback)
        row.append(self.button)
        self.widget.append(row)

    def set_value(self, text):
        self.value_label.set_label(text)


class Home:

    def __init__(self, window):

        self.window = window
        self.timer_id = None

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=20, margin_end=20,
                       margin_top=20, margin_bottom=24)
        title = Gtk.Label(label=_("Home"), xalign=0, margin_bottom=8)
        add_css_class(title, "sd-settings-title")
        page.append(title)

        # Quick actions, as PowerToys' «Quick access»
        actions = Gtk.Box(spacing=8, margin_bottom=16)
        self.away_button = Gtk.Button()
        self.away_button.connect("clicked", self.on_away)
        self.pause_button = Gtk.Button(label=_("Pause downloads"))
        self.pause_button.connect("clicked", self.on_pause_downloads)
        folder_button = Gtk.Button(label=_("Open the downloads folder"))
        folder_button.connect("clicked", lambda *_args: window.sd_chrome.on_open_downloads_folder())

        for button in (self.away_button, self.pause_button, folder_button):
            actions.append(button)

        page.append(actions)

        self.connection = _Card("sd-globe-symbolic", _("Connection"), _("Connect"), self.on_connect)
        self.downloads = _Card("sd-arrow-download-symbolic", _("Downloads"), None,
                               lambda *_args: self._go_to(window.downloads_page))
        self.uploads = _Card("sd-arrow-upload-symbolic", _("Uploads"), None,
                             lambda *_args: self._go_to(window.uploads_page))
        self.wishes = _Card("sd-star-symbolic", _("Wishes"), None, self.on_wishes)
        self.requests = _Card("sd-lock-symbolic", _("Access requests"), None, self.on_requests)

        for card in (self.connection, self.downloads, self.uploads, self.wishes, self.requests):
            page.append(card.widget)

        scrolled = Gtk.ScrolledWindow(child=Clamp(page, 1000), hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      vexpand=True)
        add_css_class(scrolled, "sd-settings")
        scrolled.connect("map", self.on_map)
        scrolled.connect("unmap", self.on_unmap)
        self.widget = scrolled
        Accelerator("Escape", scrolled, self.on_escape)

    def present(self):
        self.window.sd_chrome.show_settings(self.widget, name="home")
        self.update()

    # State #

    def update(self):

        status = core.users.login_status
        self.connection.set_value(describe_connection(self.window))

        # As the strip at the top: no «Connect» while it's already trying again on its own
        connecting = getattr(self.window.sd_chrome, "offline_connecting", False)
        self.connection.button.set_visible(status == UserStatus.OFFLINE and not connecting)
        self.away_button.set_label(_("Back online") if status == UserStatus.AWAY else _("Away"))
        self.away_button.set_sensitive(status != UserStatus.OFFLINE)

        self.downloads.set_value(describe_transfers(core.downloads))
        self.uploads.set_value(describe_transfers(core.uploads))
        self.pause_button.set_sensitive(has_downloads_on_their_way())

        num_found = getattr(self.window.search, "sd_num_found_wishes", 0) or 0
        self.wishes.set_value(
            ngettext("%s wish found", "%s wishes found", num_found) % num_found if num_found
            else _("None found yet"))

        num_requests = len(core.accessrequests.get_pending()) if core.accessrequests is not None else 0
        self.requests.set_value(
            ngettext("%s waiting for your answer", "%s waiting for your answer", num_requests) % num_requests
            if num_requests else _("None waiting"))

        return True

    def on_map(self, *_args):

        if self.timer_id is None:
            self.timer_id = GLib.timeout_add_seconds(REFRESH_TIME, self.update)

    def on_unmap(self, *_args):

        if self.timer_id is not None:
            GLib.source_remove(self.timer_id)
            self.timer_id = None

    # Actions #

    def _go_to(self, page):
        self.window.sd_chrome.hide_settings()
        self.window.change_main_page(page)

    def on_escape(self, *_args):
        self.window.sd_chrome.hide_settings()
        return True

    def on_connect(self, *_args):
        core.connect()

    def on_away(self, *_args):
        self.window.application.on_away()
        self.update()

    def on_pause_downloads(self, *_args):
        pause_downloads()
        self.update()

    def on_wishes(self, *_args):
        self.window.sd_chrome.hide_settings()
        self.window.search.show_wishes()

    def on_requests(self, *_args):
        self._go_to(self.window.myshares_ui.page)
        self.window.myshares.show_requests()
