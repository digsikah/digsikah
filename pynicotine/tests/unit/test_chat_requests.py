# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Only what a stranger writes to you is a message request."""

import os
import shutil
import tempfile

from unittest import TestCase

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.slskmessages import MessageUser


class ChatRequestsTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(self.temp_path)
        config.set_config_file(os.path.join(self.temp_path, "config"))
        core.init_components(enabled_components={
            "users", "buddies", "network_filter", "privatechat", "notifications", "pluginhandler"})
        core.start()
        config.sections["souldigger"]["separate_strangers"] = True

        # Windows can't delete the folder while a chat log is open
        config.sections["logging"]["privatechat"] = False

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    @staticmethod
    def _receive(username, message):
        events.emit("message-user", MessageUser(
            username=username, message=message, message_id=1, timestamp=1, is_new_message=True), queued_message=True)

    def test_stranger(self):
        self._receive("stranger", "hi")
        self.assertTrue(core.privatechat.is_chat_request("stranger"))

    def test_closing_the_program_answers_nobody(self):
        self._receive("stranger", "hi")
        core.privatechat.remove_user("stranger", is_permanent=False)
        self.assertIn("stranger", config.sections["souldigger"]["chat_requests"])

        self._receive("stranger", "hi")
        core.privatechat.remove_user("stranger")
        self.assertNotIn("stranger", config.sections["souldigger"]["chat_requests"])

    def test_the_server_is_no_stranger(self):
        self._receive("server", "Maintenance at 12:00")
        self.assertIn("server", core.privatechat.users)
        self.assertFalse(core.privatechat.is_chat_request("server"))

    def test_program_asking_for_the_version(self):
        self._receive("stranger", "\x01VERSION\x01")
        self.assertNotIn("stranger", core.privatechat.users)
        self.assertFalse(core.privatechat.is_chat_request("stranger"))
