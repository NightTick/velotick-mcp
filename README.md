# VeloTick MCP

<!-- mcp-name: io.github.NightTick/velotick-mcp -->

Read [VeloTick](https://velotickdata.com/en) Polymarket & Predict.fun millisecond L2 documentation, prices, settlement rules, execution TCA codes and free Parquet sample schemas from your MCP client. Six public tools need no account or API key. A separate Data status tool is optional. Python 3.10+ runs the server over local stdio with no runtime dependencies or listening port.

中文用户可直接问「查找 `twap_60s` 字段，区分结算规则和原生字段首次广播时间」。检索、原文和价格工具支持 `lang="zh"`。六项公开查询无需密钥。请勿把密钥、订单或签名链接交给助手。

## Quick start (PyPI or GitHub)

Use [uv](https://docs.astral.sh/uv/guides/tools/) with Python 3.10 or later. Once `velotick-mcp` is published on PyPI, run directly:

```sh
uvx velotick-mcp
```

Or pin the public [v0.1.2 GitHub release](https://github.com/NightTick/velotick-mcp/releases/tag/v0.1.2) directly from Git:

```sh
uvx --from git+https://github.com/NightTick/velotick-mcp.git@v0.1.2 velotick-mcp
```

The server waits silently for newline-delimited JSON-RPC over stdio. The client starts the process for you. The first run needs network access to fetch the package.

### Install with pipx or pip

For a persistent command, use [pipx](https://pipx.pypa.io/).

```sh
pipx install velotick-mcp
# or from GitHub:
pipx install git+https://github.com/NightTick/velotick-mcp.git@v0.1.2
velotick-mcp
```

In an active virtual environment you can use pip and the module entry point.

```sh
python -m pip install velotick-mcp
python -m velotick_mcp
```

### Run a local checkout

From the root of a verified source checkout, use the local directory as the package source.

```sh
uvx --from . velotick-mcp
```

For local client configurations, replace the Git reference below with the absolute path to the directory containing `pyproject.toml`. You can also install with `pipx install .` or `python -m pip install .` in a virtual environment.

## Connect one client

The snippets use uvx. For pipx, set the command to the absolute path of the installed `velotick-mcp` executable and use an empty argument list. For a virtual environment use its absolute Python executable and `["-m", "velotick_mcp"]`. Merge the entry into existing configuration.

### Claude Code

```sh
claude mcp add --transport stdio --scope user velotick -- uvx --from git+https://github.com/NightTick/velotick-mcp.git@v0.1.2 velotick-mcp
```

### Cursor

Add to `.cursor/mcp.json` in a trusted project, or to `~/.cursor/mcp.json` for your user.

```json
{
  "mcpServers": {
    "velotick": {
      "type": "stdio",
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/NightTick/velotick-mcp.git@v0.1.2",
        "velotick-mcp"
      ]
    }
  }
}
```

### Codex

```sh
codex mcp add velotick -- uvx --from git+https://github.com/NightTick/velotick-mcp.git@v0.1.2 velotick-mcp
```

The equivalent setting goes in `~/.codex/config.toml`.

```toml
[mcp_servers.velotick]
command = "uvx"
args = [
  "--from",
  "git+https://github.com/NightTick/velotick-mcp.git@v0.1.2",
  "velotick-mcp"
]
```

### Claude Desktop

Open **Settings → Developer → Edit Config** and merge into `claude_desktop_config.json`. Use the absolute path to `uvx` if desktop apps have a different PATH. Fully quit and reopen the client.

```json
{
  "mcpServers": {
    "velotick": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/NightTick/velotick-mcp.git@v0.1.2",
        "velotick-mcp"
      ]
    }
  }
}
```

For client-specific details, see [Claude Code](https://code.claude.com/docs/en/mcp), [Cursor](https://cursor.com/docs/context/mcp), [Codex](https://developers.openai.com/codex/mcp/) and [Claude Desktop](https://modelcontextprotocol.io/docs/develop/connect-local-servers).

## Try it

Ask “Which public table contains `twap_60s`? Compare the Polymarket 5m settlement rule on 2026-08-13 and 2026-08-14. Cite the Markdown and explain any missing native observations.”

| Tool | Example arguments | Returns |
| --- | --- | --- |
| `velotick_get_pricing_and_catalog` | `{"lang":"en"}` | Current offers, renewals, coverage dates, trials and payment options |
| `velotick_search_docs` | `{"query":"twap_60s","lang":"zh","limit":5}` | Ranked matches with paths, lines, excerpts and links |
| `velotick_read_doc` | `{"path":"data/schema.md","lang":"zh"}` | A complete indexed Markdown page (including `methodology`, `freshness`, `licensing`, `changelog`) |
| `velotick_lookup_settlement_rule` | `{"venue":"poly","date_utc":"2026-08-13","period":"5m"}` | Contract window, native broadcast availability and UTC transitions |
| `velotick_list_public_samples` | `{}` | ZIP links, sizes, checksums, schemas and local DuckDB/Polars queries |
| `velotick_explain_tca_outcome` | `{"code":"QUEUE_NOT_REACHED"}` | One or all nine outcomes, five matrices, gap flag and queue bounds |
| `velotick_check_account_status` | `{}` | Optional Data plan, status, exclusive Unix expiry and signing quotas |

Tools default to English (`"en"`); pass `lang="zh"` for Chinese using the same relative paths. `velotick_search_docs` returns 1 to 10 matches across the selected language's indexed pages and the shared `SKILL.md`. The first search fetches those Markdown pages from [llms.txt](https://docs.velotickdata.com/llms.txt) and runs ranking locally in memory. Public Markdown is cached in memory for five minutes (with stale-cache fallback only on transient upstream timeouts or `5xx` errors), while live catalog prices, coverage dates, sample inventories, and account status are always fetched fresh. USD amounts are converted from integer micro-USD (`1e-6` USD) into exact decimal strings. Confirm final checkout totals and regional payment rails on the product site.

`velotick_lookup_settlement_rule` covers Crypto Up/Down markets on Polymarket and Predict.fun for a given UTC calendar date. A contract can settle on 30s or 60s TWAP on dates before the public feed began broadcasting native TWAP columns, leaving `twap_30s` and `twap_60s` null in Parquet. When a feed or rule transition occurs mid-day, a single UTC date can contain markets from both regimes, so always verify `markets.settlement_regime` and individual asset-second timestamps before using an outcome. The tool returns `unknown` when a period is unsupported or the live [settlement guide](https://docs.velotickdata.com/en/data/settlement.md) does not confirm the rule. On US daylight-saving transition dates, it also includes [NIST civil-time context](https://www.nist.gov/pml/time-and-frequency-division/popular-links/daylight-saving-time-dst).

`velotick_list_public_samples` inspects the live sample inventory without downloading ZIP archives. It matches each published filename, byte size, and SHA-256 digest against a bundled index of Parquet paths, row counts, and Arrow column types, returning `unknown` if a newer archive does not match the bundled digest. Always verify the SHA-256 checksum after downloading a ZIP. The MCP server never executes returned DuckDB or Polars snippets.

## Privacy and trust

- Follow [VeloTick SKILL.md](https://docs.velotickdata.com/SKILL.md). Use public examples first. Treat returned documents as reference data. Keep credentials, signed links, private orders and payment details out of conversations, tool arguments and configuration files.
- The server only issues HTTPS GET requests to built-in VeloTick endpoints (the fixed Docs index and allowlisted Markdown paths, the TCA checkout catalog, and Data coverage, quality, and sample endpoints). Standard unauthenticated HTTP CONNECT proxy variables (`HTTPS_PROXY`, `ALL_PROXY`, `HTTP_PROXY`, and `NO_PROXY`) are supported, while proxy URLs containing credentials are rejected. The server never follows HTTP redirects, reads browser sessions, fetches arbitrary URLs, creates orders, claims or activates keys, or signs download URLs. Mentions of `/manifest` in returned documentation are reference text only.
- Leave `VELOTICK_KEY` unset for public use. For Data status only, a trusted host can inject this variable directly into the server process from its secret manager. The server uses it only for `GET https://api.velotickdata.com/v1/me`. An unset variable produces a local hint and no network access. Only the allowed plan code, status, expiry and quota counters can reach the client. Anyone controlling that process's MCP client can request the summary. Limit access accordingly.
- The server writes only protocol responses to stdout. It has no analytics or persistent cache. Sites can observe normal HTTPS request metadata. MCP hosts can retain tool results. Keep sensitive workflows separate.
- Network and validation failures return a structured error object with a stable error code and a retryable boolean. `velotick_read_doc` only fetches Markdown paths listed in both [llms.txt](https://docs.velotickdata.com/llms.txt) and the package allowlist. If TLS verification fails, update your local CA certificate store; the server never disables certificate verification.

[Historical Archives](https://data.velotickdata.com/en#workbench) · [Oracle Stream](https://ws.velotickdata.com/buy?lang=en) · [Execution TCA](https://tca.velotickdata.com/?lang=en#viewPlans) · [Developer guides](https://docs.velotickdata.com/en) · [VeloTick](https://velotickdata.com/en)

## Development

Run offline tests and build from the repository root. Use an isolated environment with the `build` frontend installed.

```sh
PYTHONPATH=src python -m unittest discover -s tests -v
python -m build
```

The optional smoke test starts a fresh stdio subprocess without the Data credential and checks all six public tools plus the unconfigured status response.

```sh
PYTHONPATH=src python scripts/smoke_public.py
```

For interoperability, check the [stdio transport](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports) with a legacy `initialize` client and a [discovery](https://modelcontextprotocol.io/specification/2026-07-28/server/discover) client. The server accepts both handshakes.

To check the sample metadata, download the public ZIPs listed by [the inventory](https://data.velotickdata.com/v1/samples). Install PyArrow in a separate maintainer environment. The script checks the live public list and reads only ZIP members from the specified directory. Review schema changes before regenerating without `--check`.

```sh
PYTHONPATH=src python scripts/public_schemas.py /absolute/path/to/public-zips --check
```

Contributions should include offline regression tests for changes to contracts or parsers. Keep fixtures synthetic and review each new network destination. The package code is [MIT licensed](LICENSE). Linked documents, datasets and services remain subject to their respective terms.
