"""Fixed HTTPS requests. Neither request targets nor authentication come from tool inputs."""

from __future__ import annotations

import http.client
import json
import os
import re
import ssl
from functools import lru_cache
from time import monotonic
from urllib.parse import unquote, urlsplit

from . import __version__

DOCS = "https://docs.velotickdata.com/"
INDEX = DOCS + "llms.txt"
SLUGS = (
    "index",
    "agents",
    "ws",
    "ws/frames",
    "ws/latency",
    "ws/status",
    "data",
    "data/api",
    "data/schema",
    "data/settlement",
    "tca",
    "tca/outcomes",
    "tca/matrices",
    "tca/tapes",
    "billing",
    "methodology",
    "freshness",
    "licensing",
    "changelog",
)
MARKDOWN = frozenset(
    [f"{prefix}{slug}.md" for prefix in ("", "en/") for slug in SLUGS] + ["SKILL.md"]
)
DATA = "https://data.velotickdata.com"
CATALOG = "https://tca.velotickdata.com/api/v1/checkout/catalog"
COVERAGE = DATA + "/v1/coverage"
QUALITY = DATA + "/v1/quality"
SAMPLES = DATA + "/v1/samples"
ME = "https://api.velotickdata.com/v1/me"
_TEXT = frozenset([INDEX] + [DOCS + path for path in MARKDOWN])
_PUBLIC = _TEXT | {CATALOG, COVERAGE, QUALITY, SAMPLES}
_MAX_BYTES = 512 * 1024
_TIMEOUT = 10

# Only fixed messages reach the protocol. No exception, response header, body or input is logged.
_MESSAGES = {
    "invalid_arguments": "Use only the documented public parameters. Never send credentials.",
    "invalid_path": "Choose a relative Markdown path listed in the VeloTick index.",
    "unknown_outcome": "Use one documented outcome code or omit code to list them.",
    "unavailable": "The official source is unavailable. Retry later.",
    "timeout": "The official source timed out. Retry later.",
    "redirect": "Redirects are disabled. Check the official source.",
    "rate_limited": "The official source is rate limiting requests. Retry later.",
    "invalid_source": "The official response did not match the expected public format.",
    "sensitive_content": "The response was withheld by the credential filter.",
    "not_authorized": "Status unavailable. Check the Data credential in the host environment.",
    "internal_error": "The request could not be completed.",
}


class Fault(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(_MESSAGES[code])

    def result(self) -> dict:
        return {
            "error": {
                "code": self.code,
                "message": _MESSAGES[self.code],
                "retryable": self.code in {"timeout", "unavailable", "rate_limited"},
            }
        }


def require(condition: bool, code: str = "invalid_source") -> None:
    if not condition:
        raise Fault(code)


def integer(value: object) -> int:
    require(type(value) is int and 0 <= value <= 2**53 - 1)
    return value


# Permit documented placeholders in code examples. Reject whole documents on a match,
# including Markdown escapes, encoded query keys, URL credentials and signature variants.
_SECRET = re.compile(
    r"(?i)(?:(?<![a-z0-9])(?:pm|qdk|rts)_[a-z0-9_-]{4,}|\bsk-[a-z0-9_-]{12,}|"
    r"\bBearer[ \t]+(?!header\b)[a-z0-9._~+/-]{4,}|"
    r"\b(?:velotick_key|api[_-]?key|access[_-]?token|password|secret)[\"']?\s*[:=]\s*[\"']?[a-z0-9_./+-]{4,}|"
    r"(?:://)[^/\s<>]+@|[?&#](?:x-(?:amz|goog)-[^=&#\s]+|sig(?:nature)?|"
    r"access_token|token|api[_-]?key|auth|credential|key-pair-id|policy|key)=(?!<)|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)
_URL = re.compile(r"""(?i)(?:https?|wss)://[^\s<>"'`)\]]+""")
_PUBLIC_QUERY = re.compile(r"(?:lang=(?:en|zh)|coins=[A-Z,]+(?:&mode=1s)?)")


def sensitive(text: str) -> bool:
    for _ in range(2):
        text = unquote(text.replace(r"\_", "_").replace("&amp;", "&"))
    # A host-supplied credential can be opaque. Also suppress it in request IDs and prose.
    host_value = os.environ.get("VELOTICK_KEY")
    if host_value and host_value in text:
        return True
    if _SECRET.search(text):
        return True
    for url in _URL.findall(text):
        if (
            url.lower().startswith("https://dl.velotickdata.com/")
            and url != "https://dl.velotickdata.com/EXAMPLE"
        ):
            return True
        query = url.partition("?")[2].split("#", 1)[0]
        if query and not _PUBLIC_QUERY.fullmatch(query):
            return True
    return False


@lru_cache(maxsize=1)
def _context() -> ssl.SSLContext:
    # Do not enable TLS key logging via environment variables.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_default_certs()
    return ctx


def _fetch(url: str) -> str:
    require(url in _PUBLIC or url == ME, "invalid_path")
    target = urlsplit(url)
    headers = {
        "Accept": "text/markdown, text/plain" if url in _TEXT else "application/json",
        "User-Agent": f"VeloTick-MCP/{__version__}",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }
    if url == ME:
        key = os.environ.get("VELOTICK_KEY", "")
        require(re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,512}", key) is not None, "not_authorized")
        headers["Authorization"] = "Bearer " + key
        headers["Cache-Control"] = "no-store"

    # No proxy, cookie jar, environment auth, redirect handling, DNS target override or retry.
    try:
        connection = http.client.HTTPSConnection(
            target.hostname, timeout=_TIMEOUT, context=_context()
        )
        try:
            deadline = monotonic() + _TIMEOUT
            connection.request("GET", target.path, headers=headers)
            with connection.getresponse() as response:
                status = response.status
                if status == 429:
                    raise Fault("rate_limited")
                if 300 <= status < 400:
                    raise Fault("redirect")
                if url == ME and status in (401, 403):
                    raise Fault("not_authorized")
                require(status == 200, "unavailable")
                mime = response.headers.get_content_type()
                require(
                    mime
                    in ({"text/plain", "text/markdown"} if url in _TEXT else {"application/json"})
                )
                require(response.getheader("Content-Encoding", "identity") == "identity")
                length = response.length
                require(length is None or 0 < length <= _MAX_BYTES)
                body = bytearray()
                while True:
                    block = response.read1(16384)
                    require(monotonic() <= deadline, "timeout")
                    if not block:
                        break
                    body.extend(block)
                    require(len(body) <= _MAX_BYTES)
                require(bool(body) and (length is None or length == len(body)))
                return body.decode("utf-8")
        finally:
            connection.close()
    except TimeoutError:
        raise Fault("timeout") from None
    except (OSError, http.client.HTTPException):
        raise Fault("unavailable") from None
    except UnicodeError:
        raise Fault("invalid_source") from None


class HTTPS:
    def text(self, url: str) -> str:
        require(url in _TEXT, "invalid_path")
        text = _fetch(url)
        require(not sensitive(text), "sensitive_content")
        return text

    def json(self, url: str) -> dict:
        require(url in _PUBLIC - _TEXT or url == ME, "invalid_path")
        try:
            data = json.loads(_fetch(url))
        except (ValueError, RecursionError):
            raise Fault("invalid_source") from None
        require(isinstance(data, dict))
        return data
