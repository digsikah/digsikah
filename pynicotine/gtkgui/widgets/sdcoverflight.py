# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A cover that travels from one window to another (Windows' connected animation).

GTK can't draw outside its windows, so for a third of a second the cover is in a window of its own: only its pixels,
over the rest, and the clicks go through it. Windows moves it, so it's smooth while GTK opens the other window."""

import sys
import threading
import time

from typing import NamedTuple

from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.widgets.sdslide import EASE_EVEN
from pynicotine.logfacility import log

LONGEST_WAIT = 3    # seconds, for the cover of the other window to be painted under this one
FRAME_TIME = 0.02
START_TIME = 0.03   # still, over the cover it leaves from, that goes meanwhile
FADE_TIME = 0.08    # of the picture of the window, over the window itself
IDLE_TIME = 30      # seconds until the graphics card is left
FADE_PART = 0.6     # of the way: what isn't in the bar comes into sight while it's far from its place
FADE_IN, FADE_OUT = 1, 2  # what travels isn't in the other place, and comes into sight or goes on the way
NUM_PIECES = 48     # straight ones, that make the curve
EASE = EASE_EVEN    # as all that crosses a part of the screen: a faster one did a quarter of the way in a frame


class Place(NamedTuple):
    """Of a square cover in the screen, in its pixels, with the radius of its corners."""

    left: float
    top: float
    size: float
    top_radius: float = 0
    bottom_radius: float = 0


def get_picture(texture):
    """The colours stay in the order of Windows, blue first."""

    from gi.repository import Gdk        # pylint: disable=import-outside-toplevel
    from gi.repository import GdkPixbuf  # pylint: disable=import-outside-toplevel

    downloader = Gdk.TextureDownloader.new(texture)
    downloader.set_format(Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED)
    data, stride = downloader.download_bytes()
    return GdkPixbuf.Pixbuf.new_from_bytes(
        data, GdkPixbuf.Colorspace.RGB, True, 8, texture.get_width(), texture.get_height(), stride)


def get_square_picture(texture):
    """Its middle, as the covers show it."""

    picture = get_picture(texture)
    width, height = picture.get_width(), picture.get_height()
    size = min(width, height)
    return picture.new_subpixbuf((width - size) // 2, (height - size) // 2, size, size)


def can_fly():

    from pynicotine.gtkgui.sdlayout import animations_enabled  # pylint: disable=import-outside-toplevel
    return sys.platform == "win32" and animations_enabled()


class Panel(NamedTuple):
    """What the window has under the cover, that comes with it as one piece."""

    picture: object      # as wide as the cover when it lands
    overlap: float = 0   # how much of its top is under the cover
    radius: float = 0    # of its corners, at the bottom


class CoverFlight:
    """on_start is called when it's on the screen, and the cover it leaves from can go. on_land, when it has arrived:
    the one in its place can show, and then finish() takes this one away. fade: FADE_IN or FADE_OUT,
    if all of it does."""

    def __init__(self, texture, start, end, duration, on_start, on_land, panel=None, fade=None):

        self.picture = get_square_picture(texture)
        self.start = start
        self.end = end
        self.panel = panel
        self.fade = fade
        self.is_opening = end.size > start.size
        self.duration = duration / 1000
        self.on_start = on_start
        self.on_land = on_land
        self.error = None
        self._can_go = threading.Event()
        self._is_cancelled = False
        self.thread = threading.Thread(target=self._run, name="CoverFlight", daemon=True)
        self.thread.start()

    def finish(self):
        """The cover is painted where this one has landed."""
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
            with _compositor.lock:
                _compositor.open()

                with FlyingWindow(self.start, self.end, panel=self.panel) as window:
                    _compositor.fly(window, self.picture, self.start, self.end, self.duration, self.panel, self.fade)
                    has_started = True
                    self._call(self.on_start)

                    # Nothing to do on the way: Windows moves it, whatever is going on here
                    if not self._can_go.wait(START_TIME + self.duration + FRAME_TIME):
                        self._call(self.on_land)
                        self._can_go.wait(LONGEST_WAIT)

                        if self.panel is not None and self.is_opening and not self._is_cancelled:
                            # The same is under it, but for the exact colour of the background
                            _compositor.fade_out(window)
                            time.sleep(FADE_TIME + FRAME_TIME)

        except Exception as error:  # pylint: disable=broad-except
            # The covers are left as if it had arrived
            self.error = error
            log.add_debug("Cover that travels: %s", error)

            if not has_started:
                self._call(self.on_start)

            self._call(self.on_land)

        finally:
            _compositor.close_later()


class FlyingWindow:
    """As large as the whole way, with nothing painted: the cover is put on it by the compositor. The clicks go through
    it. Made and closed in the same thread, as Windows wants."""

    def __init__(self, *places, panel=None):

        # How high it is, for each pixel of the width of the cover
        ratio = 1 if panel is None else 1 + (panel.picture.get_height() - panel.overlap) / panel.picture.get_width()
        self.left = int(min(place.left for place in places)) - 1
        self.top = int(min(place.top for place in places)) - 1
        self.width = int(max(place.left + place.size for place in places)) + 2 - self.left
        self.height = int(max(place.top + place.size * ratio for place in places)) + 2 - self.top
        self.handle = self.user32 = None
        self.made = []
        self.root = None

    def __enter__(self):

        import ctypes                # pylint: disable=import-outside-toplevel
        from ctypes import wintypes  # pylint: disable=import-outside-toplevel

        # Loaded apart from ctypes.windll: what is said here of its functions is only for here
        self.user32 = user32 = ctypes.WinDLL("user32", use_last_error=True)
        pointer, number = ctypes.c_void_p, ctypes.c_int
        user32.CreateWindowExW.restype = pointer
        user32.CreateWindowExW.argtypes = (
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, number, number, number, number,
            pointer, pointer, pointer, pointer)
        user32.ShowWindow.argtypes = (pointer, number)
        user32.DestroyWindow.argtypes = (pointer,)

        # WS_EX_NOREDIRECTIONBITMAP | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE
        # | WS_EX_TOOLWINDOW, WS_POPUP
        self.handle = user32.CreateWindowExW(
            0x00200000 | 0x00080000 | 0x20 | 0x8 | 0x08000000 | 0x80, "Static", "", 0x80000000,
            self.left, self.top, self.width, self.height, None, None, None, None)

        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

        # Windows shows no layered window until it's told how opaque it is: whole (LWA_ALPHA)
        user32.SetLayeredWindowAttributes.argtypes = (pointer, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD)
        user32.SetLayeredWindowAttributes(self.handle, 0, 255, 2)
        return self

    def show(self):
        self.user32.ShowWindow(self.handle, 8)  # SW_SHOWNA: without taking the focus

    def __exit__(self, *_args):

        for unknown in reversed(self.made):
            _release(unknown)

        if self.handle:
            self.user32.DestroyWindow(self.handle)


def get_curve(value_at, duration):
    """An animation of Windows, in pieces: when each one starts, its value there, and how much it changes a second.
    The last one only has when it ends and with what value. At first it waits in its place."""

    times = [START_TIME + duration * number / NUM_PIECES for number in range(NUM_PIECES + 1)]
    values = [value_at(number / NUM_PIECES) for number in range(NUM_PIECES + 1)]
    pieces = [(times[number], values[number], (values[number + 1] - values[number]) / (duration / NUM_PIECES))
              for number in range(NUM_PIECES)]
    return [(0, values[0], 0), *pieces], (times[-1], values[-1])


def get_opacity(progress, fade):
    """Whole when it's near the place it has in the window. The same in both directions, for each point of the way."""

    way = EASE(progress)
    return min(1, (way if fade == FADE_IN else 1 - way) / FADE_PART)


def get_smaller_pictures(picture, smallest_width):
    """Each one half as large as the one before. Made ten times smaller at once, only some of its pixels were seen, and
    the letters and the cover sparkled on the way."""

    from gi.repository import GdkPixbuf  # pylint: disable=import-outside-toplevel

    pictures = []

    while picture.get_width() / 2 >= max(smallest_width, 4) and picture.get_height() >= 8:
        picture = picture.scale_simple(
            round(picture.get_width() / 2), round(picture.get_height() / 2), GdkPixbuf.InterpType.BILINEAR)
        pictures.append(picture)

    return pictures


def get_level_opacity(size, level_width):
    """Of a smaller picture, over the larger ones, when it's seen with this width: whole while it has pixels enough."""
    return max(0, min(1, (level_width - size) / (level_width * 0.3)))


class Compositor:
    """DirectComposition, which WinUI uses too: it's told the whole way at once, and the compositor of Windows moves
    the cover at the pace of the screen. If Digsikah is busy meanwhile, as it is when a window opens, it isn't seen."""

    def __init__(self):

        self.lock = threading.RLock()
        self.device = self.context = self.composition = None
        self._closing = None

    def prepare(self):
        """Opening the graphics card takes a while the first time: from when the pointer is over the button."""

        def run():
            try:
                with self.lock:
                    self.open()

            except Exception as error:  # pylint: disable=broad-except
                log.add_debug("Cover that travels: %s", error)

            finally:
                self.close_later()

        if can_fly() and self.composition is None:
            threading.Thread(target=run, name="CoverFlightPrepare", daemon=True).start()

    def open(self):

        if self.composition is not None:
            return

        import ctypes  # pylint: disable=import-outside-toplevel

        create_device = ctypes.WinDLL("d3d11").D3D11CreateDevice
        pointer = ctypes.c_void_p
        create_device.argtypes = (pointer, ctypes.c_uint, pointer, ctypes.c_uint, pointer, ctypes.c_uint, ctypes.c_uint,
                                  pointer, pointer, pointer)
        create_device.restype = ctypes.HRESULT
        device, context = pointer(), pointer()

        for driver_type in (1, 5):  # D3D_DRIVER_TYPE_HARDWARE, or D3D_DRIVER_TYPE_WARP: without a graphics card
            try:
                create_device(None, driver_type, None, 0x20, None, 0, 7,  # D3D11_CREATE_DEVICE_BGRA_SUPPORT
                              ctypes.byref(device), None, ctypes.byref(context))
                break

            except OSError:
                if driver_type == 5:
                    raise

        self.device, self.context = device, context
        dxgi_device = pointer()

        try:
            _call(device, 0, _get_id("54ec77fa-1377-44e6-8c32-88fd5f44c84c"), ctypes.byref(dxgi_device))
            create_composition = ctypes.WinDLL("dcomp").DCompositionCreateDevice
            create_composition.argtypes = (pointer, pointer, pointer)
            create_composition.restype = ctypes.HRESULT
            composition = pointer()
            create_composition(dxgi_device, _get_id("c37ea93a-e7aa-450d-b16f-9746cb0407f3"), ctypes.byref(composition))
            self.composition = composition

        finally:
            _release(dxgi_device)

            if self.composition is None:
                self.close()

    def close(self):

        with self.lock:
            for unknown in (self.composition, self.context, self.device):
                _release(unknown)

            self.composition = self.context = self.device = None

    def close_later(self):
        """What it takes from the graphics card isn't kept for the rest of the day."""

        if self._closing is not None:
            self._closing.cancel()

        self._closing = threading.Timer(IDLE_TIME, self.close)
        self._closing.daemon = True
        self._closing.start()

    def _create(self, window, owner, index, *args):
        """What is made belongs to the window: released before it closes, the cover would go."""

        import ctypes  # pylint: disable=import-outside-toplevel

        unknown = ctypes.c_void_p()
        _call(owner, index, *args, ctypes.byref(unknown))
        window.made.append(unknown)
        return unknown

    def _animate(self, window, owner, index, pieces, end):
        """The method of owner with this index takes an animation, as get_curve gives it."""

        from ctypes import c_double, c_float  # pylint: disable=import-outside-toplevel

        animation = self._create(window, self.composition, 25)  # CreateAnimation

        for piece_time, value, speed in pieces:
            _call(animation, 5, c_double(piece_time), c_float(value), c_float(speed), c_float(0),
                  c_float(0))  # AddCubic

        _call(animation, 8, c_double(end[0]), c_float(end[1]))  # End
        _call(owner, index, animation)

    def _create_piece(self, window, picture, duration, ways, corner_ways):
        """A picture that moves. ways: its left, its top and how many times as large as it is, for each part of the way.
        corner_ways: the same for the radii of its corners, those at the top and those at the bottom, in its pixels."""

        from ctypes import c_float, c_uint  # pylint: disable=import-outside-toplevel

        width, height = picture.get_width(), picture.get_height()
        get_left, get_top, get_scale = ways

        def animate(owner, index, value_at):
            self._animate(window, owner, index, *get_curve(value_at, duration))

        visual = self._create(window, self.composition, 7)                                # CreateVisual
        last = None

        for level in (picture, *get_smaller_pictures(picture, width * min(get_scale(0), get_scale(1)))):
            level_width, level_height = level.get_width(), level.get_height()
            child = self._create(window, self.composition, 7)
            surface = self._create(
                window, self.composition, 8, c_uint(level_width), c_uint(level_height), c_uint(87), c_uint(1))
            self._paint(surface, level)
            _call(child, 15, surface)                                                     # SetContent

            if last is not None:
                transform = self._create(window, self.composition, 13)                    # CreateScaleTransform
                _call(transform, 4, c_float(width / level_width))                         # SetScaleX
                _call(transform, 6, c_float(height / level_height))                       # SetScaleY
                _call(child, 7, transform)                                                # SetTransform
                self._animate(window, self._create_effect(window, child), 3, *get_curve(
                    lambda progress, level_width=level_width: get_level_opacity(
                        width * get_scale(progress), level_width), duration))

            _call(visual, 16, child, c_uint(1), last)                                     # AddVisual, over the last
            last = child

        animate(visual, 3, lambda progress: get_left(progress) - window.left)             # SetOffsetX
        animate(visual, 5, lambda progress: get_top(progress) - window.top)               # SetOffsetY

        transform = self._create(window, self.composition, 13)                            # CreateScaleTransform
        animate(transform, 3, get_scale)                                                  # SetScaleX
        animate(transform, 5, get_scale)                                                  # SetScaleY
        _call(visual, 7, transform)                                                       # SetTransform
        _call(visual, 11, c_uint(1))                                  # SetBitmapInterpolationMode, linear
        _call(visual, 12, c_uint(0))                                  # SetBorderMode, soft

        clip = self._create(window, self.composition, 24)                                 # CreateRectangleClip

        for index, side in ((4, 0), (6, 0), (8, width), (10, height)):
            _call(clip, index, c_float(side))

        for first_index, get_radius in zip((11, 19), corner_ways):
            for index in range(first_index, first_index + 8, 2):  # two radii for each corner
                animate(clip, index, get_radius)

        _call(visual, 13, clip)                                                           # SetClip
        return visual

    def _create_effect(self, window, visual):

        effect = self._create(window, self.composition, 23)                               # CreateEffectGroup
        _call(visual, 10, effect)                                                         # SetEffect
        return effect

    def fly(self, window, picture, start, end, duration, panel=None, fade=None):

        from ctypes import c_uint, c_void_p  # pylint: disable=import-outside-toplevel

        def get_way(name):
            first, last = getattr(start, name), getattr(end, name)
            return lambda progress: first + (last - first) * EASE(progress)

        get_left, get_top, get_size = get_way("left"), get_way("top"), get_way("size")
        get_top_radius, get_bottom_radius = get_way("top_radius"), get_way("bottom_radius")
        size = picture.get_width()

        try:
            # CreateTargetForHwnd
            target = self._create(window, self.composition, 6, c_void_p(window.handle), c_uint(1))
            window.root = self._create(window, self.composition, 7)
            cover = self._create_piece(
                window, picture, duration, (get_left, get_top, lambda progress: get_size(progress) / size),
                (lambda progress: get_top_radius(progress) * size / get_size(progress),
                 lambda progress: get_bottom_radius(progress) * size / get_size(progress)))
            _call(window.root, 16, cover, c_uint(1), None)                                # AddVisual, over the others

            if panel is not None:
                width = panel.picture.get_width()
                under = self._create_piece(
                    window, panel.picture, duration,
                    (get_left, lambda progress: get_top(progress) + get_size(progress) * (1 - panel.overlap / width),
                     lambda progress: get_size(progress) / width),
                    (lambda _progress: 0, lambda _progress: panel.radius))
                _call(window.root, 16, under, c_uint(0), cover)

                if fade is None:
                    self._animate(window, self._create_effect(window, under), 3,          # SetOpacity
                                  *get_curve(lambda progress: get_opacity(
                                      progress, FADE_IN if end.size > start.size else FADE_OUT), duration))

            if fade is not None:
                self._animate(window, self._create_effect(window, window.root), 3,
                              *get_curve(lambda progress: get_opacity(progress, fade), duration))

            _call(target, 3, window.root)                                                 # SetRoot
            window.show()
            _call(self.composition, 3)                                                    # Commit
            _call(self.composition, 4)                                                    # WaitForCommitCompletion

        except OSError:
            # The graphics card may have been taken away, or its driver changed
            self.close()
            raise

    def fade_out(self, window):

        self._animate(window, self._create_effect(window, window.root), 3, [(0, 1, -1 / FADE_TIME)], (FADE_TIME, 0))
        _call(self.composition, 3)

    def _paint(self, surface, picture):

        import ctypes                # pylint: disable=import-outside-toplevel
        from ctypes import wintypes  # pylint: disable=import-outside-toplevel

        data = picture.read_pixel_bytes().get_data()
        corner = wintypes.POINT()
        texture = ctypes.c_void_p()
        _call(surface, 3, None, _get_id("6f15aaf2-d208-4e89-9ab4-489535d34f9c"), ctypes.byref(texture),
              ctypes.byref(corner))  # BeginDraw

        try:
            right, bottom = corner.x + picture.get_width(), corner.y + picture.get_height()
            box = (ctypes.c_uint * 6)(corner.x, corner.y, 0, right, bottom, 1)
            _call(self.context, 48, texture, ctypes.c_uint(0), box, data, ctypes.c_uint(picture.get_rowstride()),
                  ctypes.c_uint(0), has_result=False)  # UpdateSubresource
        finally:
            _release(texture)
            _call(surface, 4)  # EndDraw


_compositor = Compositor()
prepare = _compositor.prepare


# COM #

def _get_id(text):

    import ctypes  # pylint: disable=import-outside-toplevel
    import uuid    # pylint: disable=import-outside-toplevel

    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


def _call(unknown, index, *args, has_result=True):
    """The method in this place of the table of an object of Windows. Pointers go as they are; numbers, as ctypes."""

    import ctypes  # pylint: disable=import-outside-toplevel

    types = [type(arg) if isinstance(arg, (ctypes.c_float, ctypes.c_double, ctypes.c_uint)) else ctypes.c_void_p
             for arg in args]
    table = ctypes.cast(unknown, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    method = ctypes.WINFUNCTYPE(ctypes.HRESULT if has_result else None, ctypes.c_void_p, *types)(table[index])
    return method(unknown, *(ctypes.cast(arg, ctypes.c_void_p) if isinstance(arg, ctypes.Array) else arg
                             for arg in args))


def _release(unknown):

    if unknown:
        import ctypes  # pylint: disable=import-outside-toplevel

        table = ctypes.cast(unknown, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(unknown)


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
