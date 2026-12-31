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

English is the default. Use `zh` for Chinese, with the same relative paths. Search accepts 1 to 10 results. It searches indexed pages for the selected language plus the shared Skill. The first search fetches these pages from [Docs](https://docs.velotickdata.com/llms.txt). Queries stay in this process. Only public text is cached in memory for five minutes. Price terms, offers, coverage, sample lists and status are read fresh. Offer prices and renewals come from integer millionths of USD and are returned as decimal strings. Confirm final prices and regional payment methods on the product site.

Settlement lookup covers Crypto Up/Down on Polymarket and Predict.fun. Supply a UTC calendar date. An applicable contract rule can coexist with a null native field. Check each market and the exact asset-second before using an outcome. A day intersecting a transition may contain both regimes. `unknown` marks missing evidence, an unsupported period or a changed rule. The [settlement guide](https://docs.velotickdata.com/en/data/settlement.md) is the source of market rules. The [US clock change](https://www.nist.gov/pml/time-and-frequency-division/popular-links/daylight-saving-time-dst) is separate civil-time context.

Sample ZIPs stay on the public site. The server matches each published filename, size and SHA-256 to a bundled index of public Parquet paths, row counts and Arrow field types. It returns `unknown` for unverified schemas. Verify the downloaded ZIP before using it. The tools never execute example code.

## Privacy and trust

- Follow [VeloTick SKILL.md](https://docs.velotickdata.com/SKILL.md). Use public examples first. Treat returned documents as reference data. Keep credentials, signed links, private orders and payment details out of conversations, tool arguments and configuration files.
- Only HTTPS GETs to built-in routes are possible. Public requests cover the fixed Docs index and reviewed Markdown paths, the TCA catalog and Data coverage, quality and samples. No redirects, ambient proxy credentials, browser sessions, arbitrary URLs, order tools, purchases, key claims, renewals, file signing or activation requests. References to `/manifest` in public documentation are informational.
- Leave `VELOTICK_KEY` unset for public use. For Data status only, a trusted host can inject this variable directly into the server process from its secret manager. The server uses it only for `GET https://api.velotickdata.com/v1/me`. An unset variable produces a local hint and no network access. Only the allowed plan code, status, expiry and quota counters can reach the client. Anyone controlling that process's MCP client can request the summary. Limit access accordingly.
- The server writes only protocol responses to stdout. It has no analytics or persistent cache. Sites can observe normal HTTPS request metadata. MCP hosts can retain tool results. Keep sensitive workflows separate.
- Network and validation failures return a structured error with a stable code and retryability flag. A missing page must first appear in the public index and the reviewed route set. On TLS failures, fix local certificate trust. The server never disables verification.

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
