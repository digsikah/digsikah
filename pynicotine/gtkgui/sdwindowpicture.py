# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The window in small that Windows shows with the pointer over Digsikah in the taskbar.

By itself, Windows makes it smaller by skipping pixels, and the text is left as loose dots. Here each pixel is the
average of all those that it stands for, so that words can still be made out. The average leaves thin letters pale, and
they get their contrast back.

Windows keeps the last one and doesn't say when it's looked at, so Explorer tells when it shows the window that has it,
or that of Alt+Tab: only then is it drawn again, and every second while it's in sight. The rest of the time it costs
nothing."""

import sys

from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import is_dark_mode
from pynicotine.logfacility import log

WM_DWMSENDICONICTHUMBNAIL, WM_DWMSENDICONICLIVEPREVIEWBITMAP = 0x0323, 0x0326
WM_WINDOWPOSCHANGED = 0x0047
PICTURE_MESSAGES = {WM_DWMSENDICONICTHUMBNAIL, WM_DWMSENDICONICLIVEPREVIEWBITMAP}
DWMWA_FORCE_ICONIC_REPRESENTATION, DWMWA_HAS_ICONIC_BITMAP = 7, 10
SUBCLASS_ID = 1
EVENT_OBJECT_SHOW = 0x8002
# Where Explorer shows it: the taskbar and Alt+Tab, in Windows 11 and in Windows 10
TASKBAR_CLASSES = {"Xaml_WindowedPopupClass"}
VIEWER_CLASSES = TASKBAR_CLASSES | {"XamlExplorerHostIslandWindow", "TaskListThumbnailWnd", "MultitaskingViewFrame"}
REFRESH_TIME = 1000  # milliseconds
MAX_REFRESHES = 30   # In a row, in case Explorer leaves its window there without showing it
TASKBAR_HEIGHT = 108 / 141  # What the taskbar has for it, of what Windows asks for
BACKGROUNDS = {True: "#202020", False: "#e1e6eb"}  # Under it: with Mica, the window is see-through


def get_content(window):
    """What the window has painted. None if there's nothing: a minimized one can be waiting to be laid out."""

    snapshot = Gtk.Snapshot()
    Gtk.WidgetPaintable(widget=window).snapshot(snapshot, window.get_width(), window.get_height())
    return snapshot.to_node()


def draw_window(window, scale=1, content=None):
    """The whole window, with the processor. The content is what it had before, if it's minimized."""

    width, height = window.get_width(), window.get_height()
    bounds = Graphene.Rect().init(0, 0, round(width * scale), round(height * scale))
    content = content or get_content(window)
    background = Gdk.RGBA()
    background.parse(BACKGROUNDS[is_dark_mode()])

    snapshot = Gtk.Snapshot()
    snapshot.append_color(background, bounds)
    snapshot.scale(scale, scale)

    if content is not None:
        snapshot.append_node(content)

    renderer = Gsk.CairoRenderer()
    renderer.realize_for_display(window.get_display())

    try:
        texture = renderer.render_texture(snapshot.to_node(), bounds)
    finally:
        renderer.unrealize()

    downloader = Gdk.TextureDownloader.new(texture)
    downloader.set_format(Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED)  # The order of Windows. The pixbuf doesn't mind
    data, stride = downloader.download_bytes()
    return GdkPixbuf.Pixbuf.new_from_bytes(
        data, GdkPixbuf.Colorspace.RGB, True, 8, texture.get_width(), texture.get_height(), stride)


def make_smaller(picture, max_width, max_height):
    """As large as it fits there, with its shape."""

    ratio = min(max_width / picture.get_width(), max_height / picture.get_height(), 1)
    width, height = max(1, int(picture.get_width() * ratio)), max(1, int(picture.get_height() * ratio))
    return picture.scale_simple(width, height, GdkPixbuf.InterpType.BILINEAR)


def sharpen(picture):
    """Each pixel, further from the four around it. Only for small and opaque pictures."""

    width, height, stride = picture.get_width(), picture.get_height(), picture.get_rowstride()
    data = picture.read_pixel_bytes().get_data()
    data = b"".join(data[row * stride:row * stride + width * 4] for row in range(height))
    row = width * 4
    left, right = data[:4] + data[:-4], data[4:] + data[-4:]
    above, below = data[:row] + data[:-row], data[row:] + data[-row:]
    # What each sum becomes, from -4 * 255 to 8 * 255. The negative ones are read from the end
    values = bytes(min(255, total // 4) for total in range(8 * 255 + 1)) + bytes(4 * 255)
    data = bytes([values[8 * own - a - b - c - d]
                  for own, a, b, c, d in zip(data, left, right, above, below, strict=True)])
    return GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, True, 8, width, height, row)


class WindowPicture:
    """Anything that fails leaves it to Windows."""

    def __init__(self, window):

        import ctypes                # pylint: disable=import-outside-toplevel
        from ctypes import wintypes  # pylint: disable=import-outside-toplevel

        self.window = window
        self._ctypes, self._wintypes = ctypes, wintypes
        self._handle = None
        self._timer_id = None
        self._viewer = self._viewer_name = self._event_hook = None
        self._refreshes = 0
        self._content = None  # While it's minimized, when GTK doesn't paint it

        # Copies of its own of the libraries: the types said here are only for here
        pointer, unsigned, result, number = ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ssize_t, ctypes.c_int
        self._user32, self._gdi32, self._dwmapi, self._comctl32 = (
            ctypes.WinDLL(name) for name in ("user32", "gdi32", "dwmapi", "comctl32"))
        procedure_type = ctypes.WINFUNCTYPE(
            result, pointer, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, unsigned, unsigned)
        self._comctl32.SetWindowSubclass.argtypes = (pointer, procedure_type, unsigned, unsigned)
        self._comctl32.DefSubclassProc.argtypes = (pointer, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        self._comctl32.DefSubclassProc.restype = result
        self._gdi32.CreateDIBSection.argtypes = (pointer, pointer, wintypes.UINT, pointer, pointer, wintypes.DWORD)
        self._gdi32.CreateDIBSection.restype = pointer
        self._gdi32.DeleteObject.argtypes = (pointer,)
        self._dwmapi.DwmSetWindowAttribute.argtypes = (pointer, wintypes.DWORD, pointer, wintypes.DWORD)
        self._dwmapi.DwmInvalidateIconicBitmaps.argtypes = (pointer,)

        for name, argtypes in (("DwmSetIconicThumbnail", (pointer, pointer, wintypes.DWORD)),
                               ("DwmSetIconicLivePreviewBitmap", (pointer, pointer, pointer, wintypes.DWORD))):
            function = getattr(self._dwmapi, name)
            function.argtypes = argtypes
            function.restype = ctypes.HRESULT  # It raises an error if Windows doesn't take it

        event_type = ctypes.WINFUNCTYPE(
            None, pointer, wintypes.DWORD, pointer, wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
        self._user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
        self._user32.FindWindowW.restype = pointer
        self._user32.GetWindowThreadProcessId.argtypes = (pointer, pointer)
        self._user32.GetClassNameW.argtypes = (pointer, wintypes.LPWSTR, number)
        self._user32.IsWindowVisible.argtypes = (pointer,)
        self._user32.IsIconic.argtypes = (pointer,)
        self._user32.SetWinEventHook.argtypes = (
            wintypes.DWORD, wintypes.DWORD, pointer, event_type, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD)
        self._user32.SetWinEventHook.restype = pointer
        self._user32.UnhookWinEvent.argtypes = (pointer,)

        self._procedure = procedure_type(self._on_message)
        self._event_procedure = event_type(self._on_explorer_show)
        # Also when Explorer starts again
        self._button_created = self._user32.RegisterWindowMessageW("TaskbarButtonCreated")

        # A window that is hidden and shown again can have a new handle
        window.connect("map", lambda *_args: self._install())
        window.connect("unrealize", lambda *_args: self._stop_listening())

        if window.get_mapped():
            self._install()

    def _install(self):

        self._handle = self.window.get_surface().get_handle()
        self._comctl32.SetWindowSubclass(self._handle, self._procedure, SUBCLASS_ID, 0)
        self._set_ours(True)
        self._listen_to_explorer()

    def _listen_to_explorer(self):

        self._stop_listening()
        process_id = self._wintypes.DWORD()
        taskbar = self._user32.FindWindowW("Shell_TrayWnd", None)

        if taskbar:
            self._user32.GetWindowThreadProcessId(taskbar, self._ctypes.byref(process_id))
            self._event_hook = self._user32.SetWinEventHook(
                EVENT_OBJECT_SHOW, EVENT_OBJECT_SHOW, None, self._event_procedure, process_id.value, 0, 0)

    def _stop_listening(self):

        if self._event_hook:
            self._user32.UnhookWinEvent(self._event_hook)
            self._event_hook = None

        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None

    def _on_explorer_show(self, _hook, _event, handle, object_id, _child_id, _thread_id, _time):

        try:
            if object_id or not handle:  # Something inside a window
                return

            name = self._ctypes.create_unicode_buffer(64)
            self._user32.GetClassNameW(handle, name, 64)

            if name.value not in VIEWER_CLASSES:
                return

            self._viewer, self._viewer_name = handle, name.value
            self._refreshes = 0

            if self._timer_id is None:
                self._timer_id = GLib.timeout_add(REFRESH_TIME, self._on_refresh)
                self._dwmapi.DwmInvalidateIconicBitmaps(self._handle)

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Window in the taskbar: %s", error)

    def _on_refresh(self):

        self._refreshes += 1

        if self._refreshes > MAX_REFRESHES or not self._user32.IsWindowVisible(self._viewer):
            self._timer_id = None
            return GLib.SOURCE_REMOVE

        self._dwmapi.DwmInvalidateIconicBitmaps(self._handle)
        return GLib.SOURCE_CONTINUE

    def _set_ours(self, is_ours):

        value = self._wintypes.BOOL(is_ours)

        for attribute in (DWMWA_FORCE_ICONIC_REPRESENTATION, DWMWA_HAS_ICONIC_BITMAP):
            self._dwmapi.DwmSetWindowAttribute(self._handle, attribute, self._ctypes.byref(value), 4)

        self._dwmapi.DwmInvalidateIconicBitmaps(self._handle)

    def _on_message(self, handle, message, wparam, lparam, _subclass_id, _data):

        try:
            if message == self._button_created:
                self._listen_to_explorer()

            elif message == WM_WINDOWPOSCHANGED:
                # Here GTK doesn't know it yet
                if not self._user32.IsIconic(handle):
                    self._content = None

                elif self._content is None:
                    self._content = get_content(self.window)

            elif message in PICTURE_MESSAGES and not self.window.get_width():
                # Not painted yet: Windows is told when it is
                return 0

            elif message == WM_DWMSENDICONICTHUMBNAIL:
                self.send_small((lparam >> 16) & 0xFFFF, lparam & 0xFFFF)
                return 0

            elif message == WM_DWMSENDICONICLIVEPREVIEWBITMAP:
                self.send_large()
                return 0

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Window in the taskbar: %s", error)
            self._set_ours(False)

        return self._comctl32.DefSubclassProc(handle, message, wparam, lparam)

    def send_small(self, max_width, max_height):

        if self._viewer_name in TASKBAR_CLASSES:
            # A taller one would be made smaller again, and blurred
            max_height = round(max_height * TASKBAR_HEIGHT)

        picture = draw_window(self.window, content=self._content)
        bitmap = self._create_bitmap(sharpen(make_smaller(picture, max_width, max_height)))

        try:
            self._dwmapi.DwmSetIconicThumbnail(self._handle, bitmap, 0)
        finally:
            self._gdi32.DeleteObject(bitmap)

    def send_large(self):
        """With the pointer over the small one, the window in its place."""

        scale = self.window.get_surface().get_scale()
        left, top = self.window.get_surface_transform()  # The shadow of GTK is around it
        place = self._wintypes.POINT(round(left * scale), round(top * scale))
        bitmap = self._create_bitmap(draw_window(self.window, scale, self._content))

        try:
            self._dwmapi.DwmSetIconicLivePreviewBitmap(self._handle, bitmap, self._ctypes.byref(place), 0)
        finally:
            self._gdi32.DeleteObject(bitmap)

    def _create_bitmap(self, picture):

        ctypes = self._ctypes
        width, height, stride = picture.get_width(), picture.get_height(), picture.get_rowstride()
        data = picture.read_pixel_bytes().get_data()
        bits = ctypes.c_void_p()
        # BITMAPINFOHEADER, from the top to the bottom
        header = (self._wintypes.DWORD * 10)(40, width, -height & 0xFFFFFFFF, 1 | 32 << 16)
        bitmap = self._gdi32.CreateDIBSection(None, header, 0, ctypes.byref(bits), None, 0)

        if not bitmap:
            raise OSError("no bitmap")

        for row in range(height):
            ctypes.memmove(bits.value + row * width * 4, data[row * stride:row * stride + width * 4], width * 4)

        return bitmap


def create_window_picture(window):
    """None outside Windows, or if it doesn't let us."""

    if sys.platform != "win32":
        return None

    try:
        return WindowPicture(window)

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("No picture of the window in the taskbar: %s", error)
        return None
