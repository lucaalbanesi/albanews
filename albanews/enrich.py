"""Testo integrale e foto, solo dalle fonti gratuite. Le pagine a pagamento non vengono mai aperte."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

import httpx
import trafilatura

from .fetch import USER_AGENT
from .models import Article, Story

log = logging.getLogger(__name__)

MAX_PER_STORY = 3


def _fetch_page(a: Article, max_chars: int) -> None:
    if not a.fulltext_allowed or a.paywall:
        return
    try:
        r = httpx.get(a.url, timeout=15, follow_redirects=True, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        html = r.text
    except Exception as exc:
        log.info("Pagina non letta %s: %s", a.url, exc)
        return
    text = trafilatura.extract(html, include_comments=False, include_tables=False, favor_precision=True)
    if text:
        a.fulltext = text[:max_chars]
    if not a.image:
        meta = trafilatura.extract_metadata(html)
        if meta is not None and getattr(meta, "image", None):
            a.image = meta.image


def enrich(stories: list[Story], max_chars: int = 3500, fetch=True) -> None:
    jobs: list[Article] = []
    for s in stories:
        free = [a for a in s.articles if a.fulltext_allowed and not a.paywall]
        jobs.extend(free[:MAX_PER_STORY])
    if fetch and jobs:
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda a: _fetch_page(a, max_chars), jobs))
    for s in stories:
        pick_image(s)
        pick_reader_text(s)


def _paragraphs(text: str) -> str:
    return "\n\n".join(p.strip() for p in text.splitlines() if p.strip())


def pick_reader_text(s: Story) -> None:
    """Sceglie l'articolo gratuito più completo da far leggere in app."""
    free = [a for a in s.articles if a.fulltext and not a.paywall]
    if free:
        best = max(free, key=lambda a: len(a.fulltext))
        s.reader_text, s.reader_outlet = _paragraphs(best.fulltext), best.outlet_name


def pick_image(s: Story) -> None:
    # preferenza alle foto delle fonti gratuite; da una testata a pagamento si usa solo l'immagine del feed
    ordered = sorted(s.articles, key=lambda a: (a.paywall, -a.published.timestamp()))
    for a in ordered:
        if a.image:
            s.image, s.image_credit = a.image, a.outlet_name
            return
