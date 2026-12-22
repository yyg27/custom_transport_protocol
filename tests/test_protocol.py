import logging
import socket
import threading
import time
import unittest

import config
import server
import client
from application import Mode
from transport import TransportProtocol, create_ack_packet, TransportHeader


def setUpModule():
    logging.disable(logging.CRITICAL)


def tearDownModule():
    logging.disable(logging.NOTSET)


def start_server(mode, port):
    if mode in (Mode.OBFS, Mode.SECURE_OBFS):
        config.HTTPS_PORT = port
    srv = server.MessagingServer(host='127.0.0.1', port=port, mode=mode)
    threading.Thread(target=srv.start, daemon=True).start()
    time.sleep(0.5)
    return srv


class EndToEndTest(unittest.TestCase):

    def test_two_clients_and_a_returning_one(self):
        start_server(Mode.DEFAULT, 6801)
        first = client.MessagingClient('127.0.0.1', 6801)
        second = client.MessagingClient('127.0.0.1', 6801)
        self.assertTrue(first.connect())
        self.assertTrue(second.connect())
        self.assertTrue(second.send_message('hello'))
        first.disconnect()
        self.assertTrue(client.MessagingClient('127.0.0.1', 6801).connect())

    def test_secure_mode_shares_one_key_and_hides_the_text(self):
        srv = start_server(Mode.SECURE, 6802)
        c = client.MessagingClient('127.0.0.1', 6802, Mode.SECURE)
        self.assertTrue(c.connect())
        server_key = list(srv.clients.values())[0].encryption.key
        self.assertEqual(server_key, c.app.encryption.key)
        wire = c.app.prepare_message(c.app.send_message('top secret'))
        self.assertNotIn(b'top secret', wire)
        self.assertTrue(c.send_message('top secret'))

    def test_secure_obfs_mode_round_trip(self):
        start_server(Mode.SECURE_OBFS, 6803)
        c = client.MessagingClient('127.0.0.1', 6803, Mode.SECURE_OBFS)
        self.assertTrue(c.connect())
        self.assertTrue(c.send_message('over https'))

    def test_client_refuses_a_server_in_another_mode(self):
        start_server(Mode.SECURE, 6804)
        self.assertFalse(client.MessagingClient('127.0.0.1', 6804, Mode.DEFAULT).connect())


class TransportTest(unittest.TestCase):

    def test_packet_cut_by_the_receive_buffer_is_dropped(self):
        receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        receiver.bind(('127.0.0.1', 6805))
        receiver.settimeout(0.2)
        got = []

        def loop():
            tp = TransportProtocol()
            for _ in range(20):
                result = tp.tp_recv(receiver, buffer_size=4096)
                if result:
                    got.append(result[0])

        t = threading.Thread(target=loop, daemon=True)
        t.start()
        sender = TransportProtocol(timeout=0.2, max_retries=2)
        # repeated bytes: the cut-off part sums to zero, so the checksum alone misses it
        self.assertFalse(sender.tp_send(socket.socket(socket.AF_INET, socket.SOCK_DGRAM), b'x' * 5000, ('127.0.0.1', 6805)))
        t.join()
        self.assertEqual(got, [])

    def test_ack_numbers_above_65535(self):
        self.assertEqual(TransportHeader.unpack(create_ack_packet(70000).pack()).ack_num, 70000)


if __name__ == '__main__':
    unittest.main()
