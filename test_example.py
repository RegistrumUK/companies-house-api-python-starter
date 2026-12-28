"""Runs the starter against a local server, so it needs no API key: python -m unittest"""

import base64
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import parse_qs, urlparse

import requests

import example
import psc_example


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.seen.append(self)
        url = urlparse(self.path)
        status, headers, body = self.server.respond(url.path, parse_qs(url.query))
        payload = json.dumps(body).encode()
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


class StarterTest(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.seen = []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        base = f"http://127.0.0.1:{self.server.server_port}"
        for module in (example, psc_example):
            patcher = mock.patch.object(module, "BASE_URL", base)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_key_is_the_basic_auth_username(self):
        self.server.respond = lambda path, query: (200, {}, {"company_name": "TESCO PLC"})
        self.assertEqual(example.get_company("00445790", "my-key")["company_name"], "TESCO PLC")
        sent = self.server.seen[0].headers["Authorization"]
        self.assertEqual(sent, "Basic " + base64.b64encode(b"my-key:").decode())

    def test_waits_for_retry_after_then_succeeds(self):
        replies = iter([(429, {"Retry-After": "7"}, {}), (200, {}, {"ok": True})])
        self.server.respond = lambda path, query: next(replies)
        with mock.patch.object(example.time, "sleep") as sleep:
            self.assertEqual(example.get_company("1", "k"), {"ok": True})
        sleep.assert_called_once_with(7)

    def test_officers_reads_every_page(self):
        def respond(path, query):
            start, size = int(query["start_index"][0]), int(query["items_per_page"][0])
            return 200, {}, {"items": list(range(80))[start:start + size], "total_results": 80}

        self.server.respond = respond
        self.assertEqual(example.get_all_officers("1", "k"), list(range(80)))

    def test_registrum_key_header_and_errors(self):
        self.server.respond = lambda path, query: (200, {}, {"data": {"total_active": 1}})
        self.assertEqual(psc_example.get("/company/1/psc", "my-key"), {"total_active": 1})
        self.assertEqual(self.server.seen[0].headers["X-API-Key"], "my-key")
        self.server.respond = lambda path, query: (401, {}, {})
        with self.assertRaises(requests.HTTPError):
            psc_example.get("/company/1/psc", "bad")


if __name__ == "__main__":
    unittest.main()
