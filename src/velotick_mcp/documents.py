"""Bilingual search over the intersection of the reviewed routes and the public index."""

from __future__ import annotations

import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from .transport import DOCS, HTTPS, INDEX, MARKDOWN, Fault, require, sensitive

_ENTRY = re.compile(
    r"^- \[([^\]\n]{1,100})\]\(https://docs\.velotickdata\.com/([A-Za-z0-9/]+\.md)\)$", re.MULTILINE
)


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).replace(r"\_", "_").strip().casefold()


def _terms(phrase: str) -> set[str]:
    parts = re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]+", phrase)
    terms = set()
    for part in parts:
        if len(part) > 2 and not part.isascii():
            terms.update(part[n : n + 2] for n in range(len(part) - 1))
        else:
            terms.add(part)
    return terms


def _best_match(phrase: str, terms: set[str], title: str, content: str) -> tuple[int, dict]:
    """Rank an exact field definition above prose mentions, then prefer phrase and term coverage."""
    best, match = 0, {}
    section = title
    for number, line in enumerate(content.splitlines(), start=1):
        if line.startswith("#"):
            section = line.lstrip("# ").strip()
        if not line.strip() or line.startswith("```"):
            continue
        clean = line.strip().replace(r"\_", "_")
        text = normalize(clean)
        field = text.split("|", 2)[1].strip(" `") if text.startswith("|") else ""
        exact = phrase in text
        found = [word for word in terms if word in text]
        if not exact and not found:
            continue
        score = (
            180 * (field == phrase)
            + 100 * exact
            + 25 * (phrase in field)
            + 20 * (phrase in normalize(section))
            + 12 * (phrase in normalize(title))
            + 50 * len(found) // max(1, len(terms))
        )
        if score <= best:
            continue
        pos = text.find(phrase) if exact else min(text.find(word) for word in found)
        start = max(0, pos - 72)
        snippet = ("…" if start else "") + clean[start : start + 320]
        if start + 320 < len(clean):
            snippet += "…"
        best, match = score, {"heading": section[:160], "line": number, "excerpt": snippet}
    return best, match


class Documents:
    def __init__(self, http: HTTPS, *, ttl: int = 300, clock=time.monotonic):
        self.http, self.ttl, self.clock = http, ttl, clock
        self._cache: dict[str, tuple[float, str]] = {}
        self._locks = {url: Lock() for url in [INDEX, *(DOCS + path for path in MARKDOWN)]}

    def _get(self, url: str, *, fresh: bool = False) -> str:
        require(url in self._locks, "invalid_path")
        with self._locks[url]:
            cached = self._cache.get(url)
            if not fresh and cached and self.clock() < cached[0]:
                return cached[1]
            try:
                text = self.http.text(url)
            except Fault as fault:
                if cached is not None and fault.code in {"timeout", "unavailable"}:
                    return cached[1]
                raise
            except (TimeoutError, OSError):
                if cached is not None:
                    return cached[1]
                raise
            require(not sensitive(text), "sensitive_content")
            if url != INDEX:
                require(text.startswith(("# ", "---\n")))
            # Validate before caching. Serve previously verified docs only on transient timeouts/5xx.
            if url == INDEX:
                require(any(p in MARKDOWN for _, p in _ENTRY.findall(text)))
            self._cache[url] = self.clock() + self.ttl, text
            return text

    def index(self) -> dict[str, str]:
        return {p: title for title, p in _ENTRY.findall(self._get(INDEX)) if p in MARKDOWN}

    def read(self, path: str, lang: str = "en", *, fresh: bool = False) -> dict:
        require(lang in ("en", "zh"), "invalid_arguments")
        path = path.removeprefix("/")
        require(path in MARKDOWN, "invalid_path")
        if path.startswith("en/"):
            require(lang == "en", "invalid_path")
        elif lang == "en" and path != "SKILL.md":
            path = "en/" + path
        titles = self.index()
        require(path in titles, "invalid_path")
        return {
            "path": path,
            "title": titles[path],
            "source": DOCS + path,
            "markdown": self._get(DOCS + path, fresh=fresh),
        }

    def search(self, query: str, lang: str = "en", limit: int = 5) -> dict:
        phrase = normalize(query)
        require(
            lang in ("en", "zh")
            and type(limit) is int
            and 1 <= limit <= 10
            and 0 < len(phrase) <= 128
            and not sensitive(phrase)
            and not re.search(r"://|[\x00-\x1f]|[A-Za-z0-9-]{36,}", phrase),
            "invalid_arguments",
        )
        terms = _terms(phrase)
        require(bool(terms), "invalid_arguments")
        entries = [
            (p, t)
            for p, t in self.index().items()
            if p == "SKILL.md" or p.startswith("en/") == (lang == "en")
        ]
        require(any(p != "SKILL.md" for p, _ in entries))

        def rank(entry):
            path, title = entry
            score, match = _best_match(phrase, terms, title, self._get(DOCS + path))
            return score, {"title": title, "path": path, "source": DOCS + path, **match}

        with ThreadPoolExecutor(max_workers=4) as pool:
            ranked = sorted(pool.map(rank, entries), key=lambda item: (-item[0], item[1]["path"]))
        return {
            "source": INDEX,
            "lang": lang,
            "documents_searched": len(entries),
            "results": [entry for score, entry in ranked if score][:limit],
        }
