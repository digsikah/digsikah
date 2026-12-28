# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import errno
import io
import selectors
import time

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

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
            sock=sock, addr=("127.0.0.1", 1),
            io_events=selectors.EVENT_READ | selectors.EVENT_WRITE,
            init=SimpleNamespace(
                target_username="slow", conn_type="F", sock=sock, indirect_token=None, outgoing_msgs=[]),
            is_established=True, has_post_init_activity=True)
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

    def test_file_that_gets_shorter(self):
        """Changed while it's sent: what's left goes out, and the connection closes instead of waiting for nothing."""

        self.upload.file_handle = io.BytesIO(bytes(10000))
        results = [self.network._write_data(self.conn, time.monotonic()) for _ in range(10)]

        self.assertIn(False, results)
        self.assertEqual(self.upload.num_bytes_sent, 10000)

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

    def is_timed_out(self, idle_seconds):
        """What the rest of the program is told when the connection closes after a time without activity."""

        self.network._should_process_queue = True
        self.network._conns[self.conn.sock] = self.conn
        self.network._file_init_msgs[self.conn] = SimpleNamespace(token=1)
        self.conn.last_active = time.monotonic() - idle_seconds

        with patch("pynicotine.slskproto.events") as events:
            self.network._close_connection(self.conn)

        return next(
            call.kwargs["timed_out"] for call in events.emit_main_thread.call_args_list
            if call.args[0] == "file-connection-closed")

    def test_slow_user_who_got_the_whole_file(self):
        """They needed more than a minute for the end of the file, and closed the connection: it's finished."""

        self.send_chunks(200)
        self.assertFalse(self.is_timed_out(90))

    def test_file_that_never_arrived(self):

        self.send_chunks(200)
        self.assertTrue(self.is_timed_out(190))

    def test_file_cut_halfway(self):

        self.send_chunks(30)
        self.assertTrue(self.is_timed_out(70))

    def test_who_ended_it(self):
        """A connection that the system gives up for dead isn't the same as the other end closing it."""

        for error_number, is_lost in ((errno.ETIMEDOUT, True), (errno.ECONNABORTED, True), (errno.ENETDOWN, True),
                                      (errno.ECONNRESET, False), (errno.EPIPE, False)):
            with self.subTest(errno.errorcode[error_number]):
                self.setUp()
                self.conn.sock.send = Mock(side_effect=OSError(error_number, "error"))
                self.network._conns[self.conn.sock] = self.conn
                self.network._file_init_msgs[self.conn] = SimpleNamespace(token=1)
                self.network._should_process_queue = True

                with patch("pynicotine.slskproto.events") as mock_events:
                    self.network._process_ready_output_socket(self.conn.sock, time.monotonic())

                closed = next(call for call in mock_events.emit_main_thread.call_args_list
                              if call.args[0] == "file-connection-closed")
                self.assertEqual(closed.kwargs["timed_out"], is_lost)
