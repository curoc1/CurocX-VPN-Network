import json
import os
import socket
import unittest
from unittest.mock import patch

import psutil

import sockets_view


class SocketViewTests(unittest.TestCase):
    def test_reads_real_loopback_tcp_and_udp(self):
        for family, version, host in ((socket.AF_INET, 4, "127.0.0.1"), (socket.AF_INET6, 6, "::1")):
            with self.subTest(version=version), socket.socket(family, socket.SOCK_STREAM) as listener:
                listener.bind((host, 0))
                listener.listen(1)
                listener.settimeout(3)
                with socket.socket(family, socket.SOCK_STREAM) as client, socket.socket(family, socket.SOCK_DGRAM) as udp:
                    udp.bind((host, 0))
                    udp_port = udp.getsockname()[1]
                    client.settimeout(3)
                    client.connect(listener.getsockname())
                    client_port = client.getsockname()[1]
                    accepted, _ = listener.accept()
                    with accepted, patch.object(sockets_view, "_last_sample_at", float("-inf")):
                        result = json.loads(json.dumps(sockets_view.snapshot()))
                self.assertIsInstance(result["at"], int)
                self.assertIsNotNone(result["rows"])
                rows = [row for row in result["rows"] if row["pid"] == os.getpid() and row["family"] == version]
                tcp = [row for row in rows if row["protocol"] == "TCP"]
                self.assertTrue(any(row["local"]["port"] == listener.getsockname()[1] and row["state"] == "LISTEN" for row in tcp))
                self.assertTrue(any(row["remote"] and row["remote"]["port"] == client_port and row["state"] == "ESTABLISHED" for row in tcp))
                self.assertTrue(any(row["protocol"] == "UDP" and row["local"]["port"] == udp_port and row["state"] == "" for row in rows))

    def test_access_denied_is_not_an_empty_sample(self):
        with patch.object(sockets_view.psutil, "net_connections", side_effect=psutil.AccessDenied):
            with patch.object(sockets_view, "_last_sample_at", float("-inf")):
                result = sockets_view.snapshot()
        self.assertIsNone(result["rows"])
        self.assertIn("izin", result["error"])


if __name__ == "__main__":
    unittest.main()
