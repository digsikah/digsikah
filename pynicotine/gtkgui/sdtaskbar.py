# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What Windows shows with the pointer over Digsikah in the taskbar, while there is a song in the player: its cover,
with its name over it, and buttons. Without a song, it's the window in small, as Windows does by itself.

The picture and the icons are ours; their size, the title above and the shape of the buttons are Windows'."""

import sys

from gi.repository import Gdk
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.logfacility import log

# Everything in the picture is measured for this width, which is how large Windows shows it
PICTURE_WIDTH = 156
TEXT_MARGIN = 8
TEXT_BOTTOM = 6
TEXT_SIZE = 12
LINE_HEIGHT = 16
NOTE_SIZE = 40
NOTE_SHIFT = 1.4  # Its drawing is at the left of its square
NO_COVER_COLOR = "#454b53"  # Apart from the grey that Windows has around it
DISABLED_ALPHA = 0.36
COVER_CENTER = 0.25  # of what doesn't fit, how much is cut at the top: faces and titles tend to be there

PREVIOUS, TOGGLE, NEXT, HEART = BUTTONS = range(0x5D01, 0x5D05)

WM_COMMAND = 0x0111
WM_DWMSENDICONICTHUMBNAIL = 0x0323
THBN_CLICKED = 0x1800
DWMWA_FORCE_ICONIC_REPRESENTATION, DWMWA_HAS_ICONIC_BITMAP, DWMWA_DISALLOW_PEEK = 7, 10, 11
THBF_DISABLED, THBF_HIDDEN = 0x1, 0x8
SM_CXSMICON = 49
CLSID_TASKBAR_LIST = "56fdf344-fd6d-11d0-958a-006097c9a090"
IID_TASKBAR_LIST = "ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf"  # ITaskbarList3
HR_INIT, ADD_BUTTONS, UPDATE_BUTTONS = 3, 15, 16


def get_color(text):

    color = Gdk.RGBA()
    color.parse(text)
    return color


# Pictures #

def _render(snapshot, width, height, memory_format):
    """With the processor, so that it doesn't matter whether the window is minimized. Returns bytes and stride."""

    node = snapshot.to_node()
    renderer = Gsk.CairoRenderer()
    renderer.realize_for_display(Gdk.Display.get_default())

    try:
        texture = renderer.render_texture(node, Graphene.Rect().init(0, 0, width, height))
    finally:
        renderer.unrealize()

    downloader = Gdk.TextureDownloader.new(texture)
    downloader.set_format(memory_format)
    data, stride = downloader.download_bytes()
    return data.get_data(), stride


def _append_text(snapshot, widget, text, weight, color, y_pos, width):

    layout = widget.create_pango_layout(text)
    description = layout.get_context().get_font_description().copy()
    description.set_absolute_size(TEXT_SIZE * Pango.SCALE)
    description.set_weight(weight)
    layout.set_font_description(description)
    layout.set_width(int(width * Pango.SCALE))
    layout.set_ellipsize(Pango.EllipsizeMode.END)
    layout.set_single_paragraph_mode(True)

    snapshot.save()
    snapshot.translate(Graphene.Point().init(TEXT_MARGIN, y_pos + (LINE_HEIGHT - layout.get_pixel_size()[1]) / 2))
    snapshot.append_layout(layout, get_color(color))
    snapshot.restore()


def _append_icon(snapshot, widget, icon_name, size, color):

    icon = Gtk.IconTheme.get_for_display(widget.get_display()).lookup_icon(
        icon_name, None, size, 1, Gtk.TextDirection.NONE, Gtk.IconLookupFlags.FORCE_SYMBOLIC)
    icon.snapshot_symbolic(snapshot, size, size, [color] * 4)


def draw_picture(widget, width, height, title, artist, texture):
    """The cover from side to side, and over it, where it gets darker, the title and the artist."""

    scale = width / PICTURE_WIDTH
    full_height = height / scale
    bounds = Graphene.Rect().init(0, 0, PICTURE_WIDTH, full_height)
    snapshot = Gtk.Snapshot()
    snapshot.scale(scale, scale)
    snapshot.append_color(get_color(NO_COVER_COLOR), bounds)

    lines = [line for line in ((title, Pango.Weight.SEMIBOLD, "#ffffff"),
                               (artist, Pango.Weight.NORMAL, "rgba(255,255,255,0.82)")) if line[0]]

    if texture is not None:
        cover_scale = max(PICTURE_WIDTH / texture.get_width(), full_height / texture.get_height())
        cover_width, cover_height = texture.get_width() * cover_scale, texture.get_height() * cover_scale
        snapshot.push_clip(bounds)
        snapshot.append_scaled_texture(texture, Gsk.ScalingFilter.TRILINEAR, Graphene.Rect().init(
            (PICTURE_WIDTH - cover_width) / 2, (full_height - cover_height) * COVER_CENTER, cover_width, cover_height))
        snapshot.pop()

        stops = []

        for offset, alpha in ((0.25, 0), (0.7, 0.8), (1, 0.87)):
            stop = Gsk.ColorStop()
            stop.offset = offset
            stop.color = get_color(f"rgba(0,0,0,{alpha})")
            stops.append(stop)

        snapshot.append_linear_gradient(
            bounds, Graphene.Point().init(0, 0), Graphene.Point().init(0, full_height), stops)
    else:
        top = (full_height - TEXT_BOTTOM - LINE_HEIGHT * len(lines) - NOTE_SIZE) / 2
        snapshot.save()
        snapshot.translate(Graphene.Point().init((PICTURE_WIDTH - NOTE_SIZE) / 2 + NOTE_SHIFT, max(0, top)))
        _append_icon(snapshot, widget, "sd-music-note-symbolic", NOTE_SIZE, get_color("rgba(255,255,255,0.6)"))
        snapshot.restore()

    y_pos = full_height - TEXT_BOTTOM - LINE_HEIGHT * len(lines)

    for text, weight, color in lines:
        _append_text(snapshot, widget, text, weight, color, y_pos, PICTURE_WIDTH - 2 * TEXT_MARGIN)
        y_pos += LINE_HEIGHT

    return _render(snapshot, width, height, Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED)


def draw_icon(widget, icon_name, size, color):

    snapshot = Gtk.Snapshot()
    # Without anything painted in its corners, the picture would be cut to what there is
    snapshot.append_color(get_color("rgba(0,0,0,0)"), Graphene.Rect().init(0, 0, size, size))
    _append_icon(snapshot, widget, icon_name, size, color)
    return _render(snapshot, size, size, Gdk.MemoryFormat.B8G8R8A8)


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
        self.song = "", "", None      # title, artist and cover
        self.state = False, False, None, False  # playing, with a next one, favorite (None: it can't be), failed
        self._handle = None
        self._icons = {}
        self._icons_look = None
        self._shown = None
        self._has_buttons = False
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
        self._user32, self._gdi32, self._dwmapi, self._comctl32 = (
            ctypes.WinDLL(name) for name in ("user32", "gdi32", "dwmapi", "comctl32"))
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
        self._dwmapi.DwmSetIconicThumbnail.argtypes = (pointer, pointer, wintypes.DWORD)
        self._dwmapi.DwmSetWindowAttribute.argtypes = (pointer, wintypes.DWORD, pointer, wintypes.DWORD)
        self._dwmapi.DwmInvalidateIconicBitmaps.argtypes = (pointer,)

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
        self._has_buttons = False
        self._shown = None
        self._comctl32.SetWindowSubclass(self._handle, self._procedure, 1, 0)
        self._update()

    def _on_message(self, handle, message, wparam, lparam, _subclass_id, _data):

        try:
            if message == self._button_created:
                self._has_buttons = False
                self._shown = None
                self._update()

            elif message == WM_DWMSENDICONICTHUMBNAIL and self.is_open:
                self._send_picture((lparam >> 16) & 0xFFFF, lparam & 0xFFFF)
                return 0

            elif message == WM_COMMAND and (wparam >> 16) & 0xFFFF == THBN_CLICKED and wparam & 0xFFFF in BUTTONS:
                self.on_button(wparam & 0xFFFF)
                return 0

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Player in the taskbar: %s", error)

        return self._comctl32.DefSubclassProc(handle, message, wparam, lparam)

    # What it shows #

    def show(self, title, artist, texture, is_playing, has_next, is_favorite, is_failed):

        song = title, artist, texture
        is_same_song = self.is_open and song == self.song
        self.song = song
        self.state = is_playing, has_next, is_favorite, is_failed
        self.is_open = True
        self._update()

        if not is_same_song and self._handle:
            self._dwmapi.DwmInvalidateIconicBitmaps(self._handle)

    def hide(self):

        self.song = "", "", None
        self.is_open = False
        self._update()

    def update_colors(self):
        self._update()

    def _update(self):

        if not self._handle:
            return

        look = self._get_look()
        shown = self.is_open, self.state if self.is_open else None, look

        if shown == self._shown or (not self.is_open and not self._has_buttons):
            return

        ctypes = self._ctypes
        is_open = self._wintypes.BOOL(self.is_open)

        for attribute in (DWMWA_FORCE_ICONIC_REPRESENTATION, DWMWA_HAS_ICONIC_BITMAP, DWMWA_DISALLOW_PEEK):
            self._dwmapi.DwmSetWindowAttribute(self._handle, attribute, ctypes.byref(is_open), 4)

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
            self._taskbar, UPDATE_BUTTONS if self._has_buttons else ADD_BUTTONS, self._handle, len(buttons), buttons,
            argtypes=(ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p))
        self._has_buttons = True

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

    def _send_picture(self, width, height):

        if not width or not height:
            return

        bitmap = self._create_bitmap(width, height, *draw_picture(self.window, width, height, *self.song))

        try:
            self._dwmapi.DwmSetIconicThumbnail(self._handle, bitmap, 0)
        finally:
            self._gdi32.DeleteObject(bitmap)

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
