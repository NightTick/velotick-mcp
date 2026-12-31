"""Live public offers, coverage and a separate, deliberately small account projection."""

from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

from .documents import Documents
from .transport import CATALOG, COVERAGE, DATA, DOCS, HTTPS, ME, QUALITY, integer, require

# Prices, purchase eligibility and trial limits are never supplied by this table.
_PLANS = {
    "ws": {"single_coin": ("单币种", "Single-Coin"), "all_coins": ("全币种", "All-Coins")},
    "tca": {"web_only": ("Web 在线版", "Web"), "full_access": ("CLI 数据版", "CLI")},
    "data": {
        "updown_lite_poly": ("Polymarket Lite", "Polymarket Lite"),
        "updown_pro_poly": ("Polymarket Pro", "Polymarket Pro"),
        "poly_quant_flagship": ("Polymarket 全历史", "Polymarket Full Archive"),
        "predict_lite_all": ("Predict.fun Lite", "Predict.fun Lite"),
        "predict_pro": ("Predict.fun Pro", "Predict.fun Pro"),
    },
}
_VENUES = {"poly": "Polymarket", "predict": "Predict.fun", None: "shared"}


def _date(value: str) -> str:
    require(isinstance(value, str) and date.fromisoformat(value).isoformat() == value)
    return value


def _coverage(coverage: dict, quality: dict) -> dict:
    rows = coverage["series"]
    require(isinstance(rows, list) and bool(rows))
    summary = {}
    for venue, name in _VENUES.items():
        part = [row for row in rows if row["venue"] == venue]
        if not part:
            continue
        summary[name] = {
            "series_count": len(part),
            "earliest_file": min(_date(r["first_file"]) for r in part),
            "latest_file": max(_date(r["last_file"]) for r in part),
        }
        report = quality.get("latest_report", {}).get(venue)
        if report:
            summary[name]["latest_quality_report"] = _date(report)
    require("Polymarket" in summary and "Predict.fun" in summary)
    return {
        "closed_through_utc": _date(coverage["closed_through"]),
        "indexed_at": integer(coverage["indexed_at"]),
        "regular_series": summary,
    }


def _amount(micro: int) -> str:
    whole, fraction = divmod(integer(micro), 1_000_000)
    return str(whole) if not fraction else f"{whole}.{fraction:06}".rstrip("0")


def _rails(values: list) -> list[str]:
    require(isinstance(values, list))
    return [v if v == "creem_mor" else "unknown" for v in values]


def _payments(catalog: dict, billing: str, zh: bool) -> dict:
    networks = []
    for n in catalog["networks"]:
        chain = n["chain"]
        assets = [code for code in ("USDT", "USDC") if n["assets"].get(code)]
        if assets:
            networks.append(
                {
                    "chain": chain
                    if chain in ("bsc", "base", "polygon", "arbitrum")
                    else "unknown",
                    "assets": assets,
                }
            )
    require(type(catalog["cn_pay"]) is bool)
    hosted = _rails(catalog["hosted_rails"])
    payments = {"stablecoins": networks, "hosted_rails": hosted, "cn_pay": catalog["cn_pay"]}
    if "creem_mor" in hosted:
        methods = ("Visa", "Mastercard", "Apple Pay", "Google Pay", "Alipay")
        # The live catalog enables the rail. Billing lists possible region-specific methods.
        available = re.search(
            r"Availability of ([^\n.]+) depends on your region and device", billing
        )
        payments["creem_mor"] = {
            "possible_methods": [m for m in methods if m in available[1]]
            if available
            else "unknown",
            "note": "以用户所在地区、设备和结账页为准。"
            if zh
            else "Actual methods depend on region, device and checkout.",
        }
    return payments


def _number(pattern: str, text: str) -> int | str:
    matches = re.findall(pattern, text)
    return integer(int(matches[0])) if len(matches) == 1 else "unknown"


def _trials(billing: str, zh: bool) -> dict:
    return {
        "ws": {
            "hours": _number(r"(\d+)-hour Oracle Stream trial", billing),
            "symbols": 1 if "Choose one symbol" in billing else "unknown",
        },
        "tca": {
            "days": _number(r"(\d+)-day Execution TCA trial", billing),
            "lookback_days": _number(r"covers the last (\d+) days of data", billing),
            "rounds_per_day": _number(r"daily limit of (\d+) rounds", billing),
            "requests_per_day": _number(r"rounds and (\d+) requests", billing),
            "shared_web_cli": True if "Web and CLI share a daily limit" in billing else "unknown",
        },
        "once_per_account_per_product": True
        if "Each account can try each product once" in billing
        else "unknown",
        "note": (
            "在产品站确认试用，Data 可直接下载公开样本。"
            if zh
            else "Confirm trials on the product site. Data samples are public."
        ),
    }


def _offers(catalog: dict, tca: str, ws: str, zh: bool) -> list[dict]:
    result = []
    seen = set()
    enabled = _rails(catalog["hosted_rails"])
    for row in catalog["offers"]:
        product, sku = row["product"], row["sku"]
        require(product in _PLANS and type(row["available"]) is bool and sku not in seen)
        seen.add(sku)
        name = _PLANS[product].get(sku)
        item = {
            "product": product,
            "sku": sku if name else "unknown",
            "name": name[0 if zh else 1] if name else "unknown",
            "price_usd": _amount(row["amount_minor"]),
            "renewal_usd": _amount(row["renewal_minor"])
            if row["renewal_minor"] is not None
            else None,
            "available": row["available"],
            "hosted_rails": [
                r for r in _rails(row["hosted_rails"]) if r in enabled and row["available"]
            ],
        }
        if product == "data":
            item["venue"] = (
                ("Predict.fun" if sku.startswith("predict_") else "Polymarket")
                if name
                else "unknown"
            )
            days = row["history_days"]
            item["history_days"] = integer(days) if days is not None else None
            item["update_days"] = integer(row["update_days"])
            item["renewal_days"] = integer(row["renewal_days"])
        elif product == "tca" and name:
            prefix = re.escape(name[1]) + r" · \$[\d.]+ / "
            item["term_days"] = _number(prefix + r"(\d+) days", tca)
            item["renewal_days"] = _number(
                prefix + r"\d+ days, \$[\d.]+ per (\d+)-day renewal", tca
            )
        elif product == "ws" and name:
            term = (
                integer(row["term_days"])
                if row.get("term_days") is not None
                else _number(r"to activate (\d+) days and lock", ws)
            )
            item["term_days"] = term
            item["renewal_days"] = (
                integer(row["renewal_days"])
                if row.get("renewal_days") is not None
                else (term if row["renewal_minor"] is not None else None)
            )
        result.append(item)
    require({o["product"] for o in result} == set(_PLANS))
    return result


def pricing(http: HTTPS, docs: Documents, lang: str = "en") -> dict:
    require(lang in ("zh", "en"), "invalid_arguments")
    zh = lang == "zh"
    # Live sources bypass the document cache. No old prices survive a failed request.
    with ThreadPoolExecutor(max_workers=5) as pool:
        public = [pool.submit(http.json, url) for url in (CATALOG, COVERAGE, QUALITY)]
        terms = [
            pool.submit(docs.read, path, fresh=True) for path in ("billing.md", "tca.md", "ws.md")
        ]
        catalog, coverage, quality = [job.result() for job in public]
        billing, tca, ws = [job.result()["markdown"] for job in terms]
    upgrade = {
        "per_period_usd": _amount(catalog["tca_upgrade_minor"]),
        "period_days": _number(r"upgrades cost \$[\d.]+ per (\d+) days remaining", tca),
        "minimum_usd": _number(r"with a \$(\d+) minimum", tca),
        "round_up_to_dollars": True if "rounded up to whole dollars" in tca else "unknown",
    }
    prefix = "" if zh else "/en"
    return {
        "lang": lang,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "currency": "USD",
        "offers": _offers(catalog, tca, ws, zh),
        "tca_web_to_cli": upgrade,
        "payment_options": _payments(catalog, billing, zh),
        "free_trials": _trials(billing, zh),
        "coverage": _coverage(coverage, quality),
        "note": (
            "以结账页为准。覆盖起止日期不保证每个文件连续完整。"
            if zh
            else "Confirm terms at checkout. File date ranges can include gaps."
        ),
        "links": {
            "home": "https://velotickdata.com" + (prefix or "/"),
            "data": DATA + prefix + "/pricing",
            "samples": DATA + (prefix or "/") + "#workbench",
            "ws": f"https://ws.velotickdata.com/buy?lang={lang}",
            "tca": f"https://tca.velotickdata.com/?lang={lang}#viewPlans",
            "docs": DOCS + ("billing" if zh else "en/billing"),
        },
        "sources": [CATALOG, COVERAGE, QUALITY, *(job.result()["source"] for job in terms)],
    }


def account_status(http: HTTPS) -> dict:
    if not os.environ.get("VELOTICK_KEY"):
        return {
            "configured": False,
            "message": "All six public tools work without a key. "
            "Optional Data status requires VELOTICK_KEY in the host process only.",
        }
    raw = http.json(ME)
    status, plan = raw.get("status"), raw.get("sku_code")
    quota = raw.get("quota") or {}
    require(isinstance(quota, dict) and isinstance(status, str))
    allowed = (
        "daily_total_sign_cap",
        "remaining_today",
        "daily_file_sign_cap",
        "total_signed_today",
    )
    expiry = raw.get("expires_at")
    # Rebuild from reviewed enums and numbers. Never merge source fields or show identifiers.
    return {
        "configured": True,
        "plan": plan if plan in _PLANS["data"] else "unknown",
        "status": status
        if status in ("ACTIVE", "PENDING_ACTIVATION", "EXPIRED", "REVOKED")
        else "unknown",
        "expires_at": integer(expiry)
        if expiry is not None
        else (None if "expires_at" in raw else "unknown"),
        "quota_reset": "00:00 UTC",
        "quota": {
            key: integer(quota[key]) if quota.get(key) is not None else "unknown" for key in allowed
        },
        "source": DOCS + "en/data/api.md",
    }
