# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from types import SimpleNamespace
from unittest import TestCase
from unittest import skipIf
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine.transfers import Transfer
from pynicotine.transfers import TransferStatus


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The bell needs a display")
class BellFolderTest(TestCase):
    """A click on "Download finished" in the bell."""

    def test_rows_without_a_file(self):
        """The rows of a person and of an album are finished too, and they have no file to look for."""

        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui.sdbell import ActivityBell
        from pynicotine.gtkgui.transfers import TransferParent

        rows = {
            "user": TransferParent("anna", status=TransferStatus.FINISHED),
            "album": TransferParent("anna", folder_path="/other", status=TransferStatus.FINISHED),
            "song": Transfer("anna", "Music\\song.flac", "/other", 1, status=TransferStatus.FINISHED)
        }
        tree_view = Mock(iterators={key: key for key in rows})
        tree_view.get_row_value.side_effect = lambda iterator, _column: rows[iterator]
        bell = SimpleNamespace(window=Mock(downloads=Mock(tree_view=tree_view)))

        with patch("pynicotine.gtkgui.sdbell.core") as mock_core:
            mock_core.downloads.get_current_download_file_path.side_effect = (
                lambda transfer: "/moved/" + transfer.virtual_path.rpartition("\\")[-1])
            ActivityBell.show_download_folder(bell, "/moved")

        tree_view.select_row.assert_called_once_with("song")
