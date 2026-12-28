# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from pynicotine.gtkgui import sdstatus
from pynicotine.slskmessages import UserStatus


class UnreachableTest(TestCase):

    def test_it_may_be_you(self):
        """Without connection, the list of someone doesn't come because of you, not because they're offline."""

        for login_status, title in ((UserStatus.OFFLINE, "You're not connected"),
                                    (UserStatus.ONLINE, "anna isn't connected")):
            with patch.object(sdstatus.core, "users", SimpleNamespace(login_status=login_status), create=True):
                self.assertEqual(sdstatus.describe_unreachable("anna", is_offline=True)[0], title)
                self.assertEqual(sdstatus.describe_unreachable("anna")[0], "anna isn't answering")
