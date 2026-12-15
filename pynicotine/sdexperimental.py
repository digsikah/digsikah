# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Experimental features (D-460), as the ExperimentalFeaturesPage of Dev Home: new features that still need
testing come here first, turned off, and anyone can turn them on in Settings › General to try them (with friends,
D-274). When a feature is good, it leaves the list and is simply part of Souldigger.

Only the new ones that come from now on go here (Víctor, 12-12): the list starts empty."""

from pynicotine.config import config


def get_features():
    """(id, title, description) of each feature being tried, in the order shown. Texts are translated here,
    when they're asked for, so they follow the language."""

    features = []

    # D-132: only where Windows can paint it (Windows 11 22H2 or later)
    if is_mica_supported():
        features.append(
            ("mica", _("Mica background"),
             _("The window takes a faint tint from your desktop wallpaper, like Windows 11's own apps")))

    return features


def is_mica_supported():
    """DWMWA_SYSTEMBACKDROP_TYPE exists from Windows 11 22H2 (build 22621)."""

    import sys  # pylint: disable=import-outside-toplevel

    if sys.platform != "win32":
        return False

    try:
        return sys.getwindowsversion().build >= 22621
    except Exception:  # pylint: disable=broad-except
        return False


def is_enabled(feature_id):
    return bool(config.sections["souldigger"].get("experimental", {}).get(feature_id, False))


def set_enabled(feature_id, enabled):

    features = config.sections["souldigger"].setdefault("experimental", {})

    if enabled:
        features[feature_id] = True
    else:
        # Off is the default: nothing to keep
        features.pop(feature_id, None)
