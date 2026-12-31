"""Date-only queries. Contract terms, live broadcasts and archive gaps are different facts."""

from __future__ import annotations

import re
from datetime import date

from .documents import Documents
from .transport import Fault, require

_DST_SOURCE = (
    "https://www.nist.gov/pml/time-and-frequency-division/popular-links/daylight-saving-time-dst"
)
_VENUES = {
    "poly": "Polymarket",
    "polymarket": "Polymarket",
    "predict": "Predict.fun",
    "predict.fun": "Predict.fun",
}


def _poly(result: dict, text: str, day: str, period: str) -> None:
    if period not in ("5m", "15m", "4h"):
        result["reason"] = (
            "Check markets.oracle_source, settlement_regime and tie_rule per contract."
        )
        return
    if "crypto_updown/poly | 2026-02-14" not in text or day < "2026-02-14":
        result["reason"] = "No verified Up/Down coverage for this date."
        return
    # Fail closed on changes to the reviewed calendar. Do not infer a rule from field presence.
    rules = (
        "Chainlink Up/Down markets used spot through 2026-08-06.",
        "From 2026-08-07 through August 13, 5m markets used a 30s TWAP,",
        "while 15m and 4h markets used a 60s TWAP.",
        "From 2026-08-14 all three use a 60s TWAP.",
    )
    if " ".join(rules) in text:
        result["oracle"] = "Chainlink"
        if day <= "2026-08-06":
            result.update(rule="spot", twap_window_sec=None)
        else:
            window = 30 if period == "5m" and day < "2026-08-14" else 60
            result.update(rule="twap", twap_window_sec=window)
    else:
        result["reason"] = "The current guide does not confirm the reviewed calendar."

    if (
        "First native BTC 60s TWAP" in text
        and "Earlier native fields stay null" in text
        and "broadcasts started at 2026-09-09 13:46:47 UTC" in text
    ):
        result["first_native_btc_twap_60s_utc"] = "2026-09-09T13:46:47Z"
        if day < "2026-09-09":
            result["native_twap_60s"] = "not_broadcast"
            result["native_fields"] = {"twap_30s": None, "twap_60s": None, "twap_vs_spot_bps": None}
        else:
            result["native_twap_60s"] = (
                "partial_day_btc" if day == "2026-09-09" else "verify_by_asset_and_second"
            )
    if "Feed transition · 2026-11-30 13:48 – 12-14 08:52 UTC" in text:
        result["feed_transition"] = {
            "start_utc": "2026-11-30T13:48Z",
            "end_utc": "2026-12-14T08:52Z",
            "overlaps_utc_day": "2026-11-30" <= day <= "2026-12-14",
            "new_channel_id": "unknown",
            "availability_field": "recv_ts_ns" if "recv_ts_ns" in text else "unknown",
        }
    if "POLYBOLT_CHAINLINK" in text and "Exclude both" in text:
        result["source_check"] = (
            "Match POLYBOLT_CHAINLINK by asset and UTC second. Exclude FALLBACK rows."
        )


def _predict(result: dict, text: str, day: str, period: str) -> None:
    starts = {
        "5m": "2026-05-05",
        "15m": "2026-04-26",
        "1h": "2026-04-26",
        "1d": "2026-04-26",
        "4h": "2026-12-17",
    }
    coverage = (
        "BTC, ETH and BNB 1h/1d and BTC 15m start on 2026-04-26.",
        "BTC 5m starts on 2026-05-05.",
        "ETH and BNB 5m/15m start on 2026-06-29.",
        "only BTC is available, from 2026-12-17",
    )
    if period not in starts or not all(s in text for s in coverage) or day < starts[period]:
        result["reason"] = "No verified Predict.fun coverage for this period and date."
        return
    if period == "4h":
        result["assets"] = ["BTC"]
        result["trades_table"] = False if "no trades" in text else "unknown"
    else:
        result["assets"] = (
            ["BTC"] if period in ("5m", "15m") and day < "2026-06-29" else ["BTC", "ETH", "BNB"]
        )
    if (
        "Predict.fun uses the Chainlink USDT instantaneous midpoint for 5m/15m, Atlas 1s for 4h and the Binance candle close for 1h/1d."
        not in text
    ):
        result["reason"] = "The current guide does not confirm the reviewed oracle rules."
        return
    if period in ("5m", "15m"):
        result.update(oracle="Chainlink USDT", rule="instantaneous_midpoint", twap_window_sec=None)
    elif period == "4h":
        result.update(oracle="Atlas", rule="atlas_1s", twap_window_sec=None)
    else:
        result.update(oracle="Binance", rule="candle_close", twap_window_sec=None)


def settlement(docs: Documents, venue: str, date_utc: str, period: str = "5m") -> dict:
    name = _VENUES.get(venue.casefold())
    require(name is not None and re.fullmatch(r"[1-9]\d{0,2}[mhd]", period), "invalid_arguments")
    try:
        require(date.fromisoformat(date_utc).isoformat() == date_utc, "invalid_arguments")
    except ValueError:
        raise Fault("invalid_arguments") from None
    doc = docs.read("data/settlement.md")
    text = " ".join(doc["markdown"].replace(r"\_", "_").split())
    result = {
        "venue": name,
        "market": "Crypto Up/Down",
        "date_utc": date_utc,
        "period": period,
        "rule": "unknown",
        "oracle": "unknown",
        "twap_window_sec": "unknown",
        "native_twap_60s": "unknown",
        "feed_transition": "unknown",
        "source": doc["source"],
        "check": "Check markets.price_to_beat and settlement_price per contract. Preserve nulls. "
        "Use outcomes only after resolved_ts_ms is known and no later than the decision.",
    }
    if name == "Polymarket":
        _poly(result, text, date_utc, period)
    else:
        _predict(result, text, date_utc, period)
    if date_utc == "2026-11-01":
        # US civil time context only. The lookup above always uses the given UTC day.
        result["clock_note"] = {
            "zone": "America/New_York",
            "transition_utc": "2026-11-01T06:00:00Z",
            "note": "01:00 repeats as EDT (UTC-04) becomes EST (UTC-05). Use UTC for settlement.",
            "source": _DST_SOURCE,
        }
    return result
