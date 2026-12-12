# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The air around each section (D-373), in one place.

Every section's big boxes start EDGE px from the left and right of the window, and the first row starts
GAP px under the bar of tabs; the last box ends GAP px above the status bar. Between rows, GAP px too.
The main notebook takes EDGE - PAGE_MARGIN at each side and each page PAGE_MARGIN, so the pages that set
their own 12 px keep working. The integration test test_sd_layout measures it in every section."""

EDGE = 20
GAP = 12
PAGE_MARGIN = 12
NOTEBOOK_MARGIN = EDGE - PAGE_MARGIN
