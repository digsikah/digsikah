# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Programs close the connection of a search result as soon as they have it. When the same person searches again right
away, our answer has to go out on a new one."""

import time

from pynicotine.core import core
from pynicotine.slskmessages import SharedFileListResponse
from pynicotine.tests.unit.protocol.test_username_spoofing import FILE_LIST
from pynicotine.tests.unit.protocol.test_username_spoofing import PeerConnectionTestCase
from pynicotine.tests.unit.protocol.test_username_spoofing import USERNAME


class ConsecutiveAnswersTest(PeerConnectionTestCase):

    def test_answer_after_connection_closed(self):

        for _ in range(3):
            core.send_message_to_peer(USERNAME, SharedFileListResponse(cached_response=FILE_LIST))
            friend = self.accept_friend_connection()
            self.assertTrue(self.receives_file_list(friend))

            friend.close()
            time.sleep(0.3)
