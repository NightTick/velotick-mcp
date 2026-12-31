import http.client
import io
import json
import os
import socket
import ssl
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from email.message import Message
from unittest.mock import patch

from velotick_mcp.tools import Tools
from velotick_mcp.transport import CATALOG, DOCS, HTTPS, INDEX, ME, Fault, _context, sensitive

_REAL_HTTPS_CONNECTION = http.client.HTTPSConnection


class Response(io.BytesIO):
    def __init__(self, body, mime="application/json", status=200):
        super().__init__(body)
        self.headers = Message()
        self.headers["Content-Type"] = mime
        self.status = status
        self.length = len(body)

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


class TransportTests(unittest.TestCase):
    def setUp(self):
        factory = patch("velotick_mcp.transport.http.client.HTTPSConnection")
        self.connection = factory.start()
        self.addCleanup(factory.stop)
        self.fake = self.connection.return_value
        self.canary = "invalid-" + "test-only" * 3
        clean_env = {
            "VELOTICK_KEY": self.canary,
            "HTTPS_PROXY": "",
            "https_proxy": "",
            "ALL_PROXY": "",
            "all_proxy": "",
            "HTTP_PROXY": "",
            "http_proxy": "",
            "NO_PROXY": "",
            "no_proxy": "",
        }
        env = patch.dict(os.environ, clean_env)
        env.start()
        self.addCleanup(env.stop)
        self.http = HTTPS()

    def test_no_auth_on_public_get(self):
        self.fake.getresponse.return_value = Response(b"{}", "application/json")
        self.assertEqual(self.http.json(CATALOG), {})
        self.connection.assert_called_once()
        self.assertEqual(self.connection.call_args.args, ("tca.velotickdata.com",))
        self.assertEqual(self.fake.request.call_args.args, ("GET", "/api/v1/checkout/catalog"))
        headers = self.fake.request.call_args.kwargs["headers"]
        self.assertNotIn("Authorization", headers)
        self.assertNotIn("Cookie", headers)
        self.assertNotIn(self.canary, str(self.fake.request.call_args))
        self.fake.close.assert_called_once()
        self.assertIs(_context().verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(_context().check_hostname)

    def test_only_me_with_auth_and_no_output(self):
        reply = {
            "sku_code": "updown_lite_poly",
            "status": "ACTIVE",
            "expires_at": 2000,
            "quota": {"daily_file_sign_cap": 3},
            "extra": self.canary,
        }
        self.fake.getresponse.return_value = Response(json.dumps(reply).encode())
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = Tools(self.http).call("velotick_check_account_status", {})
        self.assertFalse(result["isError"])
        self.assertEqual(out.getvalue() + err.getvalue(), "")
        self.assertNotIn(self.canary, str(result))
        self.connection.assert_called_once()
        self.assertEqual(self.connection.call_args.args, ("api.velotickdata.com",))
        self.fake.request.assert_called_once()
        self.assertEqual(self.fake.request.call_args.args, ("GET", "/v1/me"))
        self.assertEqual(
            self.fake.request.call_args.kwargs["headers"]["Authorization"], "Bearer " + self.canary
        )
        self.assertNotIn("manifest", str(self.fake.request.call_args))

    def test_credentials_and_bad_status_never_echo(self):
        for status, code in [
            (401, "not_authorized"),
            (403, "not_authorized"),
            (429, "rate_limited"),
            (500, "unavailable"),
            (302, "redirect"),
            (307, "redirect"),
        ]:
            response = Response(self.canary.encode(), status=status)
            response.headers["Location"] = "https://example.invalid/" + self.canary
            self.fake.getresponse.return_value = response
            result = Tools(self.http).call("velotick_check_account_status", {})
            self.assertEqual(result["structuredContent"]["error"]["code"], code)
            self.assertNotIn(self.canary, str(result))
        self.assertEqual(self.fake.request.call_count, 6)
        self.assertEqual(
            {c.args[0] for c in self.connection.call_args_list}, {"api.velotickdata.com"}
        )

    def test_no_key_or_invalid_header(self):
        for key in ("", "\r\nx: demo", " ", "a" * 513):
            with patch.dict(os.environ, {"VELOTICK_KEY": key}):
                result = Tools(self.http).call("velotick_check_account_status", {})
                self.assertEqual(result["isError"], bool(key))
        self.connection.assert_not_called()

    def test_network_exceptions(self):
        for exc, code in [
            (TimeoutError(self.canary), "timeout"),
            (OSError(self.canary), "unavailable"),
        ]:
            self.fake.request.side_effect = exc
            result = Tools(self.http).call("velotick_list_public_samples", {})
            self.assertEqual(result["structuredContent"]["error"]["code"], code)
            self.assertNotIn(self.canary, str(result))
        self.assertEqual(self.fake.close.call_count, 2)

    def test_exact_origin_and_route(self):
        for route in [
            DOCS + "not-in-index.md",
            INDEX + "?arg=x",
            ME + "#x",
            ME + "/",
            "https://example.invalid/a.md",
            DOCS + "../read.md",
            DOCS + "%2fexample.md",
            "https://api.velotickdata.com/v1/manifest",
            "http://docs.velotickdata.com/en/data.md",
        ]:
            for fn in (self.http.text, self.http.json):
                with self.assertRaises(Fault):
                    fn(route)
        self.connection.assert_not_called()

    def test_untrusted_content_and_redirect(self):
        for code, body, mime, status in [
            ("invalid_source", b"<html>OK</html>", "text/html", 200),
            ("sensitive_content", ("Bearer " + self.canary).encode(), "text/plain", 200),
            ("redirect", b"", "text/markdown", 301),
            ("invalid_source", b"\xff", "text/markdown", 200),
            ("invalid_source", b"x" * 524289, "text/plain", 200),
        ]:
            self.fake.getresponse.return_value = Response(body, mime, status)
            with self.assertRaises(Fault) as ctx:
                self.http.text(INDEX)
            self.assertEqual(ctx.exception.code, code)

    def test_bad_json_truncated_and_encoded(self):
        truncated = Response(b"{}")
        truncated.length = 20
        encoded = Response(b"{}")
        encoded.headers["Content-Encoding"] = "gzip"
        for response in [Response(b"["), Response(b"null"), Response(b"[]"), truncated, encoded]:
            self.fake.getresponse.return_value = response
            with self.assertRaises(Fault):
                self.http.json(CATALOG)

    def test_proxy_connect_precedence_and_no_proxy(self):
        self.fake.getresponse.return_value = Response(b"{}", "application/json")
        with patch.dict(
            os.environ,
            {
                "HTTPS_PROXY": "http://127.0.0.1:7897",
                "ALL_PROXY": "http://127.0.0.1:9999",
                "HTTP_PROXY": "http://127.0.0.1:8888",
            },
        ):
            self.assertEqual(self.http.json(CATALOG), {})
        self.assertEqual(self.connection.call_args.args, ("127.0.0.1", 7897))
        self.fake.set_tunnel.assert_called_once_with("tca.velotickdata.com", 443)
        self.assertEqual(self.fake.request.call_args.args, ("GET", "/api/v1/checkout/catalog"))
        self.assertNotIn("Proxy-Authorization", self.fake.request.call_args.kwargs["headers"])

        self.connection.reset_mock()
        self.fake.set_tunnel.reset_mock()
        self.fake.getresponse.return_value = Response(b"{}", "application/json")
        with patch.dict(os.environ, {"ALL_PROXY": "127.0.0.1:7890"}):
            self.assertEqual(self.http.json(CATALOG), {})
        self.assertEqual(self.connection.call_args.args, ("127.0.0.1", 7890))
        self.fake.set_tunnel.assert_called_once_with("tca.velotickdata.com", 443)

        for no_proxy in ("*", "velotickdata.com", ".velotickdata.com", "tca.velotickdata.com:443"):
            self.connection.reset_mock()
            self.fake.set_tunnel.reset_mock()
            self.fake.getresponse.return_value = Response(b"{}", "application/json")
            with patch.dict(
                os.environ, {"HTTPS_PROXY": "http://127.0.0.1:7897", "NO_PROXY": no_proxy}
            ):
                self.assertEqual(self.http.json(CATALOG), {})
            self.assertEqual(self.connection.call_args.args, ("tca.velotickdata.com",))
            self.fake.set_tunnel.assert_not_called()

        self.connection.reset_mock()
        self.fake.set_tunnel.reset_mock()
        self.fake.getresponse.return_value = Response(b"{}", "application/json")
        with patch.dict(
            os.environ,
            {
                "http_proxy": "http://proxy.local:3128",
                "no_proxy": "docs.velotickdata.com, tca.velotickdata.com:8443",
            },
        ):
            self.assertEqual(self.http.json(CATALOG), {})
        self.assertEqual(self.connection.call_args.args, ("proxy.local", 3128))
        self.fake.set_tunnel.assert_called_once_with("tca.velotickdata.com", 443)

    def test_proxy_rejects_credentials_and_invalid_urls(self):
        secret_proxy = f"http://user:{self.canary}@127.0.0.1:7897"
        for bad in (
            secret_proxy,
            "socks5://127.0.0.1:7897",
            "https://127.0.0.1:7897",
            "http://127.0.0.1:7897/custom",
            "http://127.0.0.1:7897?x=1",
            "http://127.0.0.1:7897#frag",
            "http://127.0.0.1:99999",
            "http://127.0.0.1:notaport",
        ):
            with patch.dict(os.environ, {"HTTPS_PROXY": bad}):
                result = Tools(self.http).call("velotick_list_public_samples", {})
                self.assertEqual(result["structuredContent"]["error"]["code"], "unavailable")
                self.assertNotIn(self.canary, str(result))
        self.connection.assert_not_called()

    def test_real_http_connect_tunnel_wire_handshake(self):
        captured = []
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]

        def proxy_once():
            conn, _ = listener.accept()
            with conn:
                captured.append(conn.recv(1024).decode("latin-1"))
                conn.sendall(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
            listener.close()

        worker = threading.Thread(target=proxy_once, daemon=True)
        worker.start()
        with (
            patch("velotick_mcp.transport.http.client.HTTPSConnection", _REAL_HTTPS_CONNECTION),
            patch.dict(os.environ, {"HTTPS_PROXY": f"http://127.0.0.1:{port}"}),
        ):
            with self.assertRaises(Fault) as ctx:
                self.http.json(CATALOG)
            self.assertEqual(ctx.exception.code, "unavailable")
        worker.join(timeout=2)
        self.assertTrue(
            captured and captured[0].startswith("CONNECT tca.velotickdata.com:443 HTTP/")
        )

    def test_public_query_modes_and_secret_rejection(self):
        for allowed in (
            "https://ws.velotickdata.com/buy?lang=en",
            "https://ws.velotickdata.com/buy?lang=zh",
            "https://ws.velotickdata.com/v1/latest?coins=BTC,ETH",
            "wss://ws.velotickdata.com/v1/stream?mode=1s",
            "wss://ws.velotickdata.com/v1/stream?mode=fast",
            "wss://ws.velotickdata.com/v1/stream?coins=BTC,ETH&mode=1s",
            "wss://ws.velotickdata.com/v1/stream?coins=BTC,ETH&mode=fast",
            "wss://ws.velotickdata.com/v1/stream?mode=fast&coins=BTC",
            "https://ws.velotickdata.com/guide?lang=zh&mode=fast",
        ):
            with self.subTest(allowed=allowed):
                self.assertFalse(sensitive(f"# Guide\n{allowed}\n"))

        for blocked in (
            "wss://ws.velotickdata.com/v1/stream?coins=BTC&mode=fast&key=abc",
            "wss://ws.velotickdata.com/v1/stream?coins=BTC&token=abc",
            "wss://ws.velotickdata.com/v1/stream?auth=secret",
            "https://ws.velotickdata.com/buy?lang=en&access_token=abc",
            "https://ws.velotickdata.com/buy?api_key=abc",
            "wss://ws.velotickdata.com/v1/stream?mode=raw",
            "https://ws.velotickdata.com/buy?lang=fr",
        ):
            with self.subTest(blocked=blocked):
                self.assertTrue(sensitive(f"# Guide\n{blocked}\n"))
