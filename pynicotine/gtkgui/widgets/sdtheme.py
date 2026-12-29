# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Parts of Digsikah's theme that depend on what the person chooses (Settings › Appearance).

- Accent: 12 muted colours + Custom. Each accent adjusts itself up to 4.5:1: in dark mode it gets lighter (text
#111 on it) and in light mode darker (white text on it).
- Font size: Small / Normal / Large move the whole scale.

The result is a piece of CSS that goes AFTER style_souldigger.css and overrides its variables."""

ACCENTS = {
    "turquesa": "#2a9d8f",
    "taronja_vinil": "#e8762b",
    "terracota": "#c8664a",
    "mostassa": "#d4a13a",
    "sorra": "#c2a77d",
    "oliva": "#8f9a4b",
    "salvia": "#7fa387",
    "blau_acer": "#5b8db8",
    "lavanda": "#9b8ec4",
    "malva": "#b5739d",
    "cirera": "#b04a5a",
    "pissarra": "#7d8b99",
}
DEFAULT_ACCENT = "turquesa"
WINDOWS_ACCENT = "windows"  # The Windows accent: follows the system's accent colour

# Sizes in px: (small, list, body, subtitle, title). Small and Large: the list is 11 and 14 px; the rest moves in
# proportion.
FONT_SIZES = {  # pylint: disable=consider-using-namedtuple-or-dataclass
    # Small (Caption) · list · body · large · subtitle · title · tab (the tabs at the top)
    "petita": (11, 11, 13, 16, 18, 26, 12),
    "normal": (12, 12, 14, 18, 20, 28, 13),
    "gran": (14, 14, 16, 20, 22, 30, 15),
}
DEFAULT_FONT_SIZE = "normal"

DARK_CARD = "#2b2b2b"
# In light mode the hardest background for accent text is the darkest one it's written on (the titles of columns; the
# window grey, where links such as Learn more sit, is a little lighter), not the card
LIGHT_WINDOW = "#dde3e9"
DARK_ON_ACCENT = "#111111"
LIGHT_ON_ACCENT = "#ffffff"
MIN_CONTRAST = 4.5


def _to_rgb(color_hex):
    color_hex = color_hex.lstrip("#")
    return tuple(int(color_hex[index:index + 2], 16) for index in (0, 2, 4))


def _to_hex(rgb):
    return "#" + "".join(f"{round(value):02x}" for value in rgb)


def _luminance(color_hex):
    def channel(value):
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = (channel(value) for value in _to_rgb(color_hex))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(color_a, color_b):
    light, dark = sorted((_luminance(color_a), _luminance(color_b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _mix(color_hex, target_hex, amount):
    source, target = _to_rgb(color_hex), _to_rgb(target_hex)
    return _to_hex(tuple(value + (goal - value) * amount for value, goal in zip(source, target)))


def adjust_accent(color_hex, dark):
    """Lightens (dark) or darkens (light) the accent step by step until it reads well.

    It must reach 4.5:1 as text on the hardest background (the card in dark, the window grey in light) and with
    the text that goes on it."""

    card, on_accent, target = (
        (DARK_CARD, DARK_ON_ACCENT, "#ffffff") if dark else (LIGHT_WINDOW, LIGHT_ON_ACCENT, "#000000"))

    for step in range(101):
        candidate = _mix(color_hex, target, step / 100)

        if contrast(candidate, card) >= MIN_CONTRAST and contrast(candidate, on_accent) >= MIN_CONTRAST:
            return candidate

    return target


def get_windows_accent():
    """El color d'èmfasi de Windows (#rrggbb), o None si no n'hi ha o no és Windows.

    Windows el desa al registre com a DWORD 0xAABBGGRR (DWM › AccentColor)."""

    import sys

    if sys.platform != "win32":
        return None

    try:
        import winreg  # pylint: disable=import-error

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\DWM") as key:
            value, _value_type = winreg.QueryValueEx(key, "AccentColor")

    except OSError:
        return None

    red = value & 0xFF
    green = (value >> 8) & 0xFF
    blue = (value >> 16) & 0xFF
    return _to_hex((red, green, blue))


def get_windows_dark_mode():
    """True if Windows apps are in dark mode, False if light, None if unknown or not Windows.

    Windows keeps it in the registry (Personalize › AppsUseLightTheme). libadwaita alone doesn't follow it, so
    System would stay light."""

    import sys

    if sys.platform != "win32":
        return None

    try:
        import winreg  # pylint: disable=import-error

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            value, _value_type = winreg.QueryValueEx(key, "AppsUseLightTheme")

    except OSError:
        return None

    return not value


def resolve_accent(accent):
    """Nom d'accent, "windows" o #rrggbb → color #rrggbb."""

    if accent == WINDOWS_ACCENT:
        return get_windows_accent() or ACCENTS[DEFAULT_ACCENT]

    return ACCENTS.get(accent, accent if str(accent).startswith("#") else ACCENTS[DEFAULT_ACCENT])


def get_css(accent=DEFAULT_ACCENT, font_size=DEFAULT_FONT_SIZE):
    """Retorna el CSS de l'accent i de la mida de lletra. "accent" és un nom de ACCENTS o un color #rrggbb."""

    color_hex = resolve_accent(accent)
    light_accent = adjust_accent(color_hex, dark=False)
    dark_accent = adjust_accent(color_hex, dark=True)
    sizes = FONT_SIZES.get(font_size, FONT_SIZES[DEFAULT_FONT_SIZE])
    font_vars = "".join(
        f"--sd-fs-{name}: {size}px; "
        for name, size in zip(("small", "list", "body", "large", "subtitle", "title", "tab"), sizes))

    def tint(color, alpha):
        red, green, blue = _to_rgb(color)
        return f"rgba({red}, {green}, {blue}, {alpha})"

    return (
        f":root {{ --sd-accent: {light_accent}; --sd-onA: {LIGHT_ON_ACCENT}; "
        # A veil of the darkened accent would turn grey over the light boxes: --sd-wash is its livelier version
        f"--sd-tint: color-mix(in srgb, var(--sd-wash) 22%, transparent); {font_vars}}}\n"
        f"@media (prefers-color-scheme: dark) {{ :root {{ --sd-accent: {dark_accent}; "
        f"--sd-onA: {DARK_ON_ACCENT}; --sd-tint: {tint(dark_accent, 0.16)}; }} }}\n"
    )
