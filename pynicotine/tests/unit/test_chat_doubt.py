# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The messages written just before the connection dies may not have arrived, and the chat says so."""

import os
import shutil
import tempfile
import time

from unittest import TestCase
from unittest.mock import patch

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.slskmessages import ServerDisconnect
from pynicotine.slskmessages import UserStatus


class ChatDoubtTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(self.temp_path)
        config.set_config_file(os.path.join(self.temp_path, "config"))
        core.init_components(enabled_components={
            "users", "buddies", "network_filter", "privatechat", "notifications", "pluginhandler"})
        core.start()

        # Windows can't delete the folder while a chat log is open
        config.sections["logging"]["privatechat"] = False
        core.users.login_status = UserStatus.ONLINE

        self.now = time.monotonic() + 1000
        self.warnings = []
        events.connect("private-messages-in-doubt", self._on_doubt)

        for patcher in (
            patch("pynicotine.privatechat.time.monotonic", side_effect=lambda: self.now),
            patch.object(type(core), "send_message_to_server")
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    def _on_doubt(self, username, num_messages):
        self.warnings.append((username, num_messages))

    def _lose_connection(self, last_received, **details):
        events.emit("server-disconnect", ServerDisconnect(last_received=last_received, **details))

    def test_written_after_the_last_sign_of_the_server(self):

        start = self.now
        core.privatechat.send_message("anna", "this one arrived")

        self.now = start + 10
        core.privatechat.send_message("anna", "one")
        core.privatechat.send_message("anna", "two")
        core.privatechat.send_message("bob", "hi")

        self.now = start + 40
        self._lose_connection(last_received=start + 5)
        self.assertEqual(self.warnings, [("anna", 2), ("bob", 1)])

        # Said only once
        self._lose_connection(last_received=start + 5)
        self.assertEqual(len(self.warnings), 2)

    def test_the_server_answered_later(self):

        core.privatechat.send_message("anna", "one")
        self.now += 20
        self._lose_connection(last_received=self.now - 10)
        self.assertEqual(self.warnings, [])

    def test_written_long_before(self):
        """A dead connection is noticed much sooner: with nobody saying anything since, it had arrived."""

        start = self.now
        core.privatechat.send_message("anna", "one")
        self.now += 300
        self._lose_connection(last_received=start - 10)
        self.assertEqual(self.warnings, [])

    def test_disconnecting_on_purpose(self):

        for details in ({"manual_disconnect": True}, {"manual_reconnect": True}, {"is_relogged": True}):
            with self.subTest(details):
                core.privatechat.send_message("anna", "one")
                self._lose_connection(last_received=self.now - 10, **details)
                self.assertEqual(self.warnings, [])

    def test_what_the_program_answers_by_itself(self):

        core.privatechat.send_message("anna", "\x01VERSION\x01")
        self._lose_connection(last_received=self.now - 10)
        self.assertEqual(self.warnings, [])
