"""Raccolta degli articoli dai feed RSS."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import feedparser
import httpx

from .config import Config
from .models import Article
from .sections import section_from_categories
from .textutil import clean

log = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (compatible; AlbaNews/0.1; rassegna privata)"


def _get(url: str, timeout: float = 20) -> bytes:
    if url.startswith("file://") or Path(url).exists():
        return Path(url.removeprefix("file://")).read_bytes()
    r = httpx.get(url, timeout=timeout, follow_redirects=True, headers={"User-Agent": USER_AGENT})
    r.raise_for_status()
    return r.content


def _image(entry) -> str | None:
    for key in ("media_content", "media_thumbnail"):
        for m in entry.get(key, []) or []:
            if m.get("url") and m.get("medium", "image") == "image":
                return m["url"]
    for enc in entry.get("enclosures", []) or []:
        if str(enc.get("type", "")).startswith("image") and enc.get("href"):
            return enc["href"]
    return None


def _published(entry) -> datetime:
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            return datetime(*t[:6], tzinfo=timezone.utc)
    return datetime.now(timezone.utc)


def parse_feed(content: bytes, feed: dict, cfg: Config) -> list[Article]:
    outlet_key = feed["outlet"]
    outlet = cfg.outlets[outlet_key]
    parsed = feedparser.parse(content)
    out = []
    for e in parsed.entries:
        title = clean(e.get("title"))
        if not title or not e.get("link"):
            continue
        cats = [clean(t.get("term")) for t in e.get("tags", []) or [] if t.get("term")]
        section = feed.get("section") or section_from_categories(cats, e.get("link", ""))
        out.append(Article(
            outlet=outlet_key,
            outlet_name=outlet["name"],
            title=title,
            summary=clean(e.get("summary") or e.get("description")),
            url=e["link"],
            published=_published(e),
            section=section,
            categories=cats,
            image=_image(e),
            paywall=bool(outlet.get("paywall")),
            fulltext_allowed=bool(outlet.get("fulltext")) and not outlet.get("paywall"),
        ))
    return out


def fetch_all(cfg: Config, feeds: list[dict] | None = None) -> tuple[list[Article], dict]:
    """Scarica tutti i feed in parallelo. Ritorna articoli e un report per feed."""
    feeds = feeds if feeds is not None else cfg.feeds
    report: dict[str, str] = {}

    def one(feed):
        try:
            arts = parse_feed(_get(feed["url"]), feed, cfg)
            report[feed["url"]] = f"ok ({len(arts)})"
            return arts
        except Exception as exc:  # un feed rotto non deve fermare l'edizione
            report[feed["url"]] = f"errore: {exc.__class__.__name__}: {exc}"[:200]
            log.warning("Feed %s non disponibile: %s", feed["url"], exc)
            return []

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(one, feeds))
    return [a for r in results for a in r], report
