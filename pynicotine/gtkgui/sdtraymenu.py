# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The menu of the tray icon on Windows (right click), with the rows of the avatar's menu, only tighter, instead of the
white menu of Windows. A small window of its own, because the one of the program may be hidden in the tray. It closes
when you choose ("Away" is a switch, and leaves it open), click elsewhere or press Esc; the arrows, Home and End go
through the rows, as in any menu.

The other systems draw the menu of their tray themselves, from the items of widgets/trayicon.py."""

import sys

from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.slskmessages import UserStatus

SCREEN_MARGIN = 12  # px from the edge of the work area, as the flyouts of Windows 11


def menu_position(point, width, height, work_area, margin):
    """From the click up and to the right, as the menus of the taskbar. Down if there's no room above (the taskbar at
    the top), and never past the edges of the screen."""

    x_pos, y_pos = point
    left, top, right, bottom = work_area

    if y_pos - height >= top + margin:
        y_pos -= height

    return (max(left + margin, min(x_pos, right - width - margin)),
            max(top + margin, min(y_pos, bottom - height - margin)))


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


class TrayMenu:

    def __init__(self, application):

        self.application = application
        self.away_item = None
        self.is_announced = False

        self.menu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=4, margin_end=4, margin_top=4,
                            margin_bottom=4)
        add_css_class(self.menu, "sd-me-menu")
        add_css_class(self.menu, "sd-tray-menu")
        add_css_class(self.menu, "sd-main")

        self.window = Gtk.Window(child=self.menu, decorated=False, resizable=False, title="Digsikah",
                                 hide_on_close=True)
        application.add_window(self.window)
        add_css_class(self.window, "sd-tray-window")
        self.window.connect("notify::is-active", self.on_active_changed)

        Accelerator("Escape", self.window, self.on_escape)
        key_controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        key_controller.connect("key-pressed", self.on_key_pressed)
        self.window.add_controller(key_controller)

    def destroy(self):
        self.window.destroy()

    def _get_rows(self):
        return [child for child in self.menu if isinstance(child, Gtk.Button) and child.is_sensitive()]

    def update(self):

        chrome = self.application.window.sd_chrome
        status = core.users.login_status

        while (child := self.menu.get_first_child()) is not None:
            self.menu.remove(child)

        is_shown = self.application.window.is_visible()
        show_item = chrome.create_menu_item(
            _("Hide Digsikah") if is_shown else _("Show Digsikah"), "sd-logo-symbolic")
        add_css_class(show_item, "sd-tray-show")
        show_item.connect("clicked", self.on_item, self.application.on_window_hide_unhide)
        self.menu.append(show_item)
        self.menu.append(Gtk.Separator())

        if status == UserStatus.OFFLINE:
            connect_item = chrome.create_menu_item(_("Connect"), "sd-fl-plug-connected-symbolic")
            connect_item.connect("clicked", self.on_item, self.application.on_connect)
            self.menu.append(connect_item)
        else:
            if self.away_item is None:
                self.away_item = chrome.create_away_item()

            self.menu.append(self.away_item)
            disconnect_item = chrome.create_menu_item(_("Disconnect"), "sd-fl-plug-disconnected-symbolic")
            disconnect_item.connect("clicked", self.on_item, self.application.on_disconnect)
            self.menu.append(disconnect_item)

        self.menu.append(Gtk.Separator())
        quit_item = chrome.create_menu_item(_("Quit Digsikah"), "sd-fl-power-symbolic")
        quit_item.connect("clicked", self.on_item, self.application.on_quit_request)
        self.menu.append(quit_item)

        for row in self.menu:
            if isinstance(row, Gtk.Button):
                row.get_child().set_spacing(8)

    def show(self, point=None):

        self.update()

        self.window.present()

        if sys.platform == "win32" and point is not None:
            # At once, not to flash in the middle of the screen, and again when it has its final size
            self._place(point)
            self._tell_windows(is_open=True)
            idle_add(self._place, point)

        # No row chosen until you use the keyboard, as any menu opened with the mouse
        self.window.set_focus(None)
        self.window.set_focus_visible(False)

    def _place(self, point):

        return place_window(self.window, lambda *args: menu_position(point, *args), point=point)

    def _tell_windows(self, is_open):
        """The events that Windows sends for its own menus. Screen readers use them, and so does the taskbar: without
        them, the box of hidden icons (^) closes as soon as the pointer goes from the icon to the menu."""

        surface = self.window.get_surface()

        if sys.platform != "win32" or surface is None or is_open == self.is_announced:
            return

        from ctypes import windll, wintypes  # pylint: disable=import-outside-toplevel

        self.is_announced = is_open
        h_wnd = wintypes.HWND(surface.get_handle())
        objid_menu, objid_client = -1, -4
        menu_start, menu_end, popup_start, popup_end = 0x0004, 0x0005, 0x0006, 0x0007

        events = (((menu_start, objid_menu), (popup_start, objid_client)) if is_open
                  else ((popup_end, objid_client), (menu_end, objid_menu)))

        for event, object_id in events:
            windll.user32.NotifyWinEvent(event, h_wnd, object_id, 0)

    def close(self, *_args):
        self._tell_windows(is_open=False)
        self.window.set_visible(False)

    def on_item(self, _button, callback):
        # Closed first: what comes next may open a window
        self.close()
        callback()

    def on_active_changed(self, *_args):

        # A click elsewhere closes it
        if self.window.get_visible() and not self.window.is_active():
            self.close()

    def on_escape(self, *_args):
        self.close()
        return True

    def on_key_pressed(self, _controller, keyval, _keycode, _state):

        rows = self._get_rows()
        focused = self.window.get_focus()
        index = rows.index(focused) if focused in rows else None

        if keyval in {Gdk.KEY_Down, Gdk.KEY_KP_Down}:
            index = 0 if index is None else (index + 1) % len(rows)

        elif keyval in {Gdk.KEY_Up, Gdk.KEY_KP_Up}:
            index = -1 if index is None else index - 1

        elif keyval in {Gdk.KEY_Home, Gdk.KEY_KP_Home}:
            index = 0

        elif keyval in {Gdk.KEY_End, Gdk.KEY_KP_End}:
            index = -1

        else:
            return False

        self.window.set_focus_visible(True)
        rows[index].grab_focus()
        return True
