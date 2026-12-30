# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Corners, as in Windows 11 (Geometry): 4 px for everything inside a page or a dialog, 8 px only for what floats over
it. A box rounder than the one beside it is noticed at once, so another radius needs a reason: a round piece, a thin
bar, the capsule of a segmented control."""

import os
import re

from unittest import TestCase

CSS_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "gtkgui", "css", "style_souldigger.css")

IN_PAGE = {0, 4}
FLOATING = 8

# Windows, dialogs, menus, notices and the bar over the statistics
FLOATING_SURFACES = {
    "popover > contents, popover > arrow", "window.dialog.csd, window.messagedialog.csd, .sd-dialog",
    ".sd-dialog-footer", "box.sd-map-card", "toast", ".sd-toast", "window.sd-tray-window",
    "window.csd:not(.maximized):not(.fullscreen):not(.tiled):not(.tiled-top):not(.tiled-left):not(.tiled-right)"
    ":not(.tiled-bottom)",
    ".sd-player-window .sd-player-large-cover",
    "popover.sd-add-songs scrolledwindow",  # what scrolls, down to the edge of its flyout
    ".sd-tour-box", ".sd-tour-art"  # the drawing, up to the top edge of its bubble
}

# Bars, marks and columns of a few px, with 2 px (3 px the scroll bar under the pointer)
THIN = {
    "progressbar > trough", "progressbar > trough > progress", "scale > trough", "scale > trough > highlight",
    "scrollbar slider", "scrollbar:hover slider", "treeview.view progressbar, treeview.view .progressbar",
    "treeview.view trough, treeview.view .trough", "list.sd-settings-sidebar > row .sd-pill",
    "levelbar.sd-profile-bar > trough", "levelbar.sd-profile-bar > trough > block", ".sd-meter",
    ".sd-tour-dot", ".sd-art-line", ".sd-art-bar", ".sd-art-bar-done"
}

# The capsule of a segmented control: its pieces have 4 px and are 2 px inside, so 6 px follow them
SEGMENTED = {".sd-segmented", ".sd-selector-bar", ".sd-segmented:not(.sd-selector-bar)"}

# What fills a box to its edge, inside its border of 1 px: 4 less 1
INSIDE_BORDER = {".sd-profile-band"}

# Circles and pieces with round ends: the radius is half the height, or more
ROUND = {
    "image.sd-cover-play",  # the ▶ over a cover
    "box.sd-cover-playing",  # and the bars of what is playing
    "image.sd-picture-mark",  # and over the picture of an artist that isn't right
    "image.sd-cover-failed",  # and the sign of a song that can't be played
    "image.sd-pick-mark",  # the tick of an album that is picked
    ".sd-stats-cover.sd-artist-circle", ".sd-artist-ring, .sd-playing-ring",
    "button.sd-pill", "button.sd-play", "switch", "switch > slider", "switch.sd-dense", "scale > trough > slider",
    "scale.sd-color-value > trough", "button.sd-new-results", ".sd-wish-state", ".sd-bell-dot", ".sd-unseen-dot",
    "button.sd-swatch", ".sd-group-chip", ".sd-group-chip button.sd-group-chip-remove", "label.sd-me-initial",
    ".sd-me-dot", ".sd-player button.sd-player-play", ".sd-player button.sd-player-skip",
    ".sd-player-window .sd-player button.sd-player-play", "button.sd-album-play",
    "button.sd-chat-arrow", ".sd-chat-arrow-count",
    ".sd-skeleton-bar.sd-skeleton-circle", "label.sd-subtab-count", "label.sd-me-header-initial",
    "box.sd-me-picture", "button.sd-me-item .sd-me-status-dot",
    ".sd-person-avatar", ".sd-person-avatar.sd-person-avatar-small",
    ".sd-person-avatar.sd-person-avatar-large", ".sd-person-avatar-dot",
    "image.sd-person-avatar-ban, list.sd-chat-list > row image.sd-person-avatar-ban",
    "label.sd-chat-tag", "button.sd-chat-tag",
    "label.sd-profile-tag",
    "button.sd-inline-badge", ".sd-profile-picture-frame", "label.sd-profile-initial",
    ".sd-profile-ring", ".sd-profile-like", ".sd-profile-like.sd-with-picture",
    "button.sd-profile-like-remove", "button.sd-profile-like-button",
    ".sd-crop-frame",  # the circle over the picture, in its editor
    "box.sd-chat-profile-picture, overlay.sd-chat-profile-picture", ".sd-round-icon", "image.sd-template-row-icon",
    ".sd-art-play", ".sd-art-person"
}


class CornersTest(TestCase):

    def test_corners_follow_the_two_levels(self):

        with open(CSS_PATH, encoding="utf-8") as file_handle:
            css = re.sub(r"/\*.*?\*/", "", file_handle.read(), flags=re.S)

        loose = []
        selectors = set()

        for match in re.finditer(r"([^{};]+)\{([^{}]*)\}", css):
            selector = " ".join(match.group(1).split())

            for value in re.findall(r"border-(?:[a-z]+-)*radius\s*:\s*([^;]+)", match.group(2)):
                selectors.add(selector)
                radii = {int(number) for number in re.findall(r"\d+", value)}

                if selector in FLOATING_SURFACES:
                    allowed = {0, FLOATING}
                elif selector in THIN:
                    allowed = {0, 2, 3}
                elif selector in SEGMENTED:
                    allowed = IN_PAGE | {6}
                elif selector in INSIDE_BORDER:
                    allowed = {0, 3}
                elif selector in ROUND:
                    continue
                else:
                    allowed = IN_PAGE

                if not radii <= allowed:
                    loose.append(f"{selector} {{ border-radius: {value.strip()} }}")

        self.assertEqual(loose, [], "4 px inside a page or a dialog, 8 px only for what floats over it")

        # A rule that is gone or renamed doesn't leave its exception behind
        exceptions = FLOATING_SURFACES | THIN | SEGMENTED | INSIDE_BORDER | ROUND
        self.assertEqual(sorted(exceptions - selectors), [])
