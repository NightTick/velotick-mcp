"""Small synthetic public API and Markdown fixtures. No network or credentials."""

import json
from importlib.resources import files

from velotick_mcp.transport import CATALOG, COVERAGE, DOCS, INDEX, QUALITY, SAMPLES

TRIAL = """# Billing
Choose one symbol for the [6-hour Oracle Stream trial]. The [3-day Execution TCA trial]
covers the last 3 days of data. Web and CLI share a daily limit of 30 rounds and 90 requests.
Each account can try each product once.
Availability of Visa, Mastercard, Apple Pay, Google Pay and Alipay depends on your region and device.
"""
TERMS = """# Execution TCA
- Web · $19 / 30 days, $15 per 30-day renewal.
- CLI · $39 / 30 days, $29 per 30-day renewal.
Web to CLI upgrades cost $20 per 30 days remaining, rounded up to whole dollars with a $4 minimum.
"""
RULES = """# Settlement
| crypto_updown/poly | 2026-02-14 |
Chainlink Up/Down markets used spot through 2026-08-06.
From 2026-08-07 through August 13, 5m markets used a 30s TWAP, while 15m and 4h markets used a 60s TWAP.
From 2026-08-14 all three use a 60s TWAP.
First native BTC 60s TWAP. Earlier native fields stay null. broadcasts started at 2026-09-09 13:46:47 UTC.
Feed transition · 2026-11-30 13:48 – 12-14 08:52 UTC
Inspect recv_ts_ns.
Predict.fun uses the Chainlink USDT instantaneous midpoint for 5m/15m, Atlas 1s for 4h and the Binance candle close for 1h/1d.
BTC, ETH and BNB 1h/1d and BTC 15m start on 2026-04-26. BTC 5m starts on 2026-05-05.
ETH and BNB 5m/15m start on 2026-06-29. At 4h, only BTC is available, from 2026-12-17, with no trades.
"""
OUTCOMES = """# Orders
## Outcome codes

| code | role | applies |
| --- | --- | --- |
| `FILLED` | Both | Filled |
| `CANCELED_BEFORE_SEND` | TAKER | Before send |
| `TAKEN_BEFORE_SEND` | TAKER | Before send |
| `CANCELED_IN_FLIGHT` | TAKER | In flight |
| `TAKEN_IN_FLIGHT` | TAKER | In flight |
| `NOT_MARKETABLE` | TAKER | Depth unavailable |
| `QUEUE_NOT_REACHED` | MAKER | FIFO |
| `REJECTED` | Either | Excluded |
| `UNKNOWN` | Either | Insufficient evidence |

## Verdict fields
| name | type | nullable | example | meaning |
| --- | --- | --- | --- | --- |
| `gap_affected` | bool | No | true | Gap overlap |
| `certainty_grade` | string | Yes | null | DETERMINISTIC or QUEUE_INTERVAL |
| `queue_ahead_bounds` | list | Yes | null | optimistic, estimated, pessimistic |
"""
MATRICES = """# Matrices
## Statistical matrices

| title | group | interpretation |
| --- | --- | --- |
| `Latency` | time | fill |
| `P(Win|Filled) vs P(Win|Missed)` | role | wins |
| `Hour` | UTC | volatility |
| `Offset` | ticks | counterfactual |
| `Spread` | OBI | friction |

## Queue bounds
Compare front-first, log-weighted and back-first estimates.
## Fees
Other models.
"""


def catalog():
    offers = []
    for product, sku, price, renewal in [
        ("ws", "single_coin", 25, 19),
        ("ws", "all_coins", 49, 39),
        ("tca", "web_only", 19, 15),
        ("tca", "full_access", 39, 29),
        ("data", "updown_lite_poly", 29, 19),
        ("data", "updown_pro_poly", 69, 39),
        ("data", "poly_quant_flagship", 139, 39),
        ("data", "predict_lite_all", 25, 19),
        ("data", "predict_pro", 69, 35),
    ]:
        row = {
            "product": product,
            "sku": sku,
            "amount_minor": price * 10**6,
            "renewal_minor": renewal * 10**6,
            "available": True,
            "hosted_rails": ["creem_mor"],
        }
        if product == "data":
            row.update(
                history_days=120 if sku.startswith("updown_") else None,
                update_days=30,
                renewal_days=30,
            )
        offers.append(row)
    return {
        "offers": offers,
        "tca_upgrade_minor": 20 * 10**6,
        "cn_pay": False,
        "hosted_rails": ["creem_mor"],
        "networks": [{"chain": "base", "assets": {"USDT": [1], "USDC": [1]}}],
    }


def samples():
    schemas = files("velotick_mcp").joinpath("public_schemas.json")
    contents = json.loads(schemas.read_text(encoding="utf-8"))
    return {
        "packages": [
            {
                "id": p["id"],
                "sha256": sha,
                "filename": p["filename"],
                "size_bytes": p["size_bytes"],
                "url": "/v1/sample/" + p["filename"],
            }
            for sha, p in contents["packages"].items()
        ]
    }


class MockHTTP:
    def __init__(self):
        docs = {
            "en/billing.md": TRIAL,
            "en/tca.md": TERMS,
            "en/ws.md": "# Stream\nto activate 30 days and lock the symbol.",
            "en/data/schema.md": "# Fields\n## Oracle\n| `twap_60s` | float | native |\n",
            "data/schema.md": "# 字段字典\n## 预言机\n| `twap_60s` | float | 原生均价 |\n",
            "en/data/settlement.md": RULES,
            "en/tca/outcomes.md": OUTCOMES,
            "en/tca/matrices.md": MATRICES,
            "en/methodology.md": "# Methodology\nTwo clocks for replay.",
            "methodology.md": "# 数据方法论\n双时钟回放核验。",
            "en/freshness.md": "# Freshness\nDaily UTC archive cadence.",
            "en/licensing.md": "# Licensing\nPersonal vs team commercial terms.",
            "en/changelog.md": "# Changelog\nRelease history.",
            "SKILL.md": "# Skill\nReview fields.",
        }
        self.routes = {DOCS + k: v for k, v in docs.items()}
        self.routes[INDEX] = "\n".join(
            f"- [{body.splitlines()[0][2:]}]({DOCS + path})" for path, body in docs.items()
        )
        self.routes[CATALOG] = catalog()
        self.routes[COVERAGE] = {
            "closed_through": "2026-12-30",
            "indexed_at": 10,
            "series": [
                {"venue": k, "first_file": "2026-07-01", "last_file": "2026-12-30"}
                for k in ("poly", "predict", None)
            ],
        }
        self.routes[QUALITY] = {"latest_report": {"poly": "2026-12-30", "predict": "2026-12-20"}}
        self.routes[SAMPLES] = samples()
        self.calls = []

    def text(self, url):
        self.calls.append(url)
        obj = self.routes[url]
        if isinstance(obj, Exception):
            raise obj
        return obj

    json = text
