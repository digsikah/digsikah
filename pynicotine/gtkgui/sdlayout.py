# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The air around each section (D-373, D-375), in one place.

Every section's boxes keep EDGE px from the four sides of their area: the left and right of the window,
the line under the bar of tabs and the status bar. Between boxes and rows, GAP px.
The main notebook takes EDGE - PAGE_MARGIN at the four sides: the pages keep their own 12 px at the
sides and at the bottom, and the window already leaves 12 px under the bar of tabs.
The integration test test_sd_layout measures it in every section."""

EDGE = 20
GAP = 12
PAGE_MARGIN = 12
NOTEBOOK_MARGIN = EDGE - PAGE_MARGIN
