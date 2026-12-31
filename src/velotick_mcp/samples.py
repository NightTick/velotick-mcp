"""Join the live inventory to a compact, digest-bound public Parquet schema index."""

from __future__ import annotations

import json
import re
from datetime import datetime
from importlib.resources import files

from .transport import DATA, DOCS, HTTPS, SAMPLES, integer, require

SAMPLE_CDN = "https://samples.velotickdata.com"
_PREFIXES = {
    "lite": "lite-btc5m",
    "pro": "pro-btc5m",
    "smart_money": "smart-money",
    "preopen": "preopen-btc-eth-5m",
    "all": "all-domains-sample",
}


def inventory(http: HTTPS) -> list[dict]:
    packages = http.json(SAMPLES)["packages"]
    require(isinstance(packages, list) and 0 < len(packages) <= len(_PREFIXES))
    result, seen = [], set()
    for row in packages:
        pack, digest, filename = row["id"], row["sha256"], row["filename"]
        require(pack in _PREFIXES and pack not in seen)
        require(isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest))
        match = re.fullmatch(
            rf"velotick-{_PREFIXES[pack]}-{digest[:12]}-([0-9]{{8}})\.zip", filename
        )
        require(match is not None)
        path = "/v1/sample/" + filename
        direct_url = DATA + path
        cdn_url = f"{SAMPLE_CDN}/{filename}"
        url = row["url"]
        require(url in (path, direct_url, cdn_url) and integer(row["size_bytes"]) > 0)
        seen.add(pack)
        result.append(
            {
                "id": pack,
                "filename": filename,
                "sha256": digest,
                "date_utc": datetime.strptime(match[1], "%Y%m%d").date().isoformat(),
                "size_bytes": row["size_bytes"],
                "download_url": cdn_url if url == cdn_url else direct_url,
            }
        )
    return result


def samples(http: HTTPS) -> dict:
    packs = inventory(http)
    index = json.loads(
        files(__package__).joinpath("public_schemas.json").read_text(encoding="utf-8")
    )
    schemas = {}
    for pack in packs:
        known = index["packages"].get(pack["sha256"])
        if not known or any(known[k] != pack[k] for k in ("filename", "id", "size_bytes")):
            pack.update(tables="unknown", duckdb="unknown", polars="unknown")
            continue
        pack["tables"] = known["tables"]
        for table in known["tables"]:
            key = table["schema"]
            schemas[key] = index["schemas"][key]
        paths = [item["path"] for item in known["tables"]]
        path = next((p for p in paths if "/markets/" in p), paths[0])
        pack["duckdb"] = f"SELECT * FROM read_parquet('{path}') LIMIT 3;"
        pack["polars"] = f"import polars as pl\nprint(pl.scan_parquet('{path}').head(3).collect())"
    return {
        "packages": packs,
        "schemas": schemas,
        "usage": "Verify SHA-256 and unzip one package in its own directory. Run the DuckDB SQL "
        "or Polars Python there. Each table references a schema of Arrow field names and types. "
        "Unknown means this release has no verified schema in the installed package.",
        "sources": [SAMPLES, DOCS + "en/data.md", DOCS + "en/data/schema.md"],
    }
