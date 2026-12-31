"""Maintainer utility. Read verified public ZIP metadata only, without extracting to disk."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
from pathlib import Path
from zipfile import ZipFile

import pyarrow.parquet as pq

from velotick_mcp.samples import inventory
from velotick_mcp.transport import HTTPS

DEST = Path(__file__).resolve().parents[1] / "src/velotick_mcp/public_schemas.json"


def checked(condition: bool) -> None:
    if not condition:
        raise SystemExit("Public package verification failed. Review the current release.")


def build(folder: Path) -> dict:
    result = {"packages": {}, "schemas": {}}
    for item in inventory(HTTPS()):
        path = folder / item["filename"]
        checked(
            path.is_file() and not path.is_symlink() and path.stat().st_size == item["size_bytes"]
        )
        with path.open("rb") as stream:
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
            checked(digest.hexdigest() == item["sha256"])
            tables = []
            with ZipFile(stream) as archive:
                names = sorted(n for n in archive.namelist() if n.endswith(".parquet"))
                checked(0 < len(names) == len(set(names)))
                for name in names:
                    checked(re.fullmatch(r"data/canon/(?:[a-zA-Z0-9_]+/)+[0-9-]+\.parquet", name))
                    checked(name.endswith("/" + item["date_utc"] + ".parquet"))
                    # Never include file-level metadata, row values, statistics or original ZIP comments.
                    parquet = pq.ParquetFile(io.BytesIO(archive.read(name)))
                    fields = {field.name: str(field.type) for field in parquet.schema_arrow}
                    checked(len(fields) == len(parquet.schema_arrow))
                    checked(all(re.fullmatch(r"[a-zA-Z0-9_]+", k) for k in fields))
                    parts = name.split("/")
                    key = parts[3] if parts[2] == "shared_ref" else parts[-2]
                    if parts[2] == "crypto_preopen" and key == "markets":
                        key = "crypto_preopen.markets"
                    checked(result["schemas"].setdefault(key, fields) == fields)
                    tables.append({"path": name, "rows": parquet.metadata.num_rows, "schema": key})
        result["packages"][item["sha256"]] = {k: item[k] for k in ("id", "size_bytes", "filename")}
        result["packages"][item["sha256"]]["tables"] = tables
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Directory of the current public sample ZIPs")
    parser.add_argument("--check", action="store_true")
    data = parser.parse_args()
    index = build(data.folder)
    rendered = json.dumps(index, indent=2, ensure_ascii=False) + "\n"
    if data.check:
        checked(DEST.read_text(encoding="utf-8") == rendered)
    else:
        DEST.write_text(rendered, encoding="utf-8")
    print(len(index["packages"]), "verified packages,", len(index["schemas"]), "schemas")


if __name__ == "__main__":
    main()
