"""Opt-in anonymous smoke test. Runs a fresh local server and prints only counts."""

from __future__ import annotations

import json
import os
import subprocess
import sys


def verify(ok: bool, stage: str) -> None:
    if not ok:
        raise SystemExit(f"Public smoke failed at {stage}")


def main() -> None:
    inputs = [
        ("get_pricing_and_catalog", {"lang": "zh"}),
        ("search_docs", {"query": "twap_60s", "limit": 3}),
        ("read_doc", {"path": "data/schema.md", "lang": "zh"}),
        ("lookup_settlement_rule", {"venue": "Polymarket", "date_utc": "2026-08-13"}),
        ("list_public_samples", {}),
        ("explain_tca_outcome", {}),
        ("check_account_status", {}),
    ]
    messages = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "clientInfo": {"name": "smoke", "version": "1"},
                "capabilities": {},
            },
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
    ]
    for i, (name, args) in enumerate(inputs, start=3):
        messages.append(
            {
                "id": i,
                "method": "tools/call",
                "params": {"name": "velotick_" + name, "arguments": args},
            }
        )
    env = os.environ.copy()
    env.pop("VELOTICK_KEY", None)
    wire = "".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages)
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "velotick_mcp"],
        input=wire.encode(),
        env=env,
        capture_output=True,
        timeout=150,
        check=False,
    )
    verify(proc.returncode == 0 and not proc.stderr, "stdio")
    replies = [json.loads(line) for line in proc.stdout.splitlines()]
    verify([r.get("id") for r in replies] == list(range(1, 10)), "message order")
    verify(len(replies[1]["result"]["tools"]) == 7, "tools/list")
    data = []
    for (name, _), reply in zip(inputs, replies[2:], strict=True):
        result = reply.get("result", {})
        verify(result.get("isError") is False, name)
        data.append(result["structuredContent"])
    prices, search, doc, calendar, samples, tca, status = data
    verify({o["product"] for o in prices["offers"]} == {"ws", "data", "tca"}, "products")
    verify(search["results"][0]["path"] == "en/data/schema.md", "field search")
    verify("twap_60s" in doc["markdown"], "Chinese schema")
    verify(calendar["twap_window_sec"] == 30, "settlement")
    verify(
        len(samples["packages"]) == 5
        and all(p["tables"] != "unknown" for p in samples["packages"]),
        "samples",
    )
    verify(len(tca["outcomes"]) == 9 and len(tca["matrices"]) == 5, "TCA")
    verify(status["configured"] is False, "unconfigured status")
    print(
        "PASS ·",
        len(prices["offers"]),
        "offers ·",
        search["documents_searched"],
        "indexed guides ·",
        len(samples["packages"]),
        "packages ·",
        len(samples["schemas"]),
        "schemas · 9 outcomes · 5 matrices · no Data status request",
    )


if __name__ == "__main__":
    main()
