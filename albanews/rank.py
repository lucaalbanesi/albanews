"""Filtra, raggruppa, assegna la sezione e sceglie i fatti dell'edizione."""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone

from .cluster import cluster
from .config import Config
from .models import Article, Story
from .sections import vote_section
from .textutil import stems


def split_articles(articles: list[Article], cfg: Config) -> tuple[list[Article], list[Article]]:
    """Separa le notizie vere dai 'tick' di mercato; scarta i contenuti di servizio."""
    news, ticks = [], []
    for a in articles:
        if any(r.search(a.title) for r in cfg.skip_res):
            continue
        if any(r.search(a.title) for r in cfg.market_tick_res):
            ticks.append(a)
        else:
            news.append(a)
    return news, ticks


_MARKET_KINDS = [
    ("Borsa Milano", re.compile(r"milano|piazza affari|ftse", re.I)),
    ("Spread", re.compile(r"spread", re.I)),
    ("Petrolio", re.compile(r"petrolio|brent|wti", re.I)),
    ("Gas", re.compile(r"\bgas\b|ttf", re.I)),
    ("Euro/dollaro", re.compile(r"\beuro\b.*dollar", re.I)),
    ("Oro", re.compile(r"\boro\b", re.I)),
    ("Wall Street", re.compile(r"wall street", re.I)),
    ("Borse europee", re.compile(r"europa|europee", re.I)),
]


def market_strip(ticks: list[Article], limit: int = 6) -> list[dict]:
    """L'ultimo aggiornamento per ciascun indicatore di mercato."""
    out: dict[str, dict] = {}
    for a in sorted(ticks, key=lambda a: a.published, reverse=True):
        for label, rx in _MARKET_KINDS:
            if rx.search(a.title) and label not in out:
                out[label] = {"label": label, "title": a.title, "source": a.outlet_name,
                              "published": a.published.isoformat()}
                break
    return list(out.values())[:limit]


def score_story(story: Story, cfg: Config, now: datetime) -> float:
    outlets = {a.outlet for a in story.articles}
    coverage = sum(cfg.outlets[o].get("weight", 1.0) for o in outlets)
    size = 0.15 * math.log2(len(story.articles))  # più pezzi della stessa testata contano poco
    institutional = 0.5 if any(cfg.outlets[o].get("institutional") for o in outlets) else 0.0
    age_h = max(0.0, (now - story.newest).total_seconds() / 3600)
    recency = math.exp(-age_h / 18)
    sec_weight = cfg.sections.get(story.section, {}).get("weight", 1.0)
    return round((coverage + size + institutional) * (0.6 + 0.4 * recency) * sec_weight, 4)


def build_stories(articles: list[Article], cfg: Config, now: datetime, lookback_hours: float) -> tuple[list[Story], list[dict]]:
    since = now - timedelta(hours=lookback_hours)
    recent = [a for a in articles if since <= a.published <= now + timedelta(minutes=30)]
    news, ticks = split_articles(recent, cfg)
    stories = cluster(news)
    for s in stories:
        text = " ".join(a.title for a in s.articles)
        s.section = vote_section([a.section for a in s.articles], text)
        if s.section not in cfg.sections:
            s.section = "cronaca"
        s.score = score_story(s, cfg, now)
    stories.sort(key=lambda s: s.score, reverse=True)
    stories = absorb_duplicates(stories)
    for s in stories:
        s.score = score_story(s, cfg, now)
    stories.sort(key=lambda s: s.score, reverse=True)
    return stories, market_strip(ticks)


ABSORB_OVERLAP = 0.5


def absorb_duplicates(stories: list[Story]) -> list[Story]:
    """Unisce i fatti che sono lo stesso evento raccontato con un altro taglio:
    le fonti confluiscono nella versione con il punteggio più alto (stories già ordinate)."""
    kept: list[Story] = []
    kept_stems: list[set[str]] = []
    for s in stories:
        st = set().union(*(stems(a.title) for a in s.articles))
        target = None
        for k, ks in zip(kept, kept_stems):
            if len(st & ks) / (min(len(st), len(ks)) or 1) >= ABSORB_OVERLAP:
                target = k
                break
        if target is None:
            kept.append(s)
            kept_stems.append(st)
        else:
            urls = {a.url for a in target.articles}
            target.articles.extend(a for a in s.articles if a.url not in urls)
    return kept


def select_mattino(stories: list[Story], cfg: Config, size: int) -> list[Story]:
    sections = cfg.sections
    picked: list[Story] = []
    count = {k: 0 for k in sections}

    def can_take(s: Story) -> bool:
        return s not in picked and count[s.section] < sections[s.section].get("max", size)

    # 1) minimi garantiti per sezione, nell'ordine della pagina
    for sec, conf in sections.items():
        for s in stories:
            if count[sec] >= conf.get("min", 0) or len(picked) >= size:
                break
            if s.section == sec and can_take(s):
                picked.append(s)
                count[sec] += 1
    # 2) il resto per punteggio
    for s in stories:
        if len(picked) >= size:
            break
        if can_take(s):
            picked.append(s)
            count[s.section] += 1
    return picked


def _overlap(a: Story, b: Story) -> float:
    sa = set().union(*(stems(x.title) for x in a.articles))
    sb = set().union(*(stems(x.title) for x in b.articles))
    return len(sa & sb) / (min(len(sa), len(sb)) or 1)


def select_sera(stories: list[Story], cfg: Config, size: int, morning: list[Story], since: datetime) -> list[Story]:
    """Solo fatti nuovi o cresciuti dopo l'edizione del mattino."""
    morning_urls = {a.url for s in morning for a in s.articles}
    picked: list[Story] = []
    count = {k: 0 for k in cfg.sections}
    for s in stories:
        if len(picked) >= size:
            break
        if s.newest < since:
            continue
        if any(a.url in morning_urls for a in s.articles) and not any(a.published >= since for a in s.articles):
            continue
        if any(_overlap(s, m) >= 0.6 for m in morning):
            continue
        if count[s.section] >= cfg.sections[s.section].get("max", size):
            continue
        picked.append(s)
        count[s.section] += 1
    return picked


def order_for_page(picked: list[Story], cfg: Config, primo_piano: int) -> tuple[list[Story], dict[str, list[Story]]]:
    top = sorted(picked, key=lambda s: s.score, reverse=True)[:primo_piano]
    rest: dict[str, list[Story]] = {}
    for sec in cfg.sections:
        items = [s for s in picked if s.section == sec and s not in top]
        if items:
            rest[sec] = sorted(items, key=lambda s: s.score, reverse=True)
    return top, rest


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
