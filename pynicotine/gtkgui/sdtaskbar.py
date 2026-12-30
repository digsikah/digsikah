# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The buttons of the player that Windows shows under the window in small, with the pointer over Digsikah in the
taskbar, while there is a song.

The icons are ours; the title above and the shape of the buttons are Windows'. The window in small is in
sdwindowpicture.py."""

import sys

from gi.repository import Gdk
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.logfacility import log

DISABLED_ALPHA = 0.36

PREVIOUS, TOGGLE, NEXT, HEART = BUTTONS = range(0x5D01, 0x5D05)

WM_COMMAND = 0x0111
THBN_CLICKED = 0x1800
THBF_DISABLED, THBF_HIDDEN = 0x1, 0x8
SM_CXSMICON = 49
CLSID_TASKBAR_LIST = "56fdf344-fd6d-11d0-958a-006097c9a090"
IID_TASKBAR_LIST = "ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf"  # ITaskbarList3
HR_INIT, ADD_BUTTONS, UPDATE_BUTTONS = 3, 15, 16


def get_color(text):

    color = Gdk.RGBA()
    color.parse(text)
    return color


def draw_icon(widget, icon_name, size, color):
    """With the processor, so that it doesn't matter whether the window is minimized. Returns bytes and stride."""

    bounds = Graphene.Rect().init(0, 0, size, size)
    snapshot = Gtk.Snapshot()
    # Without anything painted in its corners, the picture would be cut to what there is
    snapshot.append_color(get_color("rgba(0,0,0,0)"), bounds)

    icon = Gtk.IconTheme.get_for_display(widget.get_display()).lookup_icon(
        icon_name, None, size, 1, Gtk.TextDirection.NONE, Gtk.IconLookupFlags.FORCE_SYMBOLIC)
    icon.snapshot_symbolic(snapshot, size, size, [color] * 4)

    renderer = Gsk.CairoRenderer()
    renderer.realize_for_display(Gdk.Display.get_default())

    try:
        texture = renderer.render_texture(snapshot.to_node(), bounds)
    finally:
        renderer.unrealize()

    downloader = Gdk.TextureDownloader.new(texture)
    downloader.set_format(Gdk.MemoryFormat.B8G8R8A8)
    data, stride = downloader.download_bytes()
    return data.get_data(), stride


# Windows #

class TaskbarPlayer:
    """Anything that fails leaves the taskbar as it was."""

    def __init__(self, window, on_button):
        """on_button: called with one of BUTTONS."""

        import ctypes                # pylint: disable=import-outside-toplevel
        from ctypes import wintypes  # pylint: disable=import-outside-toplevel

        self.window = window
        self.on_button = on_button
        self.is_open = False
        self.state = False, False, None, False  # playing, with a next one, favorite (None: it can't be), failed
        self._handle = None
        self._icons = {}
        self._icons_look = None
        self._shown = None
        self.has_buttons = False
        self._ctypes, self._wintypes = ctypes, wintypes
        self._com = self._taskbar = None

        class ThumbButton(ctypes.Structure):
            _fields_ = [("mask", wintypes.DWORD), ("id", wintypes.UINT), ("bitmap", wintypes.UINT),
                        ("icon", wintypes.HANDLE), ("tip", wintypes.WCHAR * 260), ("flags", wintypes.DWORD)]

        class BitmapHeader(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                        ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
                        ("image_size", wintypes.DWORD), ("x_pixels", wintypes.LONG), ("y_pixels", wintypes.LONG),
                        ("used", wintypes.DWORD), ("important", wintypes.DWORD)]

        class IconInfo(ctypes.Structure):
            _fields_ = [("is_icon", wintypes.BOOL), ("x", wintypes.DWORD), ("y", wintypes.DWORD),
                        ("mask", wintypes.HANDLE), ("color", wintypes.HANDLE)]

        self._ThumbButton, self._BitmapHeader, self._IconInfo = (  # pylint: disable=invalid-name
            ThumbButton, BitmapHeader, IconInfo)

        # Copies of its own of the libraries: the types said here are only for here
        pointer, number, unsigned = ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t
        self._user32, self._gdi32, self._comctl32 = (
            ctypes.WinDLL(name) for name in ("user32", "gdi32", "comctl32"))
        result = ctypes.c_ssize_t
        self._procedure_type = ctypes.WINFUNCTYPE(
            result, pointer, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, unsigned, unsigned)
        self._comctl32.SetWindowSubclass.argtypes = (pointer, self._procedure_type, unsigned, unsigned)
        self._comctl32.RemoveWindowSubclass.argtypes = (pointer, self._procedure_type, unsigned)
        self._comctl32.DefSubclassProc.argtypes = (pointer, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        self._comctl32.DefSubclassProc.restype = result
        self._gdi32.CreateDIBSection.argtypes = (pointer, pointer, wintypes.UINT, pointer, pointer, wintypes.DWORD)
        self._gdi32.CreateBitmap.argtypes = (number, number, wintypes.UINT, wintypes.UINT, pointer)
        self._gdi32.CreateDIBSection.restype = self._gdi32.CreateBitmap.restype = pointer
        self._gdi32.DeleteObject.argtypes = (pointer,)
        self._user32.CreateIconIndirect.argtypes = (pointer,)
        self._user32.CreateIconIndirect.restype = pointer
        self._user32.DestroyIcon.argtypes = (pointer,)
        self._user32.GetDpiForWindow.argtypes = (pointer,)

        self._procedure = self._procedure_type(self._on_message)
        # Windows says so when it makes the button of the window: also after being next to the clock, or if the taskbar
        # starts again. The buttons have to be given to each one
        self._button_created = self._user32.RegisterWindowMessageW("TaskbarButtonCreated")
        self._realize_id = window.connect("realize", lambda *_args: self._install())
        self._install()

    def _install(self):

        surface = self.window.get_surface()

        if surface is None:
            return

        self._handle = surface.get_handle()
        self.has_buttons = False
        self._shown = None
        self._comctl32.SetWindowSubclass(self._handle, self._procedure, 1, 0)
        self._update()

    def _on_message(self, handle, message, wparam, lparam, _subclass_id, _data):

        try:
            if message == self._button_created:
                self.has_buttons = False
                self._shown = None
                self._update()

            elif message == WM_COMMAND and (wparam >> 16) & 0xFFFF == THBN_CLICKED and wparam & 0xFFFF in BUTTONS:
                self.on_button(wparam & 0xFFFF)
                return 0

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Player in the taskbar: %s", error)

        return self._comctl32.DefSubclassProc(handle, message, wparam, lparam)

    # What it shows #

    def show(self, is_playing, has_next, is_favorite, is_failed):

        self.state = is_playing, has_next, is_favorite, is_failed
        self.is_open = True
        self._update()

    def hide(self):

        self.is_open = False
        self._update()

    def update_colors(self):
        self._update()

    def _update(self):

        if not self._handle:
            return

        look = self._get_look()
        shown = self.is_open, self.state if self.is_open else None, look

        if shown == self._shown or (not self.is_open and not self.has_buttons):
            return

        try:
            self._update_buttons(look)
            self._shown = shown

        except OSError as error:
            # Hidden next to the clock, there is no button: they are given when Windows makes it
            log.add_debug("Player in the taskbar, buttons: %s", error)

    def get_buttons(self):
        """The icon, what it says, and whether it's disabled or hidden, of each one."""

        is_playing, has_next, is_favorite, is_failed = self.state
        is_hidden = THBF_HIDDEN if not self.is_open else 0

        return (
            (PREVIOUS, "sd-previous-filled-symbolic", _("Previous"), is_hidden),
            (TOGGLE, "sd-pause-filled-symbolic" if is_playing else "sd-play-filled-symbolic",
             _("Pause") if is_playing else _("Play"), is_hidden or (THBF_DISABLED if is_failed else 0)),
            (NEXT, "sd-next-filled-symbolic", _("Next"), is_hidden or (0 if has_next else THBF_DISABLED)),
            (HEART, "sd-heart-filled-symbolic" if is_favorite else "sd-heart-symbolic",
             _("Remove from favorites") if is_favorite else _("Add to favorites"),
             is_hidden or (THBF_DISABLED if is_favorite is None else 0))
        )

    def _update_buttons(self, look):

        from pynicotine import sdjumplist  # pylint: disable=import-outside-toplevel

        ctypes = self._ctypes

        if self._taskbar is None:
            com = sdjumplist.Com()
            taskbar = com.create(CLSID_TASKBAR_LIST, IID_TASKBAR_LIST)
            com.call(taskbar, HR_INIT)
            self._com, self._taskbar = com, taskbar

        old_icons = []

        if look != self._icons_look:
            old_icons = list(self._icons.values())
            self._icons = {}
            self._icons_look = look

        buttons = (self._ThumbButton * len(BUTTONS))(*(
            self._ThumbButton(0x2 | 0x4 | 0x8, button_id, 0,
                              self._get_icon(icon_name, look, bool(flags & THBF_DISABLED)), text[:259], flags)
            for button_id, icon_name, text, flags in self.get_buttons()))

        self._com.call(
            self._taskbar, UPDATE_BUTTONS if self.has_buttons else ADD_BUTTONS, self._handle, len(buttons), buttons,
            argtypes=(ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p))
        self.has_buttons = True

        for icon in old_icons:
            self._user32.DestroyIcon(icon)

    def _get_look(self):
        """Windows doesn't recolour the icons: white on the dark taskbar and black on the light one. Their size and the
        colour of the heart, too."""

        from pynicotine import sdjumplist             # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets import sdtheme  # pylint: disable=import-outside-toplevel

        is_light = sdjumplist.is_taskbar_light()
        accent = sdtheme.adjust_accent(sdtheme.resolve_accent(config.sections["ui"]["sd_accent"]), dark=not is_light)
        dpi = self._user32.GetDpiForWindow(self._handle) or 96
        size = self._user32.GetSystemMetricsForDpi(SM_CXSMICON, dpi) or 16
        return is_light, accent, size

    def _get_icon(self, icon_name, look, is_disabled):
        """Windows leaves the icon of a disabled button as it is: it's drawn fainter."""

        key = icon_name, is_disabled

        if key in self._icons:
            return self._icons[key]

        ctypes = self._ctypes
        is_light, accent, size = look
        color = accent if icon_name == "sd-heart-filled-symbolic" else "#000000" if is_light else "#ffffff"
        color = get_color(color)
        color.alpha = DISABLED_ALPHA if is_disabled else 1
        bitmap = self._create_bitmap(size, size, *draw_icon(self.window, icon_name, size, color))
        mask = self._gdi32.CreateBitmap(size, size, 1, 1, bytes((size + 15) // 16 * 2 * size))

        try:
            info = self._IconInfo(True, 0, 0, mask, bitmap)
            icon = self._user32.CreateIconIndirect(ctypes.byref(info))
        finally:
            self._gdi32.DeleteObject(bitmap)
            self._gdi32.DeleteObject(mask)

        if not icon:
            raise OSError("no icon")

        self._icons[key] = icon
        return icon

    def _create_bitmap(self, width, height, data, stride):

        ctypes = self._ctypes
        bits = ctypes.c_void_p()
        header = self._BitmapHeader(ctypes.sizeof(self._BitmapHeader), width, -height, 1, 32)
        bitmap = self._gdi32.CreateDIBSection(None, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)

        if not bitmap:
            raise OSError("no bitmap")

        for row in range(height):
            ctypes.memmove(bits.value + row * width * 4, data[row * stride:row * stride + width * 4], width * 4)

        return bitmap

    def destroy(self):

        self.hide()
        self.window.disconnect(self._realize_id)

        if self._handle:
            self._comctl32.RemoveWindowSubclass(self._handle, self._procedure, 1)
            self._handle = None

        for icon in self._icons.values():
            self._user32.DestroyIcon(icon)

        self._icons = {}

        if self._com is not None:
            self._com.release()
            self._com = self._taskbar = None


def create_taskbar_player(window, on_button):
    """None outside Windows, or if it doesn't let us."""

    if sys.platform != "win32":
        return None

    try:
        return TaskbarPlayer(window, on_button)

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("No player in the taskbar: %s", error)
        return None
