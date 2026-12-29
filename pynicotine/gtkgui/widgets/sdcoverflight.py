# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A cover that travels from one window to another (Windows' connected animation).

GTK can't draw outside its windows, so for a third of a second the cover is in a window of its own: only its pixels,
over the rest, and the clicks go through it. A thread moves it, so it goes on while GTK opens the other window."""

import sys
import threading
import time

from typing import NamedTuple

from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.logfacility import log

LONGEST_WAIT = 1  # second, for the cover of the other window to be painted under this one


class Place(NamedTuple):
    """Of a square cover in the screen, in its pixels, with the radius of its corners."""

    left: float
    top: float
    size: float
    top_radius: float = 0
    bottom_radius: float = 0


def ease(progress):
    """How much of the way is done: cubic-bezier(0.55, 0.55, 0, 1), WinUI's for what goes from one point to another."""

    if progress <= 0:
        return 0.0

    if progress >= 1:
        return 1.0

    lowest, highest = 0.0, 1.0

    for _ in range(20):
        middle = (lowest + highest) / 2

        if 1.65 * (1 - middle) ** 2 * middle + middle ** 3 < progress:
            lowest = middle
        else:
            highest = middle

    return 1.65 * (1 - lowest) ** 2 * lowest + 3 * (1 - lowest) * lowest ** 2 + lowest ** 3


def get_place(start, end, progress):
    """Where it is with this part of the time gone. In whole pixels."""

    part = ease(progress)
    place = Place(*(first + (last - first) * part for first, last in zip(start, end)))
    return place._replace(left=round(place.left), top=round(place.top), size=max(1, round(place.size)))


def round_corners(pixels, size, top_radius, bottom_radius):
    """pixels: a square of size, 4 bytes each with the opacity already in the colours. Only the corners are touched."""

    for radius, is_top in ((top_radius, True), (bottom_radius, False)):
        for row in range(min(int(radius + 0.999), size // 2)):
            for column in range(min(int(radius + 0.999), size // 2)):
                distance = ((radius - column - 0.5) ** 2 + (radius - row - 0.5) ** 2) ** 0.5

                if column + 0.5 > radius or row + 0.5 > radius or distance <= radius - 0.5:
                    continue

                opacity = max(0.0, radius + 0.5 - distance)
                line = row if is_top else size - 1 - row

                for position in (column, size - 1 - column):
                    offset = (line * size + position) * 4
                    pixels[offset:offset + 4] = bytes(int(value * opacity) for value in pixels[offset:offset + 4])


def get_scaled_pixels(picture, size):

    from gi.repository import GdkPixbuf  # pylint: disable=import-outside-toplevel

    scaled = picture.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
    data = scaled.read_pixel_bytes().get_data()
    line, stride = size * 4, scaled.get_rowstride()

    if stride == line:
        return bytearray(data[:line * size])

    # At its own size it isn't scaled: it's a copy, with what was cut at its sides
    return bytearray().join(data[start:start + line] for start in range(0, stride * size, stride))


def get_square_picture(texture):
    """Its middle, as the covers show it. The colours stay in the order of Windows, blue first."""

    from gi.repository import Gdk        # pylint: disable=import-outside-toplevel
    from gi.repository import GdkPixbuf  # pylint: disable=import-outside-toplevel

    downloader = Gdk.TextureDownloader.new(texture)
    downloader.set_format(Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED)
    data, stride = downloader.download_bytes()
    width, height = texture.get_width(), texture.get_height()
    size = min(width, height)
    picture = GdkPixbuf.Pixbuf.new_from_bytes(data, GdkPixbuf.Colorspace.RGB, True, 8, width, height, stride)
    return picture.new_subpixbuf((width - size) // 2, (height - size) // 2, size, size)


def can_fly():

    from pynicotine.gtkgui.sdlayout import animations_enabled  # pylint: disable=import-outside-toplevel
    return sys.platform == "win32" and animations_enabled()


class CoverFlight:
    """on_start is called when it's on the screen, and the cover it leaves from can go. on_land, when it has arrived:
    the one in its place can show, and then finish() takes this one away."""

    def __init__(self, texture, start, end, duration, on_start, on_land):

        self.picture = get_square_picture(texture)
        self.start = start
        self.end = end
        self.duration = duration / 1000
        self.on_start = on_start
        self.on_land = on_land
        self.num_frames = 0
        self.is_over = False
        self._can_go = threading.Event()
        self._is_cancelled = False
        self.thread = threading.Thread(target=self._run, name="CoverFlight", daemon=True)
        self.thread.start()

    def finish(self):
        """The cover is painted where this one has landed."""

        self.is_over = True
        self._can_go.set()

    def cancel(self):
        """Without landing: nothing else is called."""

        self._is_cancelled = True
        self.finish()

    def _call(self, callback):

        def call():
            if not self._is_cancelled:
                callback()

        call_from_thread(call)

    def _run(self):

        has_started = False

        try:
            with FlyingWindow(max(self.start.size, self.end.size)) as window:
                window.show(self.picture, get_place(self.start, self.end, 0))
                has_started = True
                self._call(self.on_start)
                start_time = time.perf_counter()
                progress = 0

                while progress < 1 and not self._is_cancelled:
                    window.wait_for_frame()
                    progress = min(1, (time.perf_counter() - start_time) / self.duration)
                    window.show(self.picture, get_place(self.start, self.end, progress))
                    self.num_frames += 1

                self._call(self.on_land)
                self._can_go.wait(LONGEST_WAIT)

        except Exception as error:  # pylint: disable=broad-except
            # The covers are left as if it had arrived
            log.add_debug("Cover that travels: %s", error)

            if not has_started:
                self._call(self.on_start)

            self._call(self.on_land)


class FlyingWindow:
    """Made, painted and closed in the same thread, as Windows wants."""

    def __init__(self, size):
        self.size = int(size) + 1
        self.handle = self.context = self.bitmap = self.old_bitmap = None

    def __enter__(self):

        import ctypes                # pylint: disable=import-outside-toplevel
        from ctypes import wintypes  # pylint: disable=import-outside-toplevel

        # Loaded apart from ctypes.windll: what is said here of their functions is only for here
        self.user32 = user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.gdi32 = gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        self.dwmapi = ctypes.WinDLL("dwmapi")
        self.ctypes, self.wintypes = ctypes, wintypes
        pointer, number = ctypes.c_void_p, ctypes.c_int

        for function, result, arguments in (
            (user32.CreateWindowExW, pointer, (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                               number, number, number, number, pointer, pointer, pointer, pointer)),
            (user32.UpdateLayeredWindow, wintypes.BOOL, (pointer, pointer, pointer, pointer, pointer, pointer,
                                                         wintypes.DWORD, pointer, wintypes.DWORD)),
            (user32.ShowWindow, wintypes.BOOL, (pointer, number)),
            (user32.DestroyWindow, wintypes.BOOL, (pointer,)),
            (gdi32.CreateCompatibleDC, pointer, (pointer,)),
            (gdi32.CreateDIBSection, pointer, (pointer, pointer, wintypes.UINT, pointer, pointer, wintypes.DWORD)),
            (gdi32.SelectObject, pointer, (pointer, pointer)),
            (gdi32.DeleteObject, wintypes.BOOL, (pointer,)),
            (gdi32.DeleteDC, wintypes.BOOL, (pointer,))
        ):
            function.restype = result
            function.argtypes = arguments

        # WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, WS_POPUP
        self.handle = user32.CreateWindowExW(
            0x00080000 | 0x20 | 0x8 | 0x08000000 | 0x80, "Static", "", 0x80000000, 0, 0, 1, 1, None, None, None, None)

        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

        return self

    def __exit__(self, *_args):

        self._remove_bitmap()

        if self.handle:
            self.user32.DestroyWindow(self.handle)

    def _remove_bitmap(self):

        if self.bitmap:
            self.gdi32.SelectObject(self.context, self.old_bitmap)
            self.gdi32.DeleteObject(self.bitmap)

        if self.context:
            self.gdi32.DeleteDC(self.context)

        self.bitmap = self.context = None

    def _create_bitmap(self, size):

        ctypes, wintypes = self.ctypes, self.wintypes

        # BITMAPINFOHEADER, 32 bits. The height is negative so the first line is the top one
        header = (wintypes.DWORD * 13)(40, size, -size & 0xffffffff, 1 | 32 << 16)
        address = ctypes.c_void_p()
        self.context = self.gdi32.CreateCompatibleDC(None)
        self.bitmap = self.gdi32.CreateDIBSection(self.context, header, 0, ctypes.byref(address), None, 0)

        if not self.bitmap:
            raise ctypes.WinError(ctypes.get_last_error())

        self.old_bitmap = self.gdi32.SelectObject(self.context, self.bitmap)
        return address

    def show(self, picture, place):

        ctypes, wintypes = self.ctypes, self.wintypes
        size = place.size
        pixels = get_scaled_pixels(picture, size)
        round_corners(pixels, size, place.top_radius, place.bottom_radius)

        self._remove_bitmap()
        address = self._create_bitmap(size)
        ctypes.memmove(address, (ctypes.c_char * len(pixels)).from_buffer(pixels), len(pixels))

        blend = (ctypes.c_ubyte * 4)(0, 0, 255, 1)  # AC_SRC_OVER, 0, opaque, AC_SRC_ALPHA
        has_changed = self.user32.UpdateLayeredWindow(
            self.handle, None, ctypes.byref(wintypes.POINT(place.left, place.top)),
            ctypes.byref(wintypes.SIZE(size, size)), self.context, ctypes.byref(wintypes.POINT(0, 0)), 0, blend, 2)

        if not has_changed:
            raise ctypes.WinError(ctypes.get_last_error())

        self.user32.ShowWindow(self.handle, 8)  # SW_SHOWNA: without taking the focus

    def wait_for_frame(self):
        """Until the screen shows another one. It comes back at once if there's no compositor to wait for."""

        start_time = time.perf_counter()
        self.dwmapi.DwmFlush()

        if time.perf_counter() - start_time < 0.002:
            time.sleep(0.006)


# Where a cover is #

def get_screen_place(widget, top_radius=0, bottom_radius=0):
    """Place of a widget of an open window, or None. The radii are in logical pixels."""

    from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

    native = widget.get_native()
    surface = native.get_surface() if native is not None else None

    if sys.platform != "win32" or surface is None or not widget.get_mapped() or not widget.get_width():
        return None

    has_bounds, bounds = widget.compute_bounds(native)

    if not has_bounds:
        return None

    from ctypes import byref, windll, wintypes  # pylint: disable=import-outside-toplevel

    corner = wintypes.POINT(0, 0)

    if not windll.user32.ClientToScreen(wintypes.HWND(surface.get_handle()), byref(corner)):
        return None

    scale = surface.get_scale_factor()
    margin_x, margin_y = native.get_surface_transform()
    radius_scale = scale * get_ui_scale()
    return Place(corner.x + (bounds.get_x() + margin_x) * scale, corner.y + (bounds.get_y() + margin_y) * scale,
                 bounds.get_width() * scale, top_radius * radius_scale, bottom_radius * radius_scale)


def is_same_screen(place, other_place):

    from ctypes import windll, wintypes  # pylint: disable=import-outside-toplevel

    monitors = []

    for left, top, size, *_radii in (place, other_place):
        windll.user32.MonitorFromPoint.restype = wintypes.HANDLE
        windll.user32.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
        monitors.append(windll.user32.MonitorFromPoint(
            wintypes.POINT(round(left + size / 2), round(top + size / 2)), 0))  # MONITOR_DEFAULTTONULL

    return bool(monitors[0]) and monitors[0] == monitors[1]


def is_in_sight(widget, place, leaving_widget):
    """Its window isn't minimized nor behind another one there, unless it's the one that is closing."""

    from ctypes import windll, wintypes  # pylint: disable=import-outside-toplevel

    user32 = windll.user32
    user32.WindowFromPoint.restype = user32.GetAncestor.restype = wintypes.HWND
    user32.WindowFromPoint.argtypes = (wintypes.POINT,)
    user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    middle = place.size / 2
    found = user32.WindowFromPoint(wintypes.POINT(round(place.left + middle), round(place.top + middle)))

    if not found:
        return False

    root = user32.GetAncestor(found, 2)  # GA_ROOT
    return root in [owner.get_native().get_surface().get_handle() for owner in (widget, leaving_widget)]
