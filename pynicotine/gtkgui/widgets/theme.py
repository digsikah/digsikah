# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import math
import os
import random
import re
import shutil
import sys

from functools import lru_cache

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Gtk
from gi.repository import Pango

import pynicotine
from pynicotine.config import config
from pynicotine.gtkgui.application import GTK_API_VERSION
from pynicotine.gtkgui.application import GTK_GUI_FOLDER_PATH
from pynicotine.gtkgui.application import GTK_MINOR_VERSION
from pynicotine.gtkgui.application import LIBADWAITA_API_VERSION
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdkeepicons import keep_icons
from pynicotine.logfacility import log
from pynicotine.shares import FileTypes
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import encode_path


# Global Style #


CUSTOM_CSS_PROVIDER = Gtk.CssProvider()
GTK_SETTINGS = Gtk.Settings.get_default()
use_color_scheme_portal = (  # pylint: disable=invalid-name
    sys.platform not in {"win32", "darwin"} and not LIBADWAITA_API_VERSION
)

if use_color_scheme_portal:
    # GNOME 42+ system-wide dark mode for GTK without libadwaita
    settings_portal = None  # pylint: disable=invalid-name

    class ColorScheme:
        NO_PREFERENCE = 0
        PREFER_DARK = 1
        PREFER_LIGHT = 2

    def read_color_scheme():

        color_scheme = None

        try:
            result = settings_portal.call_sync(
                method_name="Read",
                parameters=GLib.Variant.new_tuple(
                    GLib.Variant.new_string("org.freedesktop.appearance"),
                    GLib.Variant.new_string("color-scheme")
                ),
                flags=0,
                timeout_msec=1000,
                cancellable=None
            )
            color_scheme, = result.unpack()

        except Exception as error:
            log.add_debug("Cannot read color scheme, falling back to GTK theme preference: %s", error)

        return color_scheme

    def on_color_scheme_changed(_proxy, _sender_name, signal_name, parameters):

        if signal_name != "SettingChanged":
            return

        namespace, name, color_scheme, *_unused = parameters.unpack()

        if (config.sections["ui"]["dark_mode"]
                or namespace != "org.freedesktop.appearance" or name != "color-scheme"):
            return

        set_dark_mode(color_scheme == ColorScheme.PREFER_DARK)

    try:
        settings_portal = Gio.DBusProxy.new_for_bus_sync(
            bus_type=Gio.BusType.SESSION,
            flags=0,
            info=None,
            name="org.freedesktop.portal.Desktop",
            object_path="/org/freedesktop/portal/desktop",
            interface_name="org.freedesktop.portal.Settings",
            cancellable=None
        )
        settings_portal.connect("g-signal", on_color_scheme_changed)

    except Exception as portal_error:
        log.add_debug("Cannot start color scheme settings portal, falling back to GTK theme preference: %s",
                      portal_error)
        use_color_scheme_portal = False  # pylint: disable=invalid-name
else:
    def read_color_scheme():
        return None

SOULDIGGER_CSS_PROVIDERS = []
# Always on: GTK 4.20 is required at startup (gtkgui/__init__.py)
SOULDIGGER_THEME_ENABLED = (GTK_API_VERSION, GTK_MINOR_VERSION) >= (4, 20)
SOULDIGGER_ACCENT_PROVIDER = Gtk.CssProvider()
SOULDIGGER_FLYOUT_PROVIDER = Gtk.CssProvider()  # The colour of menus and flyouts with Mica (sdflyouttint.py)
SOULDIGGER_CSS_PROVIDERS += [SOULDIGGER_ACCENT_PROVIDER, SOULDIGGER_FLYOUT_PROVIDER]
_windows_accent_state = {"color": None, "timer_id": None}
_ui_scale_state = {"scale": None}


def get_ui_scale():
    """Factor for the theme's px sizes.

    GTK on Windows only uses whole scales: at 125 % it draws at 100 % and the theme's px sizes end up small. This
    works out the part GTK doesn't apply (system DPI / GTK scale). SOULDIGGER_UI_SCALE wins, for the tests."""

    if _ui_scale_state["scale"] is not None:
        return _ui_scale_state["scale"]

    scale = 1.0

    try:
        scale = float(os.environ["SOULDIGGER_UI_SCALE"])

    except (KeyError, ValueError):
        if sys.platform == "win32":
            try:
                import ctypes
                system_dpi = ctypes.windll.user32.GetDpiForSystem()
                gdk_scale = 1.0
                display = Gdk.Display.get_default()
                monitors = display.get_monitors() if display is not None else None

                if monitors is not None and monitors.get_n_items():
                    monitor = monitors.get_item(0)
                    gdk_scale = monitor.get_scale() if hasattr(monitor, "get_scale") else monitor.get_scale_factor()

                if system_dpi and gdk_scale:
                    scale = (system_dpi / 96) / gdk_scale

            except Exception as error:  # pylint: disable=broad-except
                log.add_debug("Could not read the Windows display scale: %s", error)

    scale = min(max(scale, 1.0), 3.0)

    if scale < 1.01:
        scale = 1.0

    _ui_scale_state["scale"] = scale
    return scale


SCALED_PROPERTIES = {
    "margin_start", "margin_end", "margin_top", "margin_bottom", "spacing", "row_spacing", "column_spacing",
    "width_request", "height_request", "pixel_size"
}
_px_scaling_state = {"installed": False, "set_size_request": None}


def _scale_px(value, scale):
    """Sizes of more than 1 px follow the Windows scale; -1, 0 and 1 stay as they are."""

    if isinstance(value, bool) or not isinstance(value, int) or value <= 1:
        return value

    return math.floor(value * scale + 0.5)  # Halves round up, like the CSS


def install_px_scaling():
    """The sizes in px given in code and in .ui files follow the Windows scale too.

    GTK on Windows only uses whole scales: at 125 % it draws at 100 %. The theme CSS is multiplied separately
    (scale_css_px), but margins, spacing, width_request and pixel_size set in code are not, so without this the
    settings sidebar was 202 px instead of 258, and the icons of empty pages 30 px instead of 45."""

    scale = get_ui_scale()

    if scale == 1.0 or _px_scaling_state["installed"] or GTK_API_VERSION < 4:
        return

    _px_scaling_state["installed"] = True
    original_init = Gtk.Widget.__init__

    def init(self, *args, **kwargs):
        for name in SCALED_PROPERTIES.intersection(kwargs):
            kwargs[name] = _scale_px(kwargs[name], scale)

        original_init(self, *args, **kwargs)

    Gtk.Widget.__init__ = init

    def wrap(cls, method_name):
        original = getattr(cls, method_name)

        def method(self, *args, **kwargs):
            args = [_scale_px(value, scale) for value in args]
            kwargs = {key: _scale_px(value, scale) for key, value in kwargs.items()}
            return original(self, *args, **kwargs)

        setattr(cls, method_name, method)
        return original

    for method_name in ("set_margin_start", "set_margin_end", "set_margin_top", "set_margin_bottom"):
        _px_scaling_state[method_name] = wrap(Gtk.Widget, method_name)

    _px_scaling_state["set_size_request"] = wrap(Gtk.Widget, "set_size_request")
    wrap(Gtk.Box, "set_spacing")
    wrap(Gtk.Image, "set_pixel_size")
    wrap(Gtk.Grid, "set_row_spacing")
    wrap(Gtk.Grid, "set_column_spacing")


def set_size_request_unscaled(widget, width, height):
    """For sizes measured on screen, which are already at the right scale."""

    original = _px_scaling_state["set_size_request"]

    if original is not None:
        original(widget, width, height)
    else:
        widget.set_size_request(width, height)


def set_margin_unscaled(widget, side, value):
    """For margins computed from positions on screen (side: start, end, top or bottom)."""

    method_name = f"set_margin_{side}"
    original = _px_scaling_state.get(method_name)

    if original is not None:
        original(widget, value)
    else:
        getattr(widget, method_name)(value)


def scale_ui_xml(ui_content):
    """The same for .ui files: margins, spacing and sizes in px."""

    scale = get_ui_scale()

    if scale == 1.0:
        return ui_content

    names = "|".join(name.replace("_", "-") for name in SCALED_PROPERTIES)

    def replace(match):
        return f'{match.group(1)}{_scale_px(int(match.group(2)), scale)}{match.group(3)}'

    return re.sub(rf'(<property name="(?:{names})">)(\d+)(</property>)', replace, ui_content)


def get_text_scale():
    """Windows › Accessibility › Text size: from 100 % to 225 %, only for letters.

    Windows keeps it in HKCU › Software › Microsoft › Accessibility › TextScaleFactor. It is read when the program
    starts. SOULDIGGER_TEXT_SCALE wins, for the tests."""

    if _ui_scale_state.get("text_scale") is not None:
        return _ui_scale_state["text_scale"]

    text_scale = 1.0

    try:
        text_scale = float(os.environ["SOULDIGGER_TEXT_SCALE"])

    except (KeyError, ValueError):
        if sys.platform == "win32":
            try:
                import winreg  # pylint: disable=import-error

                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Accessibility") as key:
                    text_scale = int(winreg.QueryValueEx(key, "TextScaleFactor")[0]) / 100

            except (OSError, ValueError, TypeError):
                pass

    text_scale = min(max(text_scale, 1.0), 2.25)
    _ui_scale_state["text_scale"] = text_scale
    return text_scale


def scale_css_px(css, scale=None, text_scale=None):
    """Multiplies px sizes (those over 1 px: 1 px lines stay thin).

    Font sizes also follow the Windows text size."""

    if scale is None:
        scale = get_ui_scale()

    if text_scale is None:
        text_scale = get_text_scale()

    if scale == 1.0 and text_scale == 1.0:
        return css

    def replace(match):
        value = float(match.group(2))
        factor = scale * text_scale if match.group(1) else scale

        if abs(value) <= 1:
            return match.group(0)

        # Whole pixels. With halves (10 px → 12.5 at 125 %), GTK rounded sizes in different ways and a field ended half
        # a pixel left of the box under it, with a blurred border
        new_value = math.floor(value * factor + 0.5) if value > 0 else -math.floor(-value * factor + 0.5)
        return f"{match.group(1) or ''}{new_value}px"

    return re.sub(r"(font-size:\s*|--sd-fs-[\w-]+:\s*)?(?<![\w.#-])(-?\d+(?:\.\d+)?)px", replace, css)


def update_souldigger_css():
    """Accent and font size. Environment variables win, for the tests."""

    from pynicotine.gtkgui.widgets import sdtheme

    accent = os.environ.get("SOULDIGGER_ACCENT", config.sections["ui"]["sd_accent"] or sdtheme.DEFAULT_ACCENT)
    font_size = os.environ.get(
        "SOULDIGGER_FONT_SIZE", config.sections["ui"]["sd_font_size"] or sdtheme.DEFAULT_FONT_SIZE)

    load_css(SOULDIGGER_ACCENT_PROVIDER, scale_css_px(sdtheme.get_css(accent=accent, font_size=font_size)).encode())
    _update_code_colors_later()

    # The Windows accent: it changes when you change it in Windows (checked every 5 seconds)
    timer_id = _windows_accent_state["timer_id"]

    if accent == sdtheme.WINDOWS_ACCENT and sys.platform == "win32":
        _windows_accent_state["color"] = sdtheme.get_windows_accent()

        if timer_id is None:
            _windows_accent_state["timer_id"] = GLib.timeout_add_seconds(5, _check_windows_accent)

    elif timer_id is not None:
        GLib.source_remove(timer_id)
        _windows_accent_state["timer_id"] = None


# The same values as --sd-ok, --sd-warn and --sd-red in style_souldigger.css
SOULDIGGER_LIGHT_COLORS = {"ok": "#0e710e", "warn": "#8d5400", "red": "#b8281a", "t2": "#484848", "t3": "#4f4f4f"}
SOULDIGGER_DARK_COLORS = {"ok": "#6ccb5f", "warn": "#fce100", "red": "#ff8a80", "t2": "#ababab", "t3": "#959595"}


_colors_listeners = []
_code_colors_state = {"idle_id": None, "is_dark": None}


def add_colors_listener(callback):
    """callback: called after changing between light and dark, or the accent."""
    _colors_listeners.append(callback)


def _update_code_colors_later():
    """The colours written by the code (in the text of the rows, the tags of the chats) don't follow the CSS: with the
    window open, the ones of the old theme stayed. Once, after everything else has changed."""

    if _code_colors_state["idle_id"] is None:
        _code_colors_state["idle_id"] = idle_add(_update_code_colors)


def _update_code_colors():

    _code_colors_state["idle_id"] = None

    # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets import sdmica
    from pynicotine.gtkgui.widgets.columnview import update_all_cells
    from pynicotine.gtkgui.widgets.textview import update_all_chat_colors

    update_all_cells()
    update_all_chat_colors()

    for callback in _colors_listeners:
        callback()

    is_dark = _is_dark()

    if not LIBADWAITA_API_VERSION and _code_colors_state["is_dark"] not in {None, is_dark}:
        # The edge of the window. With libadwaita it already listens to it
        sdmica.refresh()

    _code_colors_state["is_dark"] = is_dark
    return False


def _is_dark():

    if LIBADWAITA_API_VERSION:
        from gi.repository import Adw as Adwaita  # pylint: disable=no-name-in-module
        return Adwaita.StyleManager.get_default().get_dark()

    if (GTK_API_VERSION, GTK_MINOR_VERSION) >= (4, 20):
        # What set_dark_mode() sets there, instead of the old property
        return GTK_SETTINGS.props.gtk_interface_color_scheme == Gtk.InterfaceColorScheme.DARK

    return bool(GTK_SETTINGS.props.gtk_application_prefer_dark_theme)


def is_dark_mode():
    """True when Digsikah is drawn dark right now (for the few colours made in code)."""
    return _is_dark()


def get_souldigger_semantic_color(name):
    """--sd-ok, --sd-warn, --sd-red, --sd-t2 or --sd-t3 for the current mode, for Pango markup and cells."""

    return (SOULDIGGER_DARK_COLORS if _is_dark() else SOULDIGGER_LIGHT_COLORS)[name]


def get_souldigger_accent_text_color():
    """The accent as text colour (#rrggbb) for the current mode, for Pango markup."""

    from pynicotine.gtkgui.widgets import sdtheme

    accent = os.environ.get("SOULDIGGER_ACCENT", config.sections["ui"]["sd_accent"] or sdtheme.DEFAULT_ACCENT)

    return sdtheme.adjust_accent(sdtheme.resolve_accent(accent), dark=_is_dark())


def _check_windows_accent():

    from pynicotine.gtkgui.widgets import sdtheme

    if sdtheme.get_windows_accent() != _windows_accent_state["color"]:
        update_souldigger_css()

    return True


if LIBADWAITA_API_VERSION:
    from gi.repository import Adw  # pylint: disable=no-name-in-module,ungrouped-imports

    if sys.platform == "win32":
        def on_dark_mode_win32(style_manager, *_args):

            from ctypes import windll

            default = 0
            force_dark = 2

            windll.uxtheme.SetPreferredAppMode = windll.uxtheme[135]
            windll.uxtheme.FlushMenuThemes = windll.uxtheme[136]

            # Make tray icon and window titlebar menus follow dark mode
            windll.uxtheme.SetPreferredAppMode(force_dark if style_manager.get_dark() else default)
            windll.uxtheme.FlushMenuThemes()

        Adw.StyleManager.get_default().connect("notify::dark", on_dark_mode_win32)

    if (GTK_API_VERSION, GTK_MINOR_VERSION) >= (4, 20):
        def on_dark_mode_media_query(style_manager, *_args):
            # PROVA Digsikah: fa que "@media (prefers-color-scheme: dark)" del nostre CSS
            # segueixi el mode fosc de libadwaita (el triat a Aspecte o el del sistema)
            color_scheme = (
                Gtk.InterfaceColorScheme.DARK if style_manager.get_dark() else Gtk.InterfaceColorScheme.LIGHT
            )
            Gtk.Settings.get_default().props.gtk_interface_color_scheme = color_scheme

            # Cada proveïdor de CSS té la seva pròpia propietat (GTK 4.20+)
            for css_provider in SOULDIGGER_CSS_PROVIDERS:
                css_provider.props.prefers_color_scheme = color_scheme

        Adw.StyleManager.get_default().connect("notify::dark", on_dark_mode_media_query)

    Adw.StyleManager.get_default().connect("notify::dark", lambda *_args: _update_code_colors_later())


_windows_dark_state = {"dark": None, "timer_id": None}


def _check_windows_dark_mode():

    from pynicotine.gtkgui.widgets import sdtheme

    if config.sections["ui"]["dark_mode"] or config.sections["ui"].get("sd_theme") == "light":
        _windows_dark_state["timer_id"] = None
        return False

    if sdtheme.get_windows_dark_mode() != _windows_dark_state["dark"]:
        set_dark_mode(False)

    return True


def set_dark_mode(enabled):

    # Digsikah: "Light" stays light even if Windows is dark
    force_light = not enabled and config.sections["ui"].get("sd_theme") == "light"

    if not enabled and not force_light:
        # System: what Windows says, read by us and checked again every few seconds
        from pynicotine.gtkgui.widgets import sdtheme

        windows_dark = sdtheme.get_windows_dark_mode()
        _windows_dark_state["dark"] = windows_dark

        if windows_dark is not None:
            enabled = windows_dark
            force_light = not windows_dark

            if _windows_dark_state["timer_id"] is None:
                _windows_dark_state["timer_id"] = GLib.timeout_add_seconds(3, _check_windows_dark_mode)

    if LIBADWAITA_API_VERSION:
        color_scheme = Adw.ColorScheme.FORCE_DARK if enabled else Adw.ColorScheme.DEFAULT

        if force_light:
            color_scheme = Adw.ColorScheme.FORCE_LIGHT

        style_manager = Adw.StyleManager.get_default()
        style_manager.set_color_scheme(color_scheme)

        if (GTK_API_VERSION, GTK_MINOR_VERSION) >= (4, 20):
            on_dark_mode_media_query(style_manager)
        return

    if use_color_scheme_portal and not enabled:
        color_scheme = read_color_scheme()

        if color_scheme is not None:
            enabled = (color_scheme == ColorScheme.PREFER_DARK)

    if (GTK_API_VERSION, GTK_MINOR_VERSION) >= (4, 20):
        if enabled:
            GTK_SETTINGS.props.gtk_interface_color_scheme = Gtk.InterfaceColorScheme.DARK
        elif force_light:
            GTK_SETTINGS.props.gtk_interface_color_scheme = Gtk.InterfaceColorScheme.LIGHT
        else:
            GTK_SETTINGS.reset_property("gtk_interface_color_scheme")

        # Without libadwaita our own CSS followed nothing: GTK's lists went dark and the rest of the window stayed
        # light. Each provider has its own property (GTK 4.20+), as on_dark_mode_media_query does with it
        provider_scheme = Gtk.InterfaceColorScheme.DARK if enabled else Gtk.InterfaceColorScheme.LIGHT

        for css_provider in SOULDIGGER_CSS_PROVIDERS:
            css_provider.props.prefers_color_scheme = provider_scheme

        _update_code_colors_later()
        return

    GTK_SETTINGS.props.gtk_application_prefer_dark_theme = enabled


def set_use_header_bar(enabled):
    GTK_SETTINGS.props.gtk_dialogs_use_header = enabled


# The Windows emoji font (Segoe UI Emoji) has no country flags: 🇸🇦 shows the letters "SA". This small font has only the
# flags (Twemoji art), and goes in the list of fonts right after Segoe UI, before the emoji font Windows falls back to,
# so the rest of the emojis keep the Windows look
FLAGS_FONT_FAMILY = "Twemoji Country Flags"
FLAGS_FONT_PATH = os.path.join(GTK_GUI_FOLDER_PATH, "fonts", "TwemojiCountryFlags.ttf")


# Off until the flags show on Windows; there the letters "SA" showed instead
SHOW_COUNTRY_FLAG = False


def get_country_flag_emoji(country_code):
    """🇸🇦 for "SA": two regional indicator letters, drawn as a flag by the font above."""

    if not country_code or len(country_code) != 2 or not country_code.isascii() or not country_code.isalpha():
        return ""

    return "".join(chr(0x1F1E6 + ord(letter) - ord("A")) for letter in country_code.upper())


def format_country(country_code, country_name):
    """The flag followed by the country's name (🇸🇦 Saudi Arabia), where the name is written in full (header of a
    conversation, profiles). The lists keep the grey 2-letter code. A no-break space keeps the flag with the name."""

    if not country_name or not SHOW_COUNTRY_FLAG:
        return country_name

    flag = get_country_flag_emoji(country_code)
    return f"{flag}\u00a0{country_name}" if flag else country_name


def load_bundled_fonts():
    """Makes the fonts that travel with Digsikah available to the program alone (nothing is installed)."""

    if sys.platform == "win32":
        # PC check of 657f358: with DirectWrite alone the flags still showed "SA". Pango on Windows also
        # measures and shapes fonts through GDI (by their name), and GDI didn't know this one: it is also
        # given to GDI, for this program alone (FR_PRIVATE), as an installed font would be
        try:
            import ctypes  # pylint: disable=import-outside-toplevel
            fr_private = 0x10
            ctypes.windll.gdi32.AddFontResourceExW(FLAGS_FONT_PATH, fr_private, 0)

        except (AttributeError, OSError) as error:
            log.add_debug("Could not give the font of the flags to GDI: %s", error)

    try:
        from gi.repository import PangoCairo  # pylint: disable=import-outside-toplevel
        PangoCairo.FontMap.get_default().add_font_file(FLAGS_FONT_PATH)  # Pango 1.56+
        return True

    except (AttributeError, ImportError, GLib.Error) as error:
        log.add_debug("Could not load the font of the flags: %s", error)
        return False


def set_default_font():

    load_bundled_fonts()

    if sys.platform == "win32":
        # Using larger font size than the default to match modern Windows apps, and following the Windows text size
        # (Accessibility)
        GTK_SETTINGS.props.gtk_font_name = f"Segoe UI,{FLAGS_FONT_FAMILY} {round(10 * get_text_scale(), 1):g}"

    elif sys.platform == "darwin":
        # Using Helvetica Neue instead of the default font due to rendering
        # issues with the latter
        GTK_SETTINGS.props.gtk_font_name = "Helvetica Neue 13"

    else:
        return

    if GTK_API_VERSION == 3:
        return

    # Enable OS-specific font tweaks
    try:
        GTK_SETTINGS.props.gtk_font_rendering = Gtk.FontRendering.MANUAL  # pylint: disable=no-member
    except AttributeError:
        # GTK <4.16
        pass


def set_visual_settings(isolated_mode=False):

    if isolated_mode:
        # Hide minimize/maximize buttons in isolated mode (e.g. Broadway backend)
        GTK_SETTINGS.props.gtk_decoration_layout = ":close"
        GTK_SETTINGS.props.gtk_titlebar_right_click = "none"

    elif sys.platform == "darwin":
        # Left align window controls on macOS
        GTK_SETTINGS.props.gtk_decoration_layout = "close,minimize,maximize:"

    if os.environ.get("GDK_BACKEND") == "broadway":
        # Animations use a lot of CPU in Broadway, disable them
        GTK_SETTINGS.props.gtk_enable_animations = False

        if GTK_API_VERSION >= 4:
            GTK_SETTINGS.props.gtk_cursor_blink = False

    set_default_font()
    set_dark_mode(config.sections["ui"]["dark_mode"])
    set_use_header_bar(config.sections["ui"]["header_bar"])


def set_global_css():

    global_css_provider = Gtk.CssProvider()
    SOULDIGGER_CSS_PROVIDERS.append(global_css_provider)
    css_folder_path = os.path.join(GTK_GUI_FOLDER_PATH, "css")
    css = bytearray()

    with open(encode_path(os.path.join(css_folder_path, "style.css")), "rb") as file_handle:
        css += file_handle.read()

    if GTK_API_VERSION >= 4:
        add_provider_func = Gtk.StyleContext.add_provider_for_display  # pylint: disable=no-member
        display = Gdk.Display.get_default()

        with open(encode_path(os.path.join(css_folder_path, "style_gtk4.css")), "rb") as file_handle:
            css += file_handle.read()

        if sys.platform == "win32":
            with open(encode_path(os.path.join(css_folder_path, "style_gtk4_win32.css")), "rb") as file_handle:
                css += file_handle.read()

        elif sys.platform == "darwin":
            with open(encode_path(os.path.join(css_folder_path, "style_gtk4_darwin.css")), "rb") as file_handle:
                css += file_handle.read()

        elif os.environ.get("GDK_BACKEND") == "broadway":
            with open(encode_path(os.path.join(css_folder_path, "style_gtk4_broadway.css")), "rb") as file_handle:
                css += file_handle.read()

        if LIBADWAITA_API_VERSION:
            with open(encode_path(os.path.join(css_folder_path, "style_libadwaita.css")), "rb") as file_handle:
                css += file_handle.read()

        if SOULDIGGER_THEME_ENABLED:
            install_px_scaling()

            # Tema de Digsikah (necessita variables CSS i @media, GTK 4.20+).
            # L'accent i la mida de lletra van en un proveïdor a part (update_souldigger_css)
            with open(encode_path(os.path.join(css_folder_path, "style_souldigger.css")), "rb") as file_handle:
                css += scale_css_px(file_handle.read().decode()).encode()

        load_css(global_css_provider, css)

    else:
        add_provider_func = Gtk.StyleContext.add_provider_for_screen  # pylint: disable=no-member
        display = Gdk.Screen.get_default()

        with open(encode_path(os.path.join(css_folder_path, "style_gtk3.css")), "rb") as file_handle:
            css += file_handle.read()

        load_css(global_css_provider, css)

    add_provider_func(display, global_css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    if SOULDIGGER_THEME_ENABLED and GTK_API_VERSION >= 4:
        add_provider_func(display, SOULDIGGER_ACCENT_PROVIDER, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        add_provider_func(display, SOULDIGGER_FLYOUT_PROVIDER, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        update_souldigger_css()

        # Contrast themes and animation effects of Windows
        from pynicotine.gtkgui.widgets import sdaccess  # pylint: disable=import-outside-toplevel
        sdaccess.install(display)

    if LIBADWAITA_API_VERSION and (GTK_API_VERSION, GTK_MINOR_VERSION) >= (4, 20):
        # El proveïdor es crea després de triar el mode fosc: li apliquem ara
        on_dark_mode_media_query(Adw.StyleManager.get_default())

    elif SOULDIGGER_THEME_ENABLED and (GTK_API_VERSION, GTK_MINOR_VERSION) >= (4, 20):
        # The same without libadwaita
        set_dark_mode(config.sections["ui"]["dark_mode"])

    add_provider_func(display, CUSTOM_CSS_PROVIDER, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def set_global_style(isolated_mode=False):
    set_visual_settings(isolated_mode)
    set_global_css()
    update_custom_css()


# Icons #


if GTK_API_VERSION >= 4:
    ICON_THEME = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())  # pylint: disable=no-member
else:
    ICON_THEME = Gtk.IconTheme.get_default()  # pylint: disable=no-member

CUSTOM_ICON_THEME_NAME = ".nicotine-icon-theme"
FILE_STATUS_ICON_LABELS = {
    "changes-prevent-symbolic": _("Private"),
    "folder-download-symbolic": _("Downloading")
}
FILE_TYPE_ICON_LABELS = {
    "application-x-executable-symbolic": _("Executable"),
    "folder-music-symbolic": _("Audio"),
    "folder-pictures-symbolic": _("Image"),
    "package-x-generic-symbolic": _("Archive"),
    "folder-documents-symbolic": _("Miscellaneous"),
    "folder-videos-symbolic": _("Video"),
    "x-office-document-symbolic": _("Document"),
    "emblem-documents-symbolic": _("Text")
}
SHARED_FOLDER_ICON_LABELS = {
    "dialog-warning-symbolic": _("Unreadable Folder")
}
USER_STATUS_ICON_LABELS = {
    "nplus-status-available": _("Online"),
    "nplus-status-away": _("Away"),
    "nplus-status-offline": _("Offline")
}
USER_STATUS_ICON_NAMES = {
    UserStatus.ONLINE: "nplus-status-available",
    UserStatus.AWAY: "nplus-status-away",
    UserStatus.OFFLINE: "nplus-status-offline"
}


def load_custom_icons(update=False):
    """Load custom icon theme if one is selected."""

    if update:
        GTK_SETTINGS.reset_property("gtk-icon-theme-name")

    icon_theme_path = os.path.join(config.data_folder_path, CUSTOM_ICON_THEME_NAME)
    icon_theme_path_encoded = encode_path(icon_theme_path)

    parent_icon_theme_name = GTK_SETTINGS.props.gtk_icon_theme_name

    if parent_icon_theme_name == CUSTOM_ICON_THEME_NAME:
        return

    try:
        # Create internal icon theme folder
        if os.path.exists(icon_theme_path_encoded):
            shutil.rmtree(icon_theme_path_encoded)

    except Exception as error:
        log.add_debug("Failed to remove custom icon theme folder %s: %s", (icon_theme_path, error))
        return

    user_icon_theme_path = config.sections["ui"]["icontheme"]

    if not user_icon_theme_path:
        return

    user_icon_theme_path = os.path.normpath(os.path.expandvars(user_icon_theme_path))
    log.add_debug("Loading custom icon theme from %s", user_icon_theme_path)

    theme_file_path = os.path.join(icon_theme_path, "index.theme")
    theme_file_contents = (
        "[Icon Theme]\n"
        "Name=Nicotine+ Icon Theme\n"
        "Inherits=" + parent_icon_theme_name + "\n"
        "Directories=.\n"
        "\n"
        "[.]\n"
        "Size=16\n"
        "MinSize=8\n"
        "MaxSize=512\n"
        "Type=Scalable"
    )

    try:
        # Create internal icon theme folder
        os.makedirs(icon_theme_path_encoded)

        # Create icon theme index file
        with open(encode_path(theme_file_path), "w", encoding="utf-8") as file_handle:
            file_handle.write(theme_file_contents)

    except Exception as error:
        log.add_debug("Failed to enable custom icon theme %s: %s", (user_icon_theme_path, error))
        return

    icon_names = (
        ("away", USER_STATUS_ICON_NAMES[UserStatus.AWAY]),
        ("online", USER_STATUS_ICON_NAMES[UserStatus.ONLINE]),
        ("offline", USER_STATUS_ICON_NAMES[UserStatus.OFFLINE]),
        ("hilite", "nplus-tab-highlight"),
        ("hilite3", "nplus-tab-changed"),
        ("trayicon_away", "nplus-tray-away"),
        ("trayicon_away", f"{pynicotine.__application_id__}-away"),
        ("trayicon_connect", "nplus-tray-connect"),
        ("trayicon_connect", f"{pynicotine.__application_id__}-connect"),
        ("trayicon_disconnect", "nplus-tray-disconnect"),
        ("trayicon_disconnect", f"{pynicotine.__application_id__}-disconnect"),
        ("trayicon_msg", "nplus-tray-msg"),
        ("trayicon_msg", f"{pynicotine.__application_id__}-msg"),
        ("n", pynicotine.__application_id__),
        ("n", f"{pynicotine.__application_id__}-symbolic")
    )
    extensions = (".png", ".svg", ".jpg", ".jpeg", ".bmp")

    # Move custom icons to internal icon theme location
    for original_name, replacement_name in icon_names:
        for extension in extensions:
            file_path = os.path.join(user_icon_theme_path, original_name + extension)
            file_path_encoded = encode_path(file_path)

            if not os.path.isfile(file_path_encoded):
                continue

            try:
                shutil.copyfile(
                    file_path_encoded,
                    encode_path(os.path.join(icon_theme_path, replacement_name + extension))
                )
                break

            except OSError as error:
                log.add(_("Error loading custom icon %(path)s: %(error)s"), {
                    "path": file_path,
                    "error": error
                })

    # Enable custom icon theme
    GTK_SETTINGS.props.gtk_icon_theme_name = CUSTOM_ICON_THEME_NAME


def load_icons():
    """Load custom icons necessary for the application to function."""

    paths = [
        os.path.join(GTK_GUI_FOLDER_PATH, "icons"),  # Support running from folder, as well as macOS and Windows
        os.path.join(sys.prefix, "share", "icons")  # Support Python venv
    ]

    if config.sections["ui"]["icontheme"]:
        # Custom internal icon theme. Only then: GTK reads all icons again each time a folder of these changes, and the
        # one with our data does all the time
        paths.insert(0, config.data_folder_path)

    for path in paths:
        if GTK_API_VERSION >= 4:
            ICON_THEME.add_search_path(path)
        else:
            ICON_THEME.append_search_path(path)

    load_custom_icons()
    _keep_icons()


def get_flag_icon_name(country_code):

    if not country_code:
        country_code = "xx"

    return f"nplus-flag-{country_code.lower()}"


def get_file_type_icon_name(basename):

    _basename_no_extension, separator, extension = basename.rpartition(".")

    if separator:
        extension = extension.lower()

        if extension in FileTypes.AUDIO:
            return "folder-music-symbolic"

        if extension in FileTypes.IMAGE:
            return "folder-pictures-symbolic"

        if extension in FileTypes.VIDEO:
            return "folder-videos-symbolic"

        if extension in FileTypes.ARCHIVE:
            return "package-x-generic-symbolic"

        if extension in FileTypes.DOCUMENT:
            return "x-office-document-symbolic"

        if extension in FileTypes.TEXT:
            return "emblem-documents-symbolic"

        if extension in FileTypes.EXECUTABLE:
            return "application-x-executable-symbolic"

    return "folder-documents-symbolic"


_icon_keeper = {"idle_id": None}


def _keep_icons():
    """Once for all the changes in a row, as when the program starts."""

    def keep():
        _icon_keeper["idle_id"] = None
        keep_icons(ICON_THEME, pynicotine.__application_id__, get_ui_scale())
        return GLib.SOURCE_REMOVE

    if GTK_API_VERSION >= 4 and _icon_keeper["idle_id"] is None:
        _icon_keeper["idle_id"] = GLib.idle_add(keep)


def on_icon_theme_changed(*_args):
    load_custom_icons()
    _keep_icons()


ICON_THEME.connect("changed", on_icon_theme_changed)


# Fonts and Colors #


PANGO_STYLES = {
    Pango.Style.NORMAL: "normal",
    Pango.Style.ITALIC: "italic"
}
PANGO_WEIGHTS = {
    Pango.Weight.THIN: 100,
    Pango.Weight.ULTRALIGHT: 200,
    Pango.Weight.LIGHT: 300,
    Pango.Weight.SEMILIGHT: 350,
    Pango.Weight.BOOK: 380,
    Pango.Weight.NORMAL: 400,
    Pango.Weight.MEDIUM: 500,
    Pango.Weight.SEMIBOLD: 600,
    Pango.Weight.BOLD: 700,
    Pango.Weight.ULTRABOLD: 800,
    Pango.Weight.HEAVY: 900,
    Pango.Weight.ULTRAHEAVY: 1000
}
USER_STATUS_COLORS = {
    UserStatus.ONLINE: "useronline",
    UserStatus.AWAY: "useraway",
    UserStatus.OFFLINE: "useroffline"
}


# Rounded boxes: what's inside must not paint over their corners
SD_ROUNDED_CLASSES = {"sd-card", "sd-list-card", "sd-chat-card", "sd-empty-card"}


def add_css_class(widget, css_class):

    if GTK_API_VERSION >= 4:
        widget.add_css_class(css_class)              # pylint: disable=no-member

        if css_class in SD_ROUNDED_CLASSES:
            widget.set_overflow(Gtk.Overflow.HIDDEN)  # pylint: disable=no-member
        return

    widget.get_style_context().add_class(css_class)  # pylint: disable=no-member


def remove_css_class(widget, css_class):

    if GTK_API_VERSION >= 4:
        widget.remove_css_class(css_class)              # pylint: disable=no-member
        return

    widget.get_style_context().remove_class(css_class)  # pylint: disable=no-member


def set_css_class(widget, css_class, is_set):

    if is_set:
        add_css_class(widget, css_class)
    else:
        remove_css_class(widget, css_class)


def load_css(css_provider, data):

    try:
        css_provider.load_from_string(data.decode())

    except AttributeError:
        try:
            css_provider.load_from_data(data.decode(), length=-1)

        except TypeError:
            css_provider.load_from_data(data)


def _get_custom_font_css():

    css = bytearray()

    for css_selector, font in (
        ("window, popover", config.sections["ui"]["globalfont"]),
        ("treeview", config.sections["ui"]["listfont"]),
        ("textview", config.sections["ui"]["textviewfont"]),
        (".chat-view textview", config.sections["ui"]["chatfont"]),
        (".search-view treeview", config.sections["ui"]["searchfont"]),
        (".transfers-view treeview", config.sections["ui"]["transfersfont"]),
        (".userbrowse-view treeview", config.sections["ui"]["browserfont"])
    ):
        font_description = Pango.FontDescription.from_string(font)

        if font_description.get_set_fields() & (Pango.FontMask.FAMILY | Pango.FontMask.SIZE):
            css += (
                f"""
                {css_selector} {{
                    font-family: '{font_description.get_family()}', '{FLAGS_FONT_FAMILY}';
                    font-size: {font_description.get_size() // 1024}pt;
                    font-style: {PANGO_STYLES.get(font_description.get_style(), "normal")};
                    font-weight: {PANGO_WEIGHTS.get(font_description.get_weight(), "normal")};
                }}
                """.encode()
            )

    return css


def _is_color_valid(color_hex):
    return color_hex and Gdk.RGBA().parse(color_hex)


def _get_custom_color_css():

    css = bytearray()

    # User status colors
    online_color = config.sections["ui"]["useronline"]
    away_color = config.sections["ui"]["useraway"]
    offline_color = config.sections["ui"]["useroffline"]

    # The colours Nicotine+ saved by default (#16BB5C, #C9AE13, #E04F5E) count as none, so the dots follow
    # style_souldigger.css (green, amber, grey offline), as everywhere else
    old_status_colors = ("#16BB5C", "#C9AE13", "#E04F5E")

    if (str(online_color).upper(), str(away_color).upper(), str(offline_color).upper()) == old_status_colors:
        online_color = away_color = offline_color = ""

    if _is_color_valid(online_color) and _is_color_valid(away_color) and _is_color_valid(offline_color):
        css += (
            f"""
            .user-status {{
                -gtk-icon-palette: success {online_color}, warning {away_color}, error {offline_color};
            }}
            """.encode()
        )

    # Text colors
    treeview_text_color = config.sections["ui"]["search"]

    # Tabs with news use the accent. The old blue default of Nicotine+ is still saved in existing configs, so it counts
    # as no color.
    old_tab_color = "#497EC2"
    tab_changed_color = config.sections["ui"]["tab_changed"]
    tab_highlight_color = config.sections["ui"]["tab_hilite"]

    if str(tab_changed_color).upper() == old_tab_color:
        tab_changed_color = ""

    if str(tab_highlight_color).upper() == old_tab_color:
        tab_highlight_color = ""

    for css_selector, color in (
        (".notebook-tab", config.sections["ui"]["tab_default"]),
        (".notebook-tab-changed", tab_changed_color),
        (".notebook-tab-highlight", tab_highlight_color),
        ("entry", config.sections["ui"]["inputcolor"]),
        ("treeview .cell:not(:disabled):not(:selected):not(.progressbar)", treeview_text_color)
    ):
        if _is_color_valid(color):
            css += (
                f"""
                {css_selector} {{
                    color: {color};
                }}
                """.encode()
            )

    # Background colors
    for css_selector, color in (
        ("entry", config.sections["ui"]["textbg"]),
    ):
        if _is_color_valid(color):
            css += (
                f"""
                {css_selector} {{
                    background: {color};
                }}
                """.encode()
            )

    # Reset treeview column header colors
    if treeview_text_color:
        css += (
            b"""
            treeview header {
                color: initial;
            }
            """
        )

    # Workaround for GTK bug where tree view colors don't update until moving the
    # cursor over the widget. Changing the color of the text caret to a random one
    # forces the tree view to re-render with new icon/text colors (text carets are
    # never visible in our tree views, so usability is unaffected).
    css += (
        f"""
        treeview {{
            caret-color: #{random.randint(0, 0xFFFFFF):06x};
        }}

        treeview popover {{
            caret-color: initial;
        }}
        """.encode()
    )

    return css


def update_custom_css():

    using_custom_icon_theme = (GTK_SETTINGS.props.gtk_icon_theme_name == CUSTOM_ICON_THEME_NAME)
    css = bytearray(
        f"""
        .colored-icon {{
            -gtk-icon-style: {"regular" if using_custom_icon_theme else "symbolic"};
        }}
        """.encode()
    )
    css += _get_custom_font_css()
    css += _get_custom_color_css()

    load_css(CUSTOM_CSS_PROVIDER, css)


def update_tag_visuals(tag):

    color_hex = config.sections["ui"].get(tag.color_id)
    tag_props = tag.props

    if tag.secondary_callback and not config.sections["ui"]["usernamehotspots"]:
        color_hex = None

    if not color_hex:
        if tag_props.foreground_rgba:
            tag_props.foreground_rgba = None
    else:
        current_rgba = tag_props.foreground_rgba
        new_rgba = Gdk.RGBA()
        new_rgba.parse(color_hex)

        if current_rgba is None or not new_rgba.equal(current_rgba):
            tag_props.foreground_rgba = new_rgba

    # URLs
    if tag.url and tag_props.underline != Pango.Underline.SINGLE:
        tag_props.underline = Pango.Underline.SINGLE

    # Hotspots
    if not tag.callback_arg:
        return

    username_style = config.sections["ui"]["usernamestyle"]

    weight_style = Pango.Weight.BOLD if username_style == "bold" else Pango.Weight.NORMAL
    if tag_props.weight != weight_style:
        tag_props.weight = weight_style

    italic_style = Pango.Style.ITALIC if username_style == "italic" else Pango.Style.NORMAL
    if tag_props.style != italic_style:
        tag_props.style = italic_style

    underline_style = Pango.Underline.SINGLE if username_style == "underline" else Pango.Underline.NONE
    if tag_props.underline != underline_style:
        tag_props.underline = underline_style


def _name_icon_button(widget, text):

    if text and isinstance(widget, (Gtk.Button, Gtk.MenuButton)) and widget.get_icon_name() \
            and not widget.get_label():
        widget.update_property([Gtk.AccessibleProperty.LABEL], [text])


def install_accessible_names():
    """A button with only an icon is read by screen readers with the text of its tooltip (Windows: every control
    needs a name). Done once, for every button made after it."""

    if _px_scaling_state.get("names_installed") or GTK_API_VERSION < 4:
        return

    _px_scaling_state["names_installed"] = True
    original_init = Gtk.Widget.__init__
    original_set_tooltip_text = Gtk.Widget.set_tooltip_text

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)

        if "icon_name" in kwargs and kwargs.get("tooltip_text"):
            _name_icon_button(self, kwargs["tooltip_text"])

    def set_tooltip_text(self, text):
        original_set_tooltip_text(self, text)
        _name_icon_button(self, text)

    Gtk.Widget.__init__ = init
    Gtk.Widget.set_tooltip_text = set_tooltip_text


def windows_accelerator_text(text):
    """GTK writes "Shift+Ctrl+D"; Windows always orders the modifiers Ctrl, Alt, Shift. The arrow keys are written as in
    Help ("Alt+→"), as "Right" alone doesn't say it's a key."""

    arrows = _px_scaling_state.get("arrow_names")

    if arrows is None:
        arrows = _px_scaling_state["arrow_names"] = {
            Gtk.accelerator_get_label(key, 0): arrow
            for key, arrow in ((Gdk.KEY_Left, "←"), (Gdk.KEY_Right, "→"), (Gdk.KEY_Up, "↑"), (Gdk.KEY_Down, "↓"))
        }

    prefix, separator, last_key = text.rpartition("+")

    if last_key in arrows:
        text = prefix + separator + arrows[last_key]

    names = _px_scaling_state.get("modifier_names")

    if names is None:
        names = []

        for accelerator in ("<Control>a", "<Alt>a", "<Shift>a", "<Super>a"):
            _success, key, mods = Gtk.accelerator_parse(accelerator)
            names.append(Gtk.accelerator_get_label(key, mods).rsplit("+", 1)[0])

        _px_scaling_state["modifier_names"] = names

    parts = text.split("+")

    if len(parts) < 3:
        return text

    modifiers, key = parts[:-1], parts[-1]

    if not set(modifiers) <= set(names):
        return text

    return "+".join(sorted(modifiers, key=names.index) + [key])


def _on_popover_show(popover, *_args):

    if not isinstance(popover, Gtk.Popover):
        # The hook is on the "show" signal of every widget
        return True

    # A flyout opened from a button lines up with the button on the side where there's room, so it never touches the
    # edge of the window or the screen (Windows 11). Menus that open at the mouse pointer (right click) keep GTK's
    # placement.
    parent = popover.get_parent()
    has_pointing_to, _rect = popover.get_pointing_to()
    root = parent.get_root() if parent is not None else None

    # GTK starts the list of a drop-down field at its left, whatever room there is. A field with text has it at its end
    is_own_list = isinstance(parent, Gtk.DropDown) and not parent.has_css_class("entry")

    if parent is not None and root is not None and not has_pointing_to and (
            popover.get_halign() == Gtk.Align.FILL or is_own_list):
        success, bounds = parent.compute_bounds(root)

        if success:
            middle = bounds.get_x() + bounds.get_width() / 2
            popover.set_halign(Gtk.Align.END if middle > root.get_width() / 2 else Gtk.Align.START)

    _shape_as_flyout(popover, parent, has_pointing_to)

    # Shortcuts in menus: Ctrl+Shift+D, as everywhere in Windows. GTK fills them in a moment later
    _fix_accelerators(popover)
    idle_add(_fix_accelerators, popover)

    if isinstance(popover, Gtk.PopoverMenu):
        _adapt_field_menu(popover)
        decorate_menu_icons(popover)
        idle_add(decorate_menu_icons, popover)

    _play_popover_entrance(popover)
    return True


TAILED_POPOVERS = ("sd-tour-popover", "sd-teaching-tip")
FLYOUT_GAP = 8  # Between a button and its flyout (Windows guidelines, content basics)
FIELD_LIST_GAP = 4  # Between a field and its own list, which belongs to it
SUBMENU_RISE = 2  # How far above its row a submenu starts, so its first row is level with it (WinUI, 3 px lower)


def set_flyout_gap(popover, gap=FLYOUT_GAP):
    """The distance between a flyout and its button, or a field and its list, at the Windows scale: GTK takes the
    offset as it is, so at 125 % the 8 px were 6.4."""

    popover.set_offset(0, _scale_px(gap, get_ui_scale()))


def _shape_as_flyout(popover, parent, has_pointing_to):
    """Windows 11 flyouts and menus have no arrow pointing at their button; only teaching tips (and the guided tour,
    which is made of them) have a tail. GTK puts the arrow by default, so it's removed here for every flyout
    instead of relying on each one setting has_arrow=False. A flyout opened from a button is 8 px away from it; the
    list of a drop-down field stays closer."""

    if any(popover.has_css_class(css_class) for css_class in TAILED_POPOVERS):
        return

    if popover.get_has_arrow():
        popover.set_has_arrow(False)

    if parent is not None and parent.get_css_name() == "modelbutton":
        _attach_submenu(popover, parent)
        return

    if has_pointing_to or parent is None or popover.get_offset() != (0, 0):
        return

    position = popover.get_position()
    gap = FIELD_LIST_GAP if isinstance(parent, (Gtk.DropDown, Gtk.ComboBox)) else FLYOUT_GAP

    if position == Gtk.PositionType.BOTTOM:
        set_flyout_gap(popover, gap)

    elif position == Gtk.PositionType.TOP:
        popover.set_offset(0, -_scale_px(gap, get_ui_scale()))

    if popover.get_mapped():
        # It already has its place, without the gap: one that is made each time it opens has no other chance
        popover.present()


def _attach_submenu(popover, row):
    """A submenu goes beside its row, as in WinUI (CascadingMenuHelper): over the margin of its menu, up to the edge of
    the row's highlight without covering it. GTK already places it there, and on the left when there's no room."""

    popover.set_offset(0, -_scale_px(SUBMENU_RISE, get_ui_scale()))
    row.add_css_class("sd-submenu-open")

    if not getattr(popover, "sd_submenu_attached", False):
        popover.sd_submenu_attached = True
        popover.connect("unmap", lambda *_args: row.remove_css_class("sd-submenu-open"))


def _play_popover_entrance(popover):
    """A menu or flyout comes in moving a little from the side of its button and fading in, like Windows 11 menus.
    The CSS (sd-pop-*) does it; two classes of each kind, so the animation starts again every time. With Windows
    animations off no class is added, and it just appears."""

    for css_class in ("sd-pop-down-0", "sd-pop-down-1", "sd-pop-up-0", "sd-pop-up-1"):
        popover.remove_css_class(css_class)

    if not GTK_SETTINGS.props.gtk_enable_animations:
        return

    direction = "up" if popover.get_position() == Gtk.PositionType.TOP else "down"
    turn = getattr(popover, "sd_entrance_turn", 0)
    popover.sd_entrance_turn = 1 - turn
    popover.add_css_class(f"sd-pop-{direction}-{turn}")


def _adapt_field_menu(popover):
    """The right-click menu of a text field comes made by GTK: without icons, and with "Change direction", which no
    field of Windows has. Its items are known by their action, since their texts are GTK's own translations."""

    from pynicotine.gtkgui.widgets.sdmenuicons import FIELD_MENU_ICONS  # pylint: disable=import-outside-toplevel

    parent = popover.get_parent()
    model = popover.get_menu_model()

    if not isinstance(parent, (Gtk.Text, Gtk.TextView, Gtk.Label)) or model is None:
        return

    popover.sd_field_icons = icons = {}
    variant_type = GLib.VariantType("s")
    menus = [model]

    while menus:
        menu = menus.pop()

        for i in reversed(range(menu.get_n_items())):
            section = menu.get_item_link(i, Gio.MENU_LINK_SECTION)

            if section is not None:
                menus.append(section)
                continue

            action = menu.get_item_attribute_value(i, Gio.MENU_ATTRIBUTE_ACTION, variant_type)
            label = menu.get_item_attribute_value(i, Gio.MENU_ATTRIBUTE_LABEL, variant_type)

            if action is None or label is None:
                continue

            if action.get_string() == "misc.toggle-direction" and isinstance(menu, Gio.Menu):
                menu.remove(i)

            elif action.get_string() in FIELD_MENU_ICONS:
                icons[label.get_string().replace("_", "")] = FIELD_MENU_ICONS[action.get_string()]


def as_number_field(spin_button):
    """A number field like WinUI's NumberBox: ˄ and ˅ inside it, in this order. GTK puts the one that takes away
    first. The look is in the CSS (spinbutton)."""

    if GTK_API_VERSION < 4:
        return spin_button

    child = spin_button.get_first_child()
    buttons = {}

    while child is not None:
        for css_class in ("up", "down"):
            if child.has_css_class(css_class):
                buttons[css_class] = child

        child = child.get_next_sibling()

    if len(buttons) == 2:
        buttons["up"].insert_before(spin_button, buttons["down"])

    return spin_button


def decorate_menu_icons(popover):
    """GTK 4 doesn't draw the icon of a menu item that has text, so CSS draws it (class sd-mi-<icon>). In a page of
    the menu where some item has an icon, every item gets the gap (sd-mi-pad), so all the texts start in the same
    column, as in Windows. A submenu is a page of its own."""

    from pynicotine.gtkgui.widgets.sdmenuicons import get_css_class  # pylint: disable=import-outside-toplevel

    field_icons = getattr(popover, "sd_field_icons", {})
    pages = []
    page_indicators = set()
    stack = [(popover, None)]

    while stack:
        widget, page = stack.pop()
        css_name = widget.get_css_name()

        if css_name == "modelbutton":
            if page is not None:
                page.append(widget)

                if _has_menu_indicator(widget):
                    # A check item: GTK leaves its column at the start of every item of the page
                    page_indicators.add(id(page))
            continue

        if page is None and widget.get_parent() is not None and widget.get_parent().get_css_name() == "stack":
            page = []
            pages.append(page)

        child = widget.get_first_child()

        while child is not None:
            stack.append((child, page))
            child = child.get_next_sibling()

    for buttons in pages:
        has_icons = has_options_with_icon = False

        for button in buttons:
            arrow = button.get_last_child()

            if arrow is not None and arrow.get_css_name() == "arrow":
                # The › of a submenu, at the right edge and not right after the text, as in Windows
                arrow.set_hexpand(True)
                arrow.set_halign(Gtk.Align.END)
                arrow.set_margin_start(24)

            for css_class in button.get_css_classes():
                if css_class.startswith("sd-mi-"):
                    button.remove_css_class(css_class)

            icon = button.get_property("icon")
            icon_name = field_icons.get((button.get_property("text") or "").replace("_", ""))

            if isinstance(icon, Gio.ThemedIcon) and icon.get_names()[0].startswith("sd-"):
                icon_name = icon.get_names()[0]

            if icon_name is not None:
                button.add_css_class(get_css_class(icon_name))
                has_icons = True
                has_options_with_icon = has_options_with_icon or _has_menu_indicator(button)

        if has_icons:
            # With a check item, the icons go in the column of the check (as in Windows), else a gap of their own. An
            # option that has an icon as well needs both columns
            if has_options_with_icon:
                pad_class = "sd-mi-dot"
            else:
                pad_class = "sd-mi-ind" if id(buttons) in page_indicators else "sd-mi-pad"

            for button in buttons:
                button.add_css_class(pad_class)

    return False


def _has_menu_indicator(button):

    stack = [button.get_first_child()]

    while stack:
        widget = stack.pop()

        if widget is None:
            continue

        if widget.get_css_name() in {"check", "radio"}:
            return True

        stack.append(widget.get_first_child())
        stack.append(widget.get_next_sibling())

    return False


def _fix_accelerators(popover):

    stack = [popover]

    while stack:
        widget = stack.pop()

        if widget.get_css_name() == "accelerator" and isinstance(widget, Gtk.Label):
            text = widget.get_label()
            fixed = windows_accelerator_text(text)

            if fixed != text:
                widget.set_label(fixed)

        child = widget.get_first_child()

        while child is not None:
            stack.append(child)
            child = child.get_next_sibling()

    return False


def _on_stop_search(entry, *_args):
    """Escape in a search field inside a flyout. The field keeps the key for itself, so the flyout never closed. Only
    the nearest one closes: from the countries, back to the filters."""

    popover = entry.get_ancestor(Gtk.Popover)

    if popover is not None:
        popover.popdown()

    return True  # Keep the hook


def install_popover_rules():
    """Placement of flyouts and the order of shortcuts in menus, for every popover."""

    if _px_scaling_state.get("popovers_installed") or GTK_API_VERSION < 4:
        return

    _px_scaling_state["popovers_installed"] = True
    GObject.add_emission_hook(Gtk.Popover, "show", _on_popover_show)
    GObject.type_class_ref(Gtk.SearchEntry)  # Its signals don't exist until the class is first used
    GObject.add_emission_hook(Gtk.SearchEntry, "stop-search", _on_stop_search)


GRAB_CURSOR_SIZES = (32, 48, 64)  # Pictures in icons/cursors, drawn by data/scripts/draw_hands.py


def _get_windows_cursor_size():

    from ctypes import windll
    return windll.user32.GetSystemMetrics(13)  # SM_CXCURSOR


@lru_cache(maxsize=None)
def get_grab_cursor(is_grabbing=False):
    """The open hand over what can be dragged, and the closed one while it is."""

    name = "grabbing" if is_grabbing else "grab"

    if sys.platform != "win32":
        return Gdk.Cursor.new_from_name(name)

    # Windows has no such hands. The ones GTK carries are black and a third wider than the hand Windows shows over
    # a link, so these are our own, as large as that one. Windows doesn't scale them: there is one for each size.
    fallback = Gdk.Cursor.new_from_name("move")

    try:
        cursor_size = _get_windows_cursor_size()
        size = min(GRAB_CURSOR_SIZES, key=lambda candidate: abs(candidate - cursor_size))
        texture = Gdk.Texture.new_from_filename(
            os.path.join(GTK_GUI_FOLDER_PATH, "icons", "cursors", f"{name}-{size}.png"))

    except (GLib.Error, OSError) as error:
        log.add_debug("Cannot load the picture of a cursor: %s", error)
        return fallback

    # The same point of the palm in both hands, so that it doesn't jump when it closes
    return Gdk.Cursor.new_from_texture(texture, size * 11 // 32, size * 13 // 32, fallback)
