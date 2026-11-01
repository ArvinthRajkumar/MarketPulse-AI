import socket
import unittest


class OfflineDnsTests(unittest.TestCase):
    def test_suite_resolver_never_does_real_lookups(self):
        with self.assertRaises(socket.gaierror):
            socket.getaddrinfo("marketpulse-should-not-resolve.example", 80)

    def test_legacy_ipv4_forms_resolve_locally(self):
        for host in ("2130706433", "0x7f.0.0.1", "127.1"):
            with self.subTest(host=host):
                self.assertEqual(socket.getaddrinfo(host, 80)[0][4][0], "127.0.0.1")
        self.assertEqual(socket.getaddrinfo("0", 80)[0][4][0], "0.0.0.0")
        self.assertEqual(socket.getaddrinfo("::1", 80)[0][4][0], "::1")


if __name__ == "__main__":
    unittest.main()
