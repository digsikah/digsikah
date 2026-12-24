# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Why isn't it downloading?: every state that isn't downloading has a cause in plain words."""

from types import SimpleNamespace
from unittest import TestCase

from pynicotine.core import core
from pynicotine.slskmessages import TransferRejectReason
from pynicotine.slskmessages import UserStatus
from pynicotine.transfers import Transfer
from pynicotine.transfers import TransferStatus


class WhyNotDownloadingTest(TestCase):

    def setUp(self):

        self.old_users, self.old_downloads = core.users, core.downloads
        core.users = SimpleNamespace(login_status=UserStatus.ONLINE)
        core.downloads = SimpleNamespace(failed_users={}, get_queue_full_retry_time=lambda _user: None)

    def tearDown(self):
        core.users, core.downloads = self.old_users, self.old_downloads

    @staticmethod
    def _explain(status, **kwargs):

        from pynicotine.gtkgui.sdstatus import explain_download  # pylint: disable=import-outside-toplevel

        transfer = Transfer("anna", "@@abc\\Music\\Album\\01.flac", "", 100, status=status)

        for key, value in kwargs.items():
            setattr(transfer, key, value)

        return explain_download(transfer)

    def test_no_explanation_while_downloading_or_finished(self):

        self.assertIsNone(self._explain(TransferStatus.TRANSFERRING))
        self.assertIsNone(self._explain(TransferStatus.FINISHED))

    def test_every_other_state_has_a_cause(self):

        for status in (*TransferStatus, *TransferRejectReason, "Some custom reason"):
            if status in {TransferStatus.TRANSFERRING, TransferStatus.FINISHED}:
                continue

            title, text, find, retry = self._explain(status)
            self.assertTrue(title and text, status)
            self.assertIsInstance(find, bool)
            self.assertIsInstance(retry, bool)

    def test_files_asked_for(self):
        """The reason another Digsikah sends, in English, is said in your language."""

        from pynicotine.gtkgui.sdstatus import describe_refusal  # pylint: disable=import-outside-toplevel

        title, _text, find, retry = self._explain("Share at least 10 files")
        self.assertEqual(title, "anna asks you to share at least 10 files")
        self.assertTrue(find and retry)
        self.assertEqual(self._explain("Share some files first")[0], "anna asks you to share something first")

        self.assertEqual(describe_refusal("Share at least 10 files"), "Asks for 10 files")
        self.assertEqual(describe_refusal("Share some files first"), "Asks you to share")
        self.assertIsNone(describe_refusal("Share at least 10 files or else"))
        self.assertIsNone(describe_refusal(TransferStatus.CANCELLED))

    def test_queue_position_and_offline(self):

        self.assertIn("14", self._explain(TransferStatus.QUEUED, queue_position=14)[1])
        self.assertIn("Some custom reason", self._explain("Some custom reason")[1])

        core.users.login_status = UserStatus.OFFLINE
        self.assertEqual(self._explain(TransferStatus.USER_LOGGED_OFF)[0], "You're not connected")
