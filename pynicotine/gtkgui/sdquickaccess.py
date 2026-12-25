# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Quick access from the tray, like PowerToys' Quick Access: a left click on the tray icon opens a small flyout above
the taskbar, at the bottom right, with the state of the connection and the transfers and a few buttons. A right
click still opens the menu. It closes when you click elsewhere or press Esc.

GTK can't place a window, so on Windows it is moved with SetWindowPos, and it's made a tool window so it doesn't
show up on the taskbar or in Alt+Tab. On other systems it just opens in the middle of the screen."""

import sys

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.slskmessages import UserStatus

REFRESH_TIME = 2  # seconds, only while it's open
WIDTH = 320
SCREEN_MARGIN = 12  # px from the edge of the work area, as the flyouts of Windows 11


def _row(icon_name, title):

    box = Gtk.Box(spacing=12)
    icon = sdlayout.first_line_icon(icon_name)
    add_css_class(icon, "sd-t2")
    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
    title_label = Gtk.Label(label=title, xalign=0)
    value_label = Gtk.Label(xalign=0, wrap=True)
    add_css_class(value_label, "sd-t2")
    add_css_class(value_label, "sd-small")
    texts.append(title_label)
    texts.append(value_label)
    box.append(icon)
    box.append(texts)
    return box, value_label


def _tile(icon_name, label):
    """A button with the icon above a short label, as the tiles of Windows 11's quick settings: long labels
    wrap to a second line instead of being cut with "…"."""

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=4, margin_bottom=4)
    icon = Gtk.Image(icon_name=icon_name)
    label_widget = Gtk.Label(label=label, wrap=True, justify=Gtk.Justification.CENTER, lines=2)
    label_widget.set_ellipsize(3)  # Pango.EllipsizeMode.END, only past the second line
    box.append(icon)
    box.append(label_widget)
    button = Gtk.Button(child=box)
    button.update_property([Gtk.AccessibleProperty.LABEL], [label])
    return button, icon, label_widget


def quick_access_position(width, height, work_area, margin):
    """Above the taskbar, at the bottom right (or wherever the taskbar is, inside the work area)."""

    _left, _top, right, bottom = work_area
    return right - width - margin, bottom - height - margin


def place_window(window, get_position, point=None):
    """Windows only. Puts a window of the tray where get_position(width, height, work_area, margin) says, on top of the
    others and without a button on the taskbar. In the screen of point, or in the main one."""

    try:
        from ctypes import byref, sizeof, Structure, windll, wintypes  # pylint: disable=import-outside-toplevel

        surface = window.get_surface()

        if surface is None:
            return False

        class MONITORINFO(Structure):
            _fields_ = [("cb_size", wintypes.DWORD), ("rc_monitor", wintypes.RECT), ("rc_work", wintypes.RECT),
                        ("dw_flags", wintypes.DWORD)]

        h_wnd = surface.get_handle()
        user32 = windll.user32

        # A tool window: not on the taskbar nor in Alt+Tab
        gwl_exstyle = -20
        ws_ex_toolwindow = 0x00000080
        ws_ex_appwindow = 0x00040000
        ex_style = user32.GetWindowLongW(h_wnd, gwl_exstyle)
        user32.SetWindowLongW(h_wnd, gwl_exstyle, (ex_style | ws_ex_toolwindow) & ~ws_ex_appwindow)

        work_area = wintypes.RECT()
        user32.SystemParametersInfoW(0x0030, 0, byref(work_area), 0)  # SPI_GETWORKAREA

        if point is not None:
            monitor_info = MONITORINFO(cb_size=sizeof(MONITORINFO))
            monitor_from_point = user32.MonitorFromPoint
            monitor_from_point.restype = wintypes.HMONITOR
            monitor = monitor_from_point(wintypes.POINT(*point), 2)  # MONITOR_DEFAULTTONEAREST

            if user32.GetMonitorInfoW(wintypes.HMONITOR(monitor), byref(monitor_info)):
                work_area = monitor_info.rc_work

        window_rect = wintypes.RECT()
        user32.GetWindowRect(h_wnd, byref(window_rect))
        x_pos, y_pos = get_position(
            window_rect.right - window_rect.left, window_rect.bottom - window_rect.top,
            (work_area.left, work_area.top, work_area.right, work_area.bottom),
            round(SCREEN_MARGIN * surface.get_scale_factor()))

        # As a handle: a plain -1 is 32 bits, and if it's not taken for HWND_TOPMOST, the window stays where it was
        hwnd_topmost = wintypes.HWND(-1)
        swp_nosize = 0x0001
        swp_showwindow = 0x0040
        user32.SetWindowPos(wintypes.HWND(h_wnd), hwnd_topmost, x_pos, y_pos, 0, 0, swp_nosize | swp_showwindow)
        user32.SetForegroundWindow(h_wnd)

    except Exception as error:  # pylint: disable=broad-except
        from pynicotine.logfacility import log  # pylint: disable=import-outside-toplevel
        log.add_debug("The window of the tray couldn't be placed: %s", error)

    return False


class QuickAccess:

    def __init__(self, application):

        self.application = application
        self.timer_id = None

        self.window = Gtk.Window(decorated=False, resizable=False, title=_("Quick access"), default_width=WIDTH,
                                 hide_on_close=True)
        application.add_window(self.window)
        add_css_class(self.window, "sd-quick-access")

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=16, margin_end=16,
                          margin_top=16, margin_bottom=16)
        add_css_class(content, "sd-main")

        header = Gtk.Box(spacing=8)
        logo = Gtk.Image(icon_name="sd-logo-symbolic")
        title = Gtk.Label(label="Digsikah", xalign=0, hexpand=True)
        add_css_class(logo, "sd-logo")
        add_css_class(title, "sd-settings-row-title")
        header.append(logo)
        header.append(title)

        connection_row, self.connection_label = _row("sd-globe-symbolic", _("Connection"))
        downloads_row, self.downloads_label = _row("sd-arrow-download-symbolic", _("Downloads"))
        uploads_row, self.uploads_label = _row("sd-arrow-upload-symbolic", _("Uploads"))

        # The quick buttons, two by two, as the tiles of Windows 11's quick settings
        grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True)
        self.away_button, self.away_icon, self.away_label = _tile("sd-fl-person-clock-symbolic", _("Away"))
        self.away_button.connect("clicked", self.on_away)
        self.pause_button, _icon, _label = _tile("sd-pause-symbolic", _("Pause downloads"))
        self.pause_button.connect("clicked", self.on_pause_downloads)
        folder_button, _icon, _label = _tile("sd-folder-open-symbolic", _("Download folder"))
        folder_button.connect("clicked", self.on_open_downloads_folder)
        settings_button, _icon, _label = _tile("sd-settings-symbolic", _("Settings"))
        settings_button.connect("clicked", self.on_settings)

        for index, button in enumerate((self.away_button, self.pause_button, folder_button, settings_button)):
            grid.attach(button, index % 2, index // 2, 1, 1)

        open_button = Gtk.Button(label=_("Show Digsikah"))
        add_css_class(open_button, "suggested-action")
        open_button.connect("clicked", self.on_open)

        for widget in (header, connection_row, downloads_row, uploads_row, grid, open_button):
            content.append(widget)

        self.window.set_child(content)
        self.window.connect("notify::is-active", self.on_active_changed)
        self.window.connect("map", self.on_map)
        self.window.connect("unmap", self.on_unmap)
        Accelerator("Escape", self.window, self.on_escape)

    def destroy(self):
        self.on_unmap()
        self.window.destroy()

    # Showing #

    def toggle(self):

        if self.window.get_visible():
            self.window.set_visible(False)
            return

        self.update()
        self.window.present()

        if sys.platform == "win32":
            GLib.idle_add(place_window, self.window, quick_access_position)

    # State #

    def update(self):

        from pynicotine.gtkgui import sdstatus  # pylint: disable=import-outside-toplevel

        status = core.users.login_status
        self.connection_label.set_label(sdstatus.describe_connection(self.application.window))
        self.downloads_label.set_label(sdstatus.describe_transfers(core.downloads))
        self.uploads_label.set_label(sdstatus.describe_transfers(core.uploads))

        if status == UserStatus.OFFLINE:
            label, icon_name = _("Connect"), "sd-fl-plug-connected-symbolic"
        else:
            # The icons of the account menu: person ✓ online, person with a clock away
            label, icon_name = ((_("Back online"), "sd-fl-person-available-symbolic") if status == UserStatus.AWAY
                                else (_("Away"), "sd-fl-person-clock-symbolic"))

        # While it already tries again on its own, "Connect" does nothing new (as the strip)
        self.away_button.set_sensitive(status != UserStatus.OFFLINE or not getattr(
            getattr(self.application.window, "sd_chrome", None), "offline_connecting", False))
        self.away_label.set_label(label)
        self.away_icon.set_from_icon_name(icon_name)
        self.away_button.update_property([Gtk.AccessibleProperty.LABEL], [label])

        self.pause_button.set_sensitive(sdstatus.has_downloads_on_their_way())
        return True

    def on_map(self, *_args):

        if self.timer_id is None:
            self.timer_id = GLib.timeout_add_seconds(REFRESH_TIME, self.update)

    def on_unmap(self, *_args):

        if self.timer_id is not None:
            GLib.source_remove(self.timer_id)
            self.timer_id = None

    def on_active_changed(self, *_args):

        # A click elsewhere closes it, as every flyout of Windows
        if self.window.get_visible() and not self.window.is_active():
            self.window.set_visible(False)

    def on_escape(self, *_args):
        self.window.set_visible(False)
        return True

    # Buttons #

    def _close_and_open_window(self):
        self.window.set_visible(False)
        self.application.activate()

    def on_open(self, *_args):
        self._close_and_open_window()

    def on_away(self, *_args):
        # Offline, the same button connects (as the tray menu)
        self.application.on_away()
        self.update()

    def on_pause_downloads(self, *_args):

        from pynicotine.gtkgui.sdstatus import pause_downloads  # pylint: disable=import-outside-toplevel
        pause_downloads()
        self.update()

    def on_open_downloads_folder(self, *_args):

        from pynicotine.utils import open_folder_path  # pylint: disable=import-outside-toplevel
        self.window.set_visible(False)
        open_folder_path(core.downloads.get_default_download_folder(), create_folder=True)

    def on_settings(self, *_args):
        self._close_and_open_window()
        self.application.on_preferences()
