import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from fixtures_public import MockHTTP

from velotick_mcp.server import Server
from velotick_mcp.tools import Tools


def request(rid, method, **params):
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}


def init(version="2025-11-25"):
    return request(
        1,
        "initialize",
        protocolVersion=version,
        capabilities={},
        clientInfo={"name": "offline-test", "version": "1"},
    )


def rpc(*lines):
    env = os.environ.copy()
    env.pop("VELOTICK_KEY", None)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    stdin = (
        b"\n".join(
            entry if isinstance(entry, bytes) else json.dumps(entry).encode() for entry in lines
        )
        + b"\n"
    )
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "velotick_mcp"],
        input=stdin,
        capture_output=True,
        env=env,
        timeout=10,
        check=True,
    )
    if proc.stderr:
        raise AssertionError("Server unexpectedly wrote to stderr")
    return [json.loads(line) for line in proc.stdout.splitlines()]


class StdioTest(unittest.TestCase):
    def test_initialize_list_call_eof(self):
        replies = rpc(
            init(),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            request(2, "tools/list"),
            request(3, "tools/call", name="velotick_check_account_status", arguments={}),
            request("ping-4", "ping"),
        )
        self.assertEqual([r["id"] for r in replies], [1, 2, 3, "ping-4"])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-11-25")
        self.assertEqual(replies[0]["result"]["capabilities"], {"tools": {}})
        self.assertEqual(len(replies[1]["result"]["tools"]), 7)
        response = replies[2]["result"]
        self.assertFalse(response["isError"])
        self.assertFalse(response["structuredContent"]["configured"])
        self.assertEqual(response["structuredContent"], json.loads(response["content"][0]["text"]))

    def test_legacy_text(self):
        for version in ("2024-11-05", "2025-03-26", "2025-06-18"):
            replies = rpc(
                init(version), request(2, "tools/call", name="velotick_check_account_status")
            )
            self.assertEqual(replies[0]["result"]["protocolVersion"], version)
            self.assertIn("content", replies[1]["result"])
        self.assertEqual(rpc(init("1900-01-01"))[0]["result"]["protocolVersion"], "2025-11-25")

    def test_discover_without_session(self):
        meta = {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientInfo": {"name": "local", "version": "1"},
        }
        discover, listing, call, unknown = rpc(
            request(1, "server/discover", _meta=meta),
            request(2, "tools/list", _meta=meta),
            request(3, "tools/call", name="velotick_check_account_status", _meta=meta),
            request(
                4,
                "tools/list",
                _meta={**meta, "io.modelcontextprotocol/protocolVersion": "2099-09-09"},
            ),
        )
        self.assertIn("2026-07-28", discover["result"]["supportedVersions"])
        self.assertEqual(listing["result"]["cacheScope"], "public")
        self.assertTrue(listing["result"]["ttlMs"] > 0)
        self.assertNotIn("cacheScope", call["result"])
        self.assertEqual(call["result"]["resultType"], "complete")
        self.assertEqual(unknown["error"]["code"], -32022)

    def test_unexpected_input_and_oversize_are_never_echoed(self):
        marker = "qdk_" + "fictitious" * 3
        answers = rpc(
            init(),
            b"{" + marker.encode(),
            b"z" * 270000,
            b'{"id":1,"id":2}',
            request(
                2, "tools/call", name="velotick_check_account_status", arguments={"api_key": marker}
            ),
            request(3, "tools/call", name="velotick_search_docs", arguments={"query": marker}),
            request(4, "tools/call", name=marker),
            request(5, marker),
            request(marker, "ping"),
            request(6, "tools/call", name="velotick_check_account_status", authorization=marker),
            request(7, "ping"),
        )
        self.assertNotIn(marker, str(answers))
        self.assertEqual([r["error"]["code"] for r in answers[1:4]], [-32700, -32600, -32700])
        for answer in answers[4:6]:
            self.assertTrue(answer["result"]["isError"])
        self.assertEqual(
            [r["error"]["code"] for r in answers[6:10]], [-32602, -32601, -32600, -32602]
        )
        self.assertEqual(answers[-1]["result"], {})

    def test_dispatch_public_call_and_no_notification_side_effect(self):
        http = MockHTTP()
        s = Server(Tools(http))
        s.handle(init())
        params = {"name": "velotick_read_doc", "arguments": {"path": "data/schema.md"}}
        self.assertIsNone(s.handle({"jsonrpc": "2.0", "method": "tools/call", "params": params}))
        self.assertFalse(http.calls)
        message = s.handle(request(2, "tools/call", **params))
        self.assertIn("twap_60s", message["result"]["structuredContent"]["markdown"])
        self.assertEqual(len(http.calls), 2)
