# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import io
import selectors
import time

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from pynicotine.slskmessages import UploadFile
from pynicotine.slskproto import NetworkThread
from pynicotine.slskproto import PeerConnection

FILE_SIZE = 40 * 1024 * 1024


class UploadChunksTest(TestCase):
    """An upload to a slow user arrives whole: not too much is handed to the system at once, and the connection isn't
    closed while the end of the file is on its way."""

    # pylint: disable=protected-access

    def setUp(self):

        self.network = NetworkThread(None)
        self.network._selector = Mock()

        # As Windows does, it accepts a chunk of any size at once
        self.chunk_sizes = []
        sock = Mock()
        sock.send = self.send

        self.conn = PeerConnection(
            sock=sock, addr=("127.0.0.1", 1), io_events=selectors.EVENT_READ | selectors.EVENT_WRITE,
            init=SimpleNamespace(target_username="slow", conn_type="F"), is_established=True,
            has_post_init_activity=True)
        self.upload = UploadFile(sock=sock, token=1, file_handle=io.BytesIO(bytes(FILE_SIZE)), file_size=FILE_SIZE)
        self.upload.offset = 0
        self.network._file_upload_msgs[self.conn] = self.upload

    def send(self, data):
        self.chunk_sizes.append(len(data))
        return len(data)

    def send_chunks(self, num_chunks):

        current_time = time.monotonic()

        for index in range(num_chunks):
            self.assertTrue(self.network._write_data(self.conn, current_time + index * 0.005))

    def test_chunks_grow_up_to_a_maximum(self):

        self.send_chunks(70)

        self.assertEqual(max(self.chunk_sizes), NetworkThread.UPLOAD_MAX_CHUNK_SIZE)
        self.assertGreater(FILE_SIZE, self.upload.num_bytes_sent)

    def test_whole_file_is_sent(self):

        self.send_chunks(200)
        self.assertEqual(self.upload.num_bytes_sent, FILE_SIZE)

    def test_idle_connection(self):

        def is_inactive(seconds):
            return self.network._is_connection_inactive(self.conn, self.conn.last_active + seconds, num_sockets=1)

        self.send_chunks(30)
        self.assertFalse(is_inactive(50))
        self.assertTrue(is_inactive(70))

        # The end of the file can still be on its way
        self.send_chunks(200)
        self.assertFalse(is_inactive(70))
        self.assertTrue(is_inactive(190))
