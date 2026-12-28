# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import gettext
import locale
import os
import re
import sys

CURRENT_PATH = os.path.dirname(os.path.realpath(__file__))
BASE_PATH = os.path.normpath(os.path.join(CURRENT_PATH, ".."))
LOCALE_PATH = os.path.join(CURRENT_PATH, "locale")
TRANSLATION_DOMAIN = "nicotine"
LANGUAGES: tuple[tuple[str, str], ...] = (
    ("ca", "Català"),
    ("cs", "Čeština"),
    ("da", "Dansk"),
    ("de", "Deutsch"),
    ("en", "English"),
    ("es_CL", "Español (Chile)"),
    ("es_ES", "Español (España)"),
    ("et", "Eesti"),
    ("eu", "Euskara"),
    ("fr", "Français"),
    ("hr", "Hrvatski"),
    ("hu", "Magyar"),
    ("it", "Italiano"),
    ("lv", "Latviešu"),
    ("nl", "Nederlands"),
    ("pl", "Polski"),
    ("pt_BR", "Português (Brasil)"),
    ("pt_PT", "Português (Portugal)"),
    ("ru", "Русский"),
    ("ta", "தமிழ்"),
    ("tr", "Türkçe"),
    ("uk", "Українська"),
    ("zh_CN", "汉语")
)

# Only complete languages are offered, never a mix with English. Add a language here when its .po has every text
# translated (test_i18n checks it).
OFFERED_LANGUAGES: tuple[tuple[str, str], ...] = (
    ("ca", "Català"),
    ("de", "Deutsch"),
    ("en", "English"),
    ("es_ES", "Español"),
    ("eu", "Euskara"),
    ("fr", "Français"),
    ("it", "Italiano")
)
# English is the source language and the fallback
DEFAULT_LANGUAGE = "en"


def get_offered_language(language: str) -> str:
    """The language the program uses: the one chosen if it's complete (offered), otherwise English."""

    if language in {code for code, _name in OFFERED_LANGUAGES}:
        return language

    return DEFAULT_LANGUAGE


def match_offered_language(system_language: str | None) -> str:
    """The offered language closest to a system one ("es_MX" → Español, "ca_ES" → Català), or English."""

    codes = [code for code, _name in OFFERED_LANGUAGES]
    system_language = (system_language or "").replace("-", "_").split(".", maxsplit=1)[0]

    if system_language in codes:
        return system_language

    prefix = system_language.split("_", maxsplit=1)[0].lower()
    return next((code for code in codes if code.split("_", maxsplit=1)[0] == prefix), DEFAULT_LANGUAGE)


def get_system_language() -> str | None:
    """The language of Windows (or of the desktop elsewhere), as "ca_ES"."""

    if sys.platform == "win32":
        import ctypes
        return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage())

    for variable in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(variable)

        if value:
            return value.split(":", maxsplit=1)[0]

    return None


def _set_system_language(language=None) -> None:
    """Extracts the default system locale/language and applies it on systems that
    don't set the 'LC_ALL/LANGUAGE' environment variables by default (Windows,
    macOS)"""

    default_locale = None

    if sys.platform == "win32":
        import ctypes
        windll = ctypes.windll.kernel32

        if not default_locale:
            default_locale = locale.windows_locale.get(windll.GetUserDefaultLCID())

        if not language and "LANGUAGE" not in os.environ:
            language = locale.windows_locale.get(windll.GetUserDefaultUILanguage())

    elif sys.platform == "darwin":
        import plistlib
        os_preferences_path = os.path.join(
            os.path.expanduser("~"), "Library", "Preferences", ".GlobalPreferences.plist")

        try:
            with open(os_preferences_path, "rb") as file_handle:
                os_preferences = plistlib.load(file_handle)

        except Exception as error:
            os_preferences = {}
            print(f"Cannot load global preferences: {error}")

        # macOS provides locales with additional @ specifiers, e.g. en_GB@rg=US (region).
        # Remove them, since they are not supported.
        default_locale = next(iter(os_preferences.get("AppleLocale", "").split("@", maxsplit=1)))

        if default_locale.endswith("_ES"):
            # *_ES locale is currently broken on macOS (crashes when sorting strings).
            # Disable it for now.
            default_locale = "pt_PT"

        if not language and "LANGUAGE" not in os.environ:
            languages = os_preferences.get("AppleLanguages", [""])
            language = next(iter(languages)).replace("-", "_")

    if default_locale:
        os.environ["LC_ALL"] = default_locale + ".UTF-8"

    if language:
        os.environ["LANGUAGE"] = language


def bindtextdomain_c(domain: str, locale_path: str, set_current: bool = False) -> None:

    libintl_path = None
    codeset = "UTF-8"

    if sys.platform == "win32":
        libintl_path = "libintl-8.dll"

    elif sys.platform == "darwin":
        libintl_path = "libintl.8.dylib"

    if libintl_path is not None:
        import ctypes

        if getattr(sys, "frozen", False):
            # Use absolute path in frozen binaries (cx_Freeze)
            libintl_path = os.path.join(os.path.dirname(sys.executable), "lib", libintl_path)

        try:
            libintl = ctypes.cdll.LoadLibrary(libintl_path)

        except OSError as error:
            print(error)
            return

        libintl.bindtextdomain(domain.encode(), locale_path.encode())
        libintl.bind_textdomain_codeset(domain.encode(), codeset.encode())

        if set_current:
            libintl.textdomain(domain.encode())
        return

    try:
        locale.bindtextdomain(domain, locale_path)
        locale.bind_textdomain_codeset(domain, codeset)

        if set_current:
            locale.textdomain(domain)

    except AttributeError as error:
        print(error)


def apply_translations(language=None) -> None:

    # Use the same language as the rest of the system
    _set_system_language(language)

    # Install translations for Python
    gettext.install(TRANSLATION_DOMAIN, LOCALE_PATH, names=["ngettext"])

    # Install translations for C libraries (e.g. GTK)
    bindtextdomain_c(TRANSLATION_DOMAIN, LOCALE_PATH, set_current=True)


# Catalan elides the preposition before a vowel: d'anna, not de anna

_CATALAN_VOWELS = "aàeèéiíïoòóuúü"


def _is_catalan() -> bool:

    for variable in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(variable)

        if value:
            return value.split(":", maxsplit=1)[0].lower().startswith("ca")

    return False


def _takes_apostrophe(name: str) -> bool:
    """As Catalan does with any word: before a vowel or a mute h ("d'anna", "d'Hugo", "d'Ivan"), except a
    semivowel i or u that opens a syllable ("de Iago", "de Uaxactun", as "de iogurt" and "de hiena")."""

    word = name.lower()

    if word.startswith("h"):
        word = word[1:]

    if not word or word[0] not in _CATALAN_VOWELS:
        return False

    if word[0] in "iu" and len(word) > 1 and word[1] in _CATALAN_VOWELS:
        return False

    return True


def elide_before_name(text: str, name: str, placeholder: "str | None" = None) -> str:
    """In Catalan, "de" right before a user name becomes "d'" when the name starts with a vowel or a mute h.
    The other languages, and names that start with a number or a sign, stay as they are.

    placeholder: what is where the name will go, in a text that isn't filled in yet. For the texts with the name of a
    folder or a file too, which has to be written as it is."""

    if not name or not _is_catalan() or not _takes_apostrophe(name):
        return text

    return re.sub(r"(?<![\w'])([Dd])e (?=" + re.escape(placeholder or name) + ")", r"\1'", text)
