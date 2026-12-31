import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from fixtures_public import MockHTTP

from velotick_mcp.documents import Documents
from velotick_mcp.samples import SAMPLE_CDN
from velotick_mcp.tools import TOOLS, Tools
from velotick_mcp.transport import CATALOG, COVERAGE, DATA, DOCS, INDEX, ME, QUALITY, SAMPLES, Fault


class ToolTest(unittest.TestCase):
    def setUp(self):
        self.http = MockHTTP()
        self.tools = Tools(self.http)
        clean = patch.dict(os.environ, {"VELOTICK_KEY": ""})
        clean.start()
        self.addCleanup(clean.stop)

    def call(self, tool, expected=None, **args):
        result = self.tools.call("velotick_" + tool, args)
        self.assertEqual(result["isError"], expected is not None)
        data = result["structuredContent"]
        self.assertEqual(data, json.loads(result["content"][0]["text"]))
        if expected:
            self.assertEqual(data["error"]["code"], expected)
        return data

    def test_contract(self):
        self.assertEqual(len(TOOLS), 7)
        self.assertEqual({t["name"] for t in TOOLS}, set(self.tools.actions))
        for t in TOOLS:
            self.assertTrue(t["annotations"]["readOnlyHint"])
            self.assertFalse(t["annotations"]["destructiveHint"])
            self.assertFalse(t["inputSchema"]["additionalProperties"])
            for arg in ("key", "apiKey", "api_key", "VELOTICK_KEY", "Authorization", "url"):
                result = self.tools.call(t["name"], {arg: "unexpected-input"})
                self.assertTrue(result["isError"])
                self.assertNotIn("unexpected-input", str(result))
        self.assertEqual(self.http.calls, [])

    def test_pricing_live_and_localized(self):
        get = "get_pricing_and_catalog"
        data = self.call(get)
        self.assertEqual(len(data["offers"]), 9)
        products = {o["sku"]: o for o in data["offers"]}
        self.assertEqual(products["single_coin"]["term_days"], 30)
        self.assertEqual(products["single_coin"]["renewal_days"], 30)
        self.assertEqual(products["all_coins"]["term_days"], 30)
        self.assertEqual(products["all_coins"]["renewal_days"], 30)
        self.assertEqual(products["web_only"]["price_usd"], "19")
        self.assertEqual(products["full_access"]["renewal_usd"], "29")
        self.assertEqual(products["full_access"]["term_days"], 30)
        self.assertEqual(products["predict_pro"]["venue"], "Predict.fun")
        self.assertEqual(products["updown_pro_poly"]["price_usd"], "69")
        self.assertEqual(products["poly_quant_flagship"]["price_usd"], "139")
        self.assertEqual(data["tca_web_to_cli"]["minimum_usd"], 4)
        self.assertEqual(data["tca_web_to_cli"]["per_period_usd"], "20")
        self.assertEqual(
            data["free_trials"]["tca"],
            {
                "days": 3,
                "lookback_days": 3,
                "rounds_per_day": 30,
                "requests_per_day": 90,
                "shared_web_cli": True,
            },
        )
        self.assertEqual(data["free_trials"]["ws"]["hours"], 6)
        self.assertEqual(data["payment_options"]["stablecoins"][0]["assets"], ["USDT", "USDC"])
        self.assertEqual(
            data["coverage"]["regular_series"]["Predict.fun"]["latest_quality_report"], "2026-12-20"
        )
        self.http.routes[CATALOG]["offers"][0]["amount_minor"] = 12_345_678
        self.http.routes[DOCS + "en/billing.md"] = self.http.routes[DOCS + "en/billing.md"].replace(
            "90 requests", "31 requests"
        )
        changed = self.call(get, lang="zh")
        self.assertEqual(changed["offers"][0]["price_usd"], "12.345678")
        self.assertEqual(changed["offers"][0]["name"], "单币种")
        self.assertEqual(changed["free_trials"]["tca"]["requests_per_day"], 31)
        self.assertEqual(changed["links"]["home"], "https://velotickdata.com/")
        self.assertEqual(self.http.calls.count(CATALOG), 2)
        self.assertEqual(self.http.calls.count(COVERAGE), 2)

    def test_payment_choices_are_live(self):
        data = self.call("get_pricing_and_catalog")
        self.assertIn("Alipay", data["payment_options"]["creem_mor"]["possible_methods"])
        billing = DOCS + "en/billing.md"
        self.http.routes[billing] = self.http.routes[billing].replace(" and Alipay", "")
        changed = self.call("get_pricing_and_catalog")["payment_options"]
        self.assertNotIn("Alipay", changed["creem_mor"]["possible_methods"])
        self.http.routes[CATALOG]["hosted_rails"] = []
        self.http.routes[CATALOG]["networks"] = []
        result = self.call("get_pricing_and_catalog")
        self.assertTrue(all(not offer["hosted_rails"] for offer in result["offers"]))
        closed = result["payment_options"]
        self.assertEqual(closed["stablecoins"], [])
        self.assertNotIn("creem_mor", closed)

    def test_catalog_failure_never_reuses_prices(self):
        self.call("get_pricing_and_catalog")
        self.http.routes[CATALOG] = TimeoutError("confidential")
        data = self.call("get_pricing_and_catalog", "timeout")
        self.assertTrue(data["error"]["retryable"])
        self.assertNotIn("offers", data)
        self.assertNotIn("confidential", str(data))

    def test_invalid_catalog_and_missing_fields(self):
        self.http.routes[DOCS + "en/billing.md"] = "# Billing\nTerms unavailable"
        self.assertEqual(
            self.call("get_pricing_and_catalog")["free_trials"]["tca"]["days"], "unknown"
        )
        self.http.routes[CATALOG]["offers"][0]["amount_minor"] = True
        self.call("get_pricing_and_catalog", "invalid_source")
        self.http.routes[QUALITY] = OSError("private")
        self.call("get_pricing_and_catalog", "unavailable")

    def test_search_languages_and_original(self):
        hits = self.call("search_docs", query="TWAP_60S", limit=1)["results"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["path"], "en/data/schema.md")
        self.assertEqual(hits[0]["line"], 3)
        self.assertEqual(
            self.call("read_doc", path=hits[0]["path"])["markdown"],
            self.http.routes[hits[0]["source"]],
        )
        zh = self.call("search_docs", query="原生均价", lang="zh")["results"][0]
        self.assertEqual(zh["path"], "data/schema.md")
        self.assertIn(
            "原生均价", self.call("read_doc", path="/data/schema.md", lang="zh")["markdown"]
        )
        self.assertTrue(self.call("read_doc", path="SKILL.md")["markdown"].startswith("# Skill"))
        self.assertEqual(self.call("search_docs", query="wordwithoutmatches")["results"], [])
        self.assertFalse(any("TWAP_60S" in url for url in self.http.calls))

    def test_index_intersection(self):
        self.assertIn("en/methodology.md", self.call("read_doc", path="methodology.md")["path"])
        self.assertIn("方法论", self.call("read_doc", path="methodology.md", lang="zh")["markdown"])
        for extra_slug in ("freshness.md", "licensing.md", "changelog.md"):
            self.assertEqual(self.call("read_doc", path=extra_slug)["path"], "en/" + extra_slug)
        self.http.routes[INDEX] += (
            "\n- [X](https://example.invalid/en/ws.md)\n- [bad](" + DOCS + "en/private.md)"
        )
        self.call("read_doc", "invalid_path", path="agents.md")
        self.call("read_doc", "invalid_path", path="private.md")
        self.call("search_docs", query="fields")
        self.assertFalse(any("example.invalid" in u or "private.md" in u for u in self.http.calls))

    def test_ttl_and_stale_fallback_on_transient_errors(self):
        now = [0]
        self.tools.docs = Documents(self.http, ttl=10, clock=lambda: now[0])
        self.tools.actions["velotick_search_docs"] = self.tools.docs.search
        self.tools.actions["velotick_read_doc"] = self.tools.docs.read
        docs = self.tools.docs
        url = DOCS + "en/data/schema.md"
        first = docs.read("data/schema.md")
        now[0] = 9
        self.assertEqual(first, docs.read("data/schema.md"))
        self.assertEqual(self.http.calls.count(url), 1)

        # Warm search cache, then expire TTL and simulate transient timeout/5xx on one doc.
        self.call("search_docs", query="twap_60s")
        now[0] = 10
        for transient in (TimeoutError(), OSError(), Fault("timeout"), Fault("unavailable")):
            self.http.routes[url] = transient
            self.assertEqual(docs.read("data/schema.md"), first)
            hits = self.call("search_docs", query="twap_60s")["results"]
            self.assertEqual(hits[0]["path"], "en/data/schema.md")

        # Stale fallback does not extend TTL; next healthy call refreshes immediately.
        self.http.routes[url] = "# New\n| `twap_60s` | float | updated |\n"
        self.assertTrue(docs.read("data/schema.md")["markdown"].startswith("# New"))

        # Non-transient security or format errors still fail closed after TTL expiry.
        now[0] = 25
        for fatal in (Fault("sensitive_content"), Fault("invalid_source"), Fault("redirect")):
            self.http.routes[url] = fatal
            with self.assertRaises(Fault) as ctx:
                docs.read("data/schema.md")
            self.assertEqual(ctx.exception.code, fatal.code)

        # Pricing survives transient docs hiccups once terms were cached, without caching live prices.
        self.http.routes[url] = first["markdown"]
        warm_tools = Tools(self.http)
        warm_pricing = warm_tools.call("velotick_get_pricing_and_catalog", {})
        self.assertFalse(warm_pricing["isError"])
        self.http.routes[DOCS + "en/ws.md"] = Fault("unavailable")
        self.http.routes[CATALOG]["offers"][0]["amount_minor"] = 27 * 10**6
        fallback_pricing = warm_tools.call("velotick_get_pricing_and_catalog", {})
        self.assertFalse(fallback_pricing["isError"])
        offers = {o["sku"]: o for o in fallback_pricing["structuredContent"]["offers"]}
        self.assertEqual(offers["single_coin"]["price_usd"], "27")
        self.assertEqual(offers["single_coin"]["term_days"], 30)
        self.assertEqual(offers["all_coins"]["renewal_days"], 30)

    def test_ssrf_and_language(self):
        for path in (
            "https://example.invalid/read.md",
            "//example.invalid/a.md",
            "/../ws.md",
            "data/../ws.md",
            "%2e%2e/ws.md",
            "data%2fschema.md",
            "data\\\\schema.md",
            "data/api.md#comments",
            "file:///etc/example",
            "ws.md?other=1",
            "data/api.md/..",
            "data//api.md",
            " data/api.md",
            "en/agents.html",
            "//data/schema.md",
            "llms.txt",
            "index.md\n",
            "ws.md\u0000",
        ):
            with self.subTest(path=path):
                self.assertTrue(self.tools.call("velotick_read_doc", {"path": path})["isError"])
        self.call("read_doc", "invalid_path", path="en/data/schema.md", lang="zh")
        self.call("read_doc", "invalid_arguments", path="ws.md", lang="../")
        self.assertEqual(self.http.calls, [])

    def test_long_field_names_are_searchable(self):
        key = "volume_traded_at_price_while_resting"
        path = DOCS + "en/tca/outcomes.md"
        self.http.routes[path] += f"| `{key}` | float | Yes | null | Shares |\n"
        hits = self.call("search_docs", query=key)["results"]
        self.assertEqual(hits[0]["source"], path)
        self.call("search_docs", "invalid_arguments", query="x" * 42)

    def test_host_credential_is_never_public_content(self):
        marker = "opaque" + "-test-input"
        with patch.dict(os.environ, {"VELOTICK_KEY": marker}):
            self.call("search_docs", "invalid_arguments", query="about " + marker)
            self.assertFalse(self.http.calls)
            self.http.routes[DOCS + "en/data/schema.md"] = "# Guide\n" + marker
            error = self.call("read_doc", "sensitive_content", path="data/schema.md")
            self.assertNotIn(marker, str(error))

    def test_invalid_arguments(self):
        for params in (
            {"limit": False},
            {"limit": 0},
            {"limit": 11},
            {"query": " "},
            {"query": "x" * 129},
            {"query": ["x"]},
            {"query": "abc\n"},
            {"query": None},
            {"query": "https://example.invalid"},
        ):
            self.call("search_docs", "invalid_arguments", **{"query": "fields", **params})
        self.call("read_doc", "invalid_arguments")
        self.call("explain_tca_outcome", "invalid_arguments", code=[])
        self.assertEqual(self.http.calls, [])

    def test_polymarket_boundaries(self):
        for day, five, long in [
            ("08-06", None, None),
            ("08-07", 30, 60),
            ("08-13", 30, 60),
            ("08-14", 60, 60),
        ]:
            for period, win in [("5m", five), ("15m", long), ("4h", long)]:
                r = self.call(
                    "lookup_settlement_rule",
                    venue="Polymarket",
                    date_utc="2026-" + day,
                    period=period,
                )
                self.assertEqual(r["twap_window_sec"], win)
                self.assertEqual(r["rule"], "twap" if win else "spot")
                self.assertIsNone(r["native_fields"]["twap_60s"])
                self.assertEqual(r["source"], DOCS + "en/data/settlement.md")
        for day, signal in (
            ("09-08", "not_broadcast"),
            ("09-09", "partial_day_btc"),
            ("09-10", "verify_by_asset_and_second"),
        ):
            r = self.call("lookup_settlement_rule", venue="poly", date_utc="2026-" + day)
            self.assertEqual(r["native_twap_60s"], signal)
            self.assertTrue(r["first_native_btc_twap_60s_utc"].endswith("13:46:47Z"))

    def test_feed_and_dst(self):
        for day, expected in [("11-29", False), ("11-30", True), ("12-14", True), ("12-15", False)]:
            r = self.call("lookup_settlement_rule", venue="poly", date_utc="2026-" + day)
            self.assertEqual(r["feed_transition"]["overlaps_utc_day"], expected)
            self.assertEqual(r["feed_transition"]["new_channel_id"], "unknown")
            self.assertEqual(r["twap_window_sec"], 60)
        r = self.call("lookup_settlement_rule", venue="poly", date_utc="2026-11-01")
        self.assertEqual(r["clock_note"]["transition_utc"], "2026-11-01T06:00:00Z")
        self.assertEqual(r["twap_window_sec"], 60)

    def test_predict_rules(self):
        for period, rule in [
            ("5m", "instantaneous_midpoint"),
            ("15m", "instantaneous_midpoint"),
            ("1h", "candle_close"),
            ("1d", "candle_close"),
            ("4h", "atlas_1s"),
        ]:
            r = self.call(
                "lookup_settlement_rule", venue="Predict.fun", date_utc="2026-12-17", period=period
            )
            self.assertEqual(r["rule"], rule)
            self.assertIsNone(r["twap_window_sec"])
        self.assertEqual(r["assets"], ["BTC"])
        self.assertIs(r["trades_table"], False)
        early = self.call("lookup_settlement_rule", venue="predict", date_utc="2026-05-05")
        self.assertEqual(early["assets"], ["BTC"])
        self.assertEqual(
            self.call("lookup_settlement_rule", venue="predict", date_utc="2026-06-29")["assets"],
            ["BTC", "ETH", "BNB"],
        )

    def test_unknown_and_invalid_dates(self):
        for date_value in ("2026-02-29", "2026-1-2", "20260807", "2026-W01-1", "bad"):
            self.call(
                "lookup_settlement_rule", "invalid_arguments", venue="poly", date_utc=date_value
            )
        for v, when, period in [
            ("poly", "2026-02-13", "5m"),
            ("poly", "2026-12-16", "1d"),
            ("poly", "2026-12-16", "30m"),
            ("predict", "2026-12-16", "4h"),
            ("predict", "2026-05-04", "5m"),
        ]:
            self.assertEqual(
                self.call("lookup_settlement_rule", venue=v, date_utc=when, period=period)["rule"],
                "unknown",
            )
        self.http.routes[DOCS + "en/data/settlement.md"] = "# Updated\nNew rules."
        changed = Tools(self.http).call(
            "velotick_lookup_settlement_rule", {"venue": "poly", "date_utc": "2026-12-16"}
        )
        self.assertEqual(changed["structuredContent"]["rule"], "unknown")

    def test_tca(self):
        data = self.call("explain_tca_outcome", code=None)
        self.assertEqual(len(data["outcomes"]), 9)
        self.assertEqual(len(data["matrices"]), 5)
        self.assertIn("P(Win|Filled)", data["matrices"][1]["title"])
        self.assertIn("Gap overlap", data["gap_affected"])
        self.assertIn("pessimistic", data["queue_ahead_bounds"])
        self.assertIn("front-first", data["queue_model"])
        self.assertNotIn("Other models", data["queue_model"])
        for item in data["outcomes"]:
            r = self.call("explain_tca_outcome", code=item["outcome_code"].lower())
            self.assertEqual(r["outcomes"], [item])
        self.call("explain_tca_outcome", "unknown_outcome", code="UNRECOGNIZED")

    def test_tca_drift(self):
        self.http.routes[DOCS + "en/tca/outcomes.md"] = "# Orders\n## Outcome codes\nChanged\n"
        self.call("explain_tca_outcome", "invalid_source")

    def test_sample_tables(self):
        result = self.call("list_public_samples")
        self.assertEqual(self.http.calls, [SAMPLES])
        self.assertEqual(len(result["packages"]), 5)
        self.assertEqual(len(result["schemas"]), 11)
        self.assertEqual(sum(len(p["tables"]) for p in result["packages"]), 41)
        for p in result["packages"]:
            self.assertIn(p["sha256"][:12], p["download_url"])
            self.assertIn("read_parquet", p["duckdb"])
            self.assertIn("scan_parquet", p["polars"])
            for table in p["tables"]:
                self.assertTrue(table["rows"] > 0)
                self.assertTrue(result["schemas"][table["schema"]])
        self.assertIn("twap_60s", result["schemas"]["oracle_prices"])

    def test_new_digest_and_malicious_sample(self):
        item = self.http.routes[SAMPLES]["packages"][0]
        item["sha256"] = item["sha256"][:12] + "a" * 52
        p = self.call("list_public_samples")["packages"][0]
        self.assertEqual(p["tables"], "unknown")
        self.assertEqual(p["duckdb"], "unknown")
        item["url"] += "?sig=" + "not-real"
        failed = self.call("list_public_samples", "invalid_source")
        self.assertNotIn("not-real", str(failed))

    def test_cdn_and_direct_sample_urls(self):
        packages = self.http.routes[SAMPLES]["packages"]
        packages[0]["url"] = f"{SAMPLE_CDN}/{packages[0]['filename']}"
        packages[1]["url"] = f"{DATA}/v1/sample/{packages[1]['filename']}"
        result = self.call("list_public_samples")["packages"]
        self.assertEqual(result[0]["download_url"], f"{SAMPLE_CDN}/{packages[0]['filename']}")
        self.assertEqual(result[1]["download_url"], f"{DATA}/v1/sample/{packages[1]['filename']}")

        for bad_url in (
            f"http://samples.velotickdata.com/{packages[0]['filename']}",
            f"{SAMPLE_CDN}/other.zip",
            f"{SAMPLE_CDN}/{packages[0]['filename']}?token=secret",
            f"https://evil.velotickdata.com/{packages[0]['filename']}",
        ):
            packages[0]["url"] = bad_url
            self.call("list_public_samples", "invalid_source")

    def test_ws_unknown_term_and_readme_hygiene(self):
        self.http.routes[DOCS + "en/ws.md"] = "# Stream\nTerms moved."
        offers = {o["sku"]: o for o in self.call("get_pricing_and_catalog")["offers"]}
        self.assertEqual(offers["single_coin"]["term_days"], "unknown")
        self.assertEqual(offers["single_coin"]["renewal_days"], "unknown")
        self.assertEqual(offers["all_coins"]["term_days"], "unknown")
        self.assertEqual(offers["all_coins"]["renewal_days"], "unknown")

        readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
        self.assertIn("<!-- mcp-name: io.github.NightTick/velotick-mcp -->", readme)
        self.assertNotIn("—", readme)
        for tool in TOOLS:
            self.assertNotIn("—", tool["description"])

    def test_missing_key_does_nothing(self):
        self.assertFalse(self.call("check_account_status")["configured"])
        self.assertEqual(self.http.calls, [])

    def test_account_projection(self):
        canary = "invented-" + "example"
        self.http.routes[ME] = {
            "status": "PENDING_ACTIVATION",
            "sku_code": "updown_pro_poly",
            "expires_at": None,
            "key_id": canary,
            "email": canary,
            "quota": {"remaining_today": 87, "other": canary},
            "nested": {"data": canary},
        }
        with patch.dict(os.environ, {"VELOTICK_KEY": canary}):
            r = self.call("check_account_status")
            self.assertEqual(r["status"], "PENDING_ACTIVATION")
            self.assertEqual(r["plan"], "updown_pro_poly")
            self.assertIsNone(r["expires_at"])
            self.assertEqual(r["quota"]["remaining_today"], 87)
            self.assertNotIn(canary, str(r))
            self.http.routes[ME].update(status=canary, sku_code=canary, expires_at=123)
            r = self.call("check_account_status")
            self.assertEqual(r["plan"], "unknown")
            self.assertEqual(r["status"], "unknown")
            self.assertEqual(r["expires_at"], 123)
            self.http.routes[ME]["quota"]["remaining_today"] = canary
            self.call("check_account_status", "invalid_source")
        self.assertEqual(self.http.calls, [ME] * 3)

    def test_faults_and_upstream_reflection(self):
        for error in (Fault("redirect"), TimeoutError(), RuntimeError("never-print-this")):
            self.http.routes[INDEX] = error
            r = self.tools.call("velotick_search_docs", {"query": "test"})
            self.assertTrue(r["isError"])
            self.assertNotIn("never-print-this", str(r))

    def test_secret_patterns(self):
        for example in [
            "qdk_" + "x" * 16,
            "rts_" + "x" * 16,
            "pm_" + "x" * 16,
            "Bearer " + "x" * 20,
            "api_key=" + "x" * 20,
        ]:
            self.call("search_docs", "invalid_arguments", query=example)
        self.assertFalse(self.http.calls)
        for suffix in ("?X-Amz-Signature=", "?sig=", "?token=", "?anything=", "%3Ftoken%3D"):
            poison = "https://example.invalid/test" + suffix + "canary"
            self.http.routes[DOCS + "en/data/schema.md"] = "# Guide\n" + poison
            r = self.call("read_doc", "sensitive_content", path="data/schema.md")
            self.assertNotIn("canary", str(r))
