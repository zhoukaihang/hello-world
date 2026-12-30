"""Transport tests use in-memory HTTP responses and mock sockets only."""

import socket
import ssl
import unittest
from io import BytesIO
from unittest.mock import MagicMock, patch

from adfilter import AD_HOSTS, is_ad_host
from remote import LinkError, enable_proxy, open_remote, validate_url


def answer(ip, port=443):
    return socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)


class RemoteTests(unittest.TestCase):
    def setUp(self):
        self.dns = self.enterContext(patch("remote.socket.getaddrinfo"))
        self.dns.return_value = [answer("93.184.216.34")]
        self.socket = self.enterContext(patch("remote.socket.socket"))
        self.context = self.enterContext(patch("remote.ssl.create_default_context"))
        self.wrap = self.context.return_value.wrap_socket
        self.wrap.side_effect = lambda sock, **kw: sock

    def responses(self, *raw):
        sockets = [MagicMock() for _ in raw]
        for sock, data in zip(sockets, raw):
            sock.makefile.return_value = BytesIO(b"HTTP/1.1 " + data)
        self.socket.side_effect = sockets
        return sockets

    def test_normalize_without_network(self):
        self.assertEqual(
            validate_url(" https://MEDIA.test:443/a b?token=A%2B+b#time "),
            "https://media.test/a%20b?token=A%2B+b",
        )
        self.dns.assert_not_called()

    def test_ad_filter_matches_only_complete_domain_labels(self):
        self.assertIn("doubleclick.net", AD_HOSTS)
        for host in AD_HOSTS:
            self.assertTrue(is_ad_host(host))
            self.assertTrue(is_ad_host("video." + host.upper() + "."))
            self.assertFalse(is_ad_host("not" + host))
            self.assertFalse(is_ad_host(host + ".example"))

    def test_ad_filter_blocks_before_dns_or_proxy(self):
        with (
            patch("remote._connection") as connection,
            self.assertRaisesRegex(LinkError, "advertising"),
            open_remote("https://Video.DoubleClick.NET./a.mp3"),
        ):
            self.fail("blocked host")
        connection.assert_not_called()

    def test_playback_only_redirect_is_rejected_before_second_connection(self):
        self.responses(b"302 Found\r\nLocation: https://open.spotify.com/file.mp3\r\n\r\n")
        with self.assertRaisesRegex(LinkError, "Spotify"), open_remote("https://media.test/"):
            self.fail("Unexpected connection to playback host")
        self.dns.assert_called_once()

    def test_script_media_redirect_rechecked_without_ad_filter(self):
        from media import extract_link

        self.responses(
            b"200 OK\r\nContent-Type: text/html\r\n\r\n<script>new Audio('/file.mp3')</script>",
            b"302 Found\r\nLocation: https://open.spotify.com/track/example\r\n\r\n",
        )
        with self.assertRaisesRegex(LinkError, "Spotify"):
            extract_link("https://media.test/show", filter_ads=False, discover=True)
        self.assertEqual(self.dns.call_count, 2)

    def test_catalog_request_cannot_redirect(self):
        self.responses(b"302 Found\r\nLocation: https://example.org/file.wav\r\n\r\n")
        with (
            self.assertRaisesRegex(LinkError, "redirect"),
            open_remote("https://media.test/", allow_redirects=False),
        ):
            self.fail("Unexpected catalog redirect")
        self.dns.assert_called_once()

    def test_redirect_checks_the_request_filter(self):
        redirect = b"302 Found\r\nLocation: https://cdn.doubleclick.net/file\r\n\r\n"
        self.responses(redirect, redirect, b"200 OK\r\n\r\n")
        with (
            self.assertRaisesRegex(LinkError, "advertising"),
            open_remote("https://media.test/"),
        ):
            self.fail("blocked redirect")
        self.dns.assert_called_once()
        with open_remote("https://media.test/", filter_ads=False) as (url, _):
            self.assertEqual(url, "https://cdn.doubleclick.net/file")

    def test_filter_opt_out_does_not_disable_ip_checks(self):
        self.dns.return_value = [answer("127.0.0.1")]
        with (
            self.assertRaisesRegex(LinkError, "Private"),
            open_remote("https://doubleclick.net/file", filter_ads=False),
        ):
            self.fail("unsafe address")
        self.socket.assert_not_called()

    def test_reject_unsafe_references(self):
        for url in (
            "file:///tmp/example",
            "ftp://example.test",
            "http://foo.test:8080/",
            "https://u:p@foo.test",
            "http://localhost",
            "http://printer.local",
            "http://127.1",
            "http://0x7f000001",
            "http://[::1]",
            "https://10.0.0.1",
            "https://[::ffff:127.0.0.1]",
            "http://169.254.169.254",
            "http://224.0.0.1",
            "http://[fec0::1]",
            "http://[fd00::1]",
            "http://[fe80::1]",
            "https://media.test/\nHost:x",
            "https://media.test/\udcc3",
        ):
            with self.subTest(url=url), self.assertRaises(LinkError):
                validate_url(url)
        self.dns.assert_not_called()

    def test_mixed_dns_responses_are_rejected_before_connect(self):
        self.dns.return_value.append(answer("192.168.1.1"))
        with self.assertRaises(LinkError), open_remote("https://media.test/"):
            self.fail("unsafe destination")
        self.socket.assert_not_called()

    def test_pin_address_preserve_host_and_validate_tls(self):
        (sock,) = self.responses(b"200 OK\r\nContent-Length: 4\r\n\r\ntest")
        with open_remote("https://media.test/sample?id=1") as (url, response):
            self.assertEqual(url, "https://media.test/sample?id=1")
            self.assertEqual(response.read(4), b"test")
        self.dns.assert_called_once()
        sock.connect.assert_called_once_with(("93.184.216.34", 443))
        self.wrap.assert_called_once_with(sock, server_hostname="media.test")
        request = sock.sendall.call_args.args[0]
        self.assertIn(b"GET /sample?id=1 HTTP/1.1\r\nHost: media.test\r\n", request)
        self.assertIn(b"Accept-Encoding: identity", request)
        sock.close.assert_called()

    def test_follow_relative_redirect_without_forwarding_cookies(self):
        _, next_sock = self.responses(
            b"302 Found\r\nLocation: ../play\r\nSet-Cookie: local=yes\r\n\r\n",
            b"200 OK\r\n\r\n",
        )
        with open_remote("https://media.test/video/a", "HEAD") as (url, response):
            self.assertEqual(url, "https://media.test/play")
            self.assertEqual(response.status, 200)
        headers = next_sock.sendall.call_args.args[0]
        self.assertIn(b"HEAD /play", headers)
        self.assertNotIn(b"Cookie", headers)

    def test_redirect_resolves_again(self):
        self.dns.side_effect = [[answer("93.184.216.34")], [answer("127.0.0.1")]]
        self.responses(b"301 Redirect\r\nLocation: /new\r\n\r\n")
        with self.assertRaises(LinkError), open_remote("https://media.test/"):
            self.fail("rebound destination")
        self.socket.assert_called_once()

    def test_error_messages_redact_links(self):
        for raw in (
            b"403 secret\r\n\r\n",
            b"200 OK\r\nContent-Encoding: gzip\r\n\r\n",
            b"302 Found\r\nLocation: http://media.test/secret\r\n\r\n",
        ):
            self.responses(raw)
            with (
                self.assertRaises(LinkError) as err,
                open_remote("https://media.test/secret"),
            ):
                self.fail("invalid response")
            self.assertNotIn("secret", str(err.exception))

    def test_stop_redirect_loop(self):
        self.responses(*[b"302 Found\r\nLocation: /again\r\n\r\n"] * 5)
        with (
            self.assertRaisesRegex(LinkError, "too many"),
            open_remote("https://media.test"),
        ):
            self.fail("unbounded redirects")

    def test_tls_error_is_fatal(self):
        self.wrap.side_effect = ssl.SSLCertVerificationError()
        with (
            self.assertRaisesRegex(LinkError, "TLS"),
            open_remote("https://media.test/"),
        ):
            self.fail("unverified request")
        self.socket.return_value.sendall.assert_not_called()

    def test_proxy_requires_explicit_exact_host_and_https(self):
        with (
            patch("remote._proxy_hosts", set()),
            patch.dict("os.environ", HTTPS_PROXY="http://egress.test:3128"),
            patch("remote.http.client.HTTPSConnection") as proxy,
        ):
            enable_proxy(["media.test"])
            proxy.return_value.getresponse.return_value = MagicMock(
                status=200,
                getheader=lambda *args: "identity",
            )
            with open_remote("https://media.test/file"):
                pass
            proxy.return_value.set_tunnel.assert_called_once_with("media.test", 443)
            self.dns.assert_not_called()
            self.responses(b"200 OK\r\n\r\n", b"200 OK\r\n\r\n")
            with open_remote("https://other.media.test/file"):
                pass
            with open_remote("http://media.test/file"):
                pass
            proxy.assert_called_once()
            self.assertEqual(self.dns.call_count, 2)
